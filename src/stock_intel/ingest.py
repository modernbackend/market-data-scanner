"""Scanner-result ingestion.

Supported, in order of reliability:
1. Chartink CSV/Excel export saved by a human (Copy/CSV buttons on the
   public scanner page). Columns seen in the wild: Sr., Stock Name, Symbol,
   close, %_change, volume.
2. Manual paste file: one line per scanner, ``SC01: SYM1, SYM2, ...``.
3. Normalised long CSV: symbol,scanner_id,detected_at[,close,volume].
4. OPTIONAL polite fetch of a public scanner page (no login, no cookies,
   slow rate, explicit failure). Chartink has no unrestricted public API;
   page HTML can change or block automated access — failures are reported,
   never bypassed. On HTTP 403/429 we stop that provider for the run.

Every record: symbol, scanner_id, detected_at, close, pct_change, volume,
source. Missing values stay NaN — never invented.
"""
from __future__ import annotations
import html as _html, io, json, re, time, urllib.parse, urllib.request, urllib.error, http.cookiejar
import pandas as pd

COLS = ["symbol", "scanner_id", "detected_at", "close", "pct_change", "volume", "source"]

class ProviderBlocked(RuntimeError):
    """403/429/rate-limit: stop this provider scope, report, do not evade."""

def _clean_num(x):
    if pd.isna(x):
        return float("nan")
    return float(str(x).replace(",", "").replace("%", "").strip() or "nan")

def from_chartink_export(path_or_text, scanner_id: str, detected_at: str) -> pd.DataFrame:
    df = pd.read_csv(path_or_text, encoding="utf-8-sig")
    cols = {c.lower().strip(): c for c in df.columns}
    sym = cols.get("symbol")
    if sym is None:
        raise ValueError(f"no Symbol column in export; got {list(df.columns)}")
    out = pd.DataFrame({
        "symbol": df[sym].astype(str).str.strip().str.upper(),
        "scanner_id": scanner_id,
        "detected_at": detected_at,
        "close": df[cols["close"]].map(_clean_num) if "close" in cols else float("nan"),
        "pct_change": df[cols["%_change"]].map(_clean_num) if "%_change" in cols else float("nan"),
        "volume": df[cols["volume"]].map(_clean_num) if "volume" in cols else float("nan"),
        "source": "chartink-export",
    })
    return out[COLS].dropna(subset=["symbol"])

def from_long_csv(path) -> pd.DataFrame:
    df = pd.read_csv(path)
    for c in COLS:
        if c not in df.columns:
            df[c] = float("nan") if c in ("close", "pct_change", "volume") else ""
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    return df[COLS]

def from_manual_paste(text: str, detected_at: str) -> pd.DataFrame:
    rows = []
    for line in text.splitlines():
        m = re.match(r"\s*(SC\d+)\s*[:\-]\s*(.+)", line)
        if not m:
            continue
        sid, rest = m.groups()
        for sym in re.split(r"[,\s]+", rest.strip()):
            if sym:
                rows.append({"symbol": sym.upper(), "scanner_id": sid,
                             "detected_at": detected_at, "close": float("nan"),
                             "pct_change": float("nan"), "volume": float("nan"),
                             "source": "manual-paste"})
    return pd.DataFrame(rows, columns=COLS)

def extract_scan_clause(page_html: str) -> tuple[str, str]:
    """Real Chartink page format (diagnosed 22 Dec 2026): JS shell with
    csrf-token meta + :scan-json="{...atlas_query...}". Results are NOT
    in the HTML (old /stocks/SYM.html regex parsed 0 symbols)."""
    csrf_m = re.search(r'csrf-token" content="([^"]+)"', page_html)
    scan_m = re.search(r':scan-json="([^"]+)"', page_html)
    if not csrf_m or not scan_m:
        raise ValueError("scan-json/csrf not found (page layout changed?) — use CSV export")
    scan = json.loads(_html.unescape(scan_m.group(1)))
    clause = scan.get("atlas_query")
    if not clause:
        raise ValueError("atlas_query missing in scan-json — use CSV export")
    return csrf_m.group(1), clause

def parse_chartink_process_response(payload, scanner_id: str, detected_at: str) -> pd.DataFrame:
    """POST /screener/process JSON: {data:[{nsecode,close,per_chg,volume}]}."""
    obj = json.loads(payload) if isinstance(payload, (str, bytes)) else payload
    rows = obj.get("data") if isinstance(obj, dict) else None
    if rows is None:
        raise ValueError("unexpected Chartink process response shape")
    out = pd.DataFrame([{
        "symbol": str(r.get("nsecode") or "").strip().upper(),
        "scanner_id": scanner_id, "detected_at": detected_at,
        "close": _clean_num(r.get("close")), "pct_change": _clean_num(r.get("per_chg")),
        "volume": _clean_num(r.get("volume")), "source": "chartink-process",
    } for r in rows if r.get("nsecode")], columns=COLS)
    return out

def fetch_public_scanner_page(url: str, scanner_id: str, detected_at: str,
                              delay_s: float = 3.0, timeout_s: int = 20) -> pd.DataFrame:
    """Polite unauthenticated fetch of a PUBLIC scanner: GET page, extract
    embedded atlas_query + csrf, POST /screener/process (the page's own
    mechanism). No credentials; 403/429 stops provider, never evaded."""
    time.sleep(delay_s)
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    headers = {"User-Agent": "stock-intelligence/0.1 (personal research)"}
    try:
        page = opener.open(urllib.request.Request(url, headers=headers),
                           timeout=timeout_s).read().decode("utf-8", "ignore")
        csrf, clause = extract_scan_clause(page)
        data = urllib.parse.urlencode({"scan_clause": clause}).encode()
        req = urllib.request.Request(
            "https://chartink.com/screener/process", data=data,
            headers={**headers, "X-CSRF-TOKEN": csrf,
                     "X-Requested-With": "XMLHttpRequest", "Referer": url,
                     "Content-Type": "application/x-www-form-urlencoded"})
        payload = opener.open(req, timeout=timeout_s).read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise ProviderBlocked(f"{url}: HTTP {e.code} — stopping Chartink fetch for this run; use CSV export instead") from e
        raise
    return parse_chartink_process_response(payload, scanner_id, detected_at)

def combine(frames: list[pd.DataFrame]) -> pd.DataFrame:
    frames = [f for f in frames if f is not None and len(f)]
    if not frames:
        return pd.DataFrame(columns=COLS)
    return pd.concat(frames, ignore_index=True).drop_duplicates(
        subset=["symbol", "scanner_id", "detected_at"])
