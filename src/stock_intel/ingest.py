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
import io, re, time, urllib.request, urllib.error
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

def fetch_public_scanner_page(url: str, scanner_id: str, detected_at: str,
                              delay_s: float = 3.0, timeout_s: int = 20) -> pd.DataFrame:
    """Best-effort, polite, unauthenticated fetch of a PUBLIC scanner page.

    Parses symbol-like tokens from result-table links. Fragile by nature:
    raises on any block/parse failure so the report can state the gap.
    Never sends credentials, never retries around a block.
    """
    time.sleep(delay_s)  # be polite; one page at a time
    req = urllib.request.Request(url, headers={"User-Agent": "stock-intelligence/0.1 (personal research)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            html = resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise ProviderBlocked(f"{url}: HTTP {e.code} — stopping Chartink fetch for this run; use CSV export instead") from e
        raise
    # Chartink stock links look like /stocks/RELIANCE.html or similar; keep it
    # conservative and require at least one hit, else fail loudly.
    syms = sorted(set(re.findall(r"/stocks/([A-Z0-9&.\-]{2,20})\.html", html)))
    if not syms:
        raise ValueError(f"{url}: no symbols parsed (page layout/login wall?) — use CSV export")
    return pd.DataFrame([{"symbol": s, "scanner_id": scanner_id,
                           "detected_at": detected_at, "close": float("nan"),
                           "pct_change": float("nan"), "volume": float("nan"),
                           "source": "public-page-fetch"} for s in syms], columns=COLS)

def combine(frames: list[pd.DataFrame]) -> pd.DataFrame:
    frames = [f for f in frames if f is not None and len(f)]
    if not frames:
        return pd.DataFrame(columns=COLS)
    return pd.concat(frames, ignore_index=True).drop_duplicates(
        subset=["symbol", "scanner_id", "detected_at"])
