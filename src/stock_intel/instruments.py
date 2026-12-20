"""Canonical instrument master (V2 Phase 1).

ISIN is the canonical identity of a security. NSE and BSE rows for the same
ISIN merge into ONE instrument carrying both exchange symbols/codes. Rows
without an ISIN are kept, flagged ``missing_isin``, and never given an
invented identity; they cannot merge across exchanges and are never
tradable until identified.

Two universes, kept separate as flags on every instrument:
- discovery universe: everything listed we know about (broad, incl. SME,
  trade-to-trade, ETFs, suspended) — for research/discovery only.
- tradable universe: narrow, gate-filtered (equity, not SME/T2T/ETF/
  suspended by default, minimum listing history). Eligibility here does
  NOT change live V1 reports, which still use the NIFTY 200 overlay until
  the user approves the universe change (audit conflict #2) after shadow mode.

Sources (official files only; no undocumented endpoints, no scraping):
- NSE: https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv
  (SYMBOL, NAME OF COMPANY, SERIES, DATE OF LISTING, PAID UP VALUE,
  MARKET LOT, ISIN NUMBER, FACE VALUE). Note: EQUITY_L covers main-board
  EQ/BE/BZ; NSE SME (SM/ST series) and ETFs are published separately, so a
  snapshot may legitimately contain none — the parser handles them if a
  combined file is supplied.
- BSE: security-master / bhavcopy-style CSV downloaded manually from
  bseindia.com (Markets > Equity > ... security list / bhavcopy). Header
  aliases for scrip code / name / group / ISIN are supported; see
  ``_BSE_ALIASES``. No clean unauthenticated official BSE master file was
  verified at Phase 1, so BSE ingestion is file-based by design.

Effective-date history: ``apply_snapshot`` upserts into SQLite tables
``instruments`` + ``instrument_listings`` (valid_from/valid_to per exchange
listing). A symbol change for the same ISIN closes the old listing row and
opens a new one; a listing absent from a later snapshot is closed
(delisting/transfer detection). Nothing is deleted — survivorship-safe.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt
import hashlib
import io
import pathlib
import re
import sqlite3

import pandas as pd

NSE_EQUITY_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"

# Series/group classification -------------------------------------------------
NSE_SME_SERIES = {"SM", "ST"}            # NSE Emerge SME / SME trade-to-trade
NSE_T2T_SERIES = {"BE", "BZ"}            # trade-to-trade / surveillance
BSE_SME_GROUPS = {"M", "MT", "MS", "TS"}       # BSE SME / SME T2T (verify per file)
BSE_T2T_GROUPS = {"T", "XT", "Z", "ZP"}  # trade-to-trade / surveillance
BSE_DEBT_GROUPS = {"G"}                  # govt securities / SGB (verified 18 Dec 2026 file)
BSE_FUND_GROUPS = {"E", "F"}             # ETF / mutual-fund units (INF ISINs, verified in file)
BSE_REIT_INVIT_GROUPS = {"IF"}
BSE_RIGHTS_GROUPS = {"R"}
# Word-boundary match: "Brainbees" (FIRSTCRY) must not read as an ETF.
ETF_NAME_RE = re.compile(r"\bETF\b|EXCHANGE TRADED FUND|\bBEES\b")
ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


@dataclasses.dataclass(frozen=True)
class EligibilityConfig:
    """Configurable gates. Defaults: broad discovery, narrow tradable."""
    min_history_days: int = 252       # calendar days since listing
    include_sme_in_tradable: bool = False
    include_etf_in_tradable: bool = False
    include_t2t_in_tradable: bool = False
    include_suspended_in_tradable: bool = False


def _clean(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    return "" if s.lower() in {"nan", "none", "-"} else s


def _norm_header(h: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(h).upper())


def _parse_date(s: str) -> _dt.date | None:
    s = _clean(s)
    if not s:
        return None
    for fmt in ("%d-%b-%Y", "%d-%B-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y",
                "%d-%b-%y", "%Y%m%d"):
        try:
            return _dt.datetime.strptime(s.title() if "%b" in fmt else s, fmt).date()
        except ValueError:
            continue
    return None


def _valid_isin(s: str) -> bool:
    return bool(ISIN_RE.match(s or ""))


def _read_csv(source) -> pd.DataFrame:
    """Accept a path, file-like, or raw CSV text/bytes."""
    if isinstance(source, pathlib.Path) or \
            (isinstance(source, str) and "\n" not in source
             and pathlib.Path(source).exists()):
        df = pd.read_csv(source, dtype=str, keep_default_na=False)
    elif isinstance(source, bytes):
        df = pd.read_csv(io.BytesIO(source), dtype=str, keep_default_na=False)
    elif hasattr(source, "read"):
        df = pd.read_csv(source, dtype=str, keep_default_na=False)
    else:  # raw text
        df = pd.read_csv(io.StringIO(str(source)), dtype=str, keep_default_na=False)
    df.columns = [_norm_header(c) for c in df.columns]
    return df


def _col(df: pd.DataFrame, aliases: list[str]) -> pd.Series:
    for a in aliases:
        if a in df.columns:
            return df[a]
    return pd.Series([""] * len(df), index=df.index)


def _listing(exchange, symbol, code, name, series, listing_date, isin,
             face_value="", market_lot="", status="") -> dict:
    isin = _clean(isin).upper()
    return {
        "exchange": exchange,
        "symbol": _clean(symbol).upper(),
        "code": _clean(code),
        "name": _clean(name),
        "series": _clean(series).upper(),
        "listing_date": listing_date,
        "isin": isin if _valid_isin(isin) else "",
        "isin_raw": isin,
        "face_value": _clean(face_value),
        "market_lot": _clean(market_lot),
        "status": _clean(status).upper(),
    }


def parse_nse_equity(source) -> list[dict]:
    """Parse NSE EQUITY_L.csv format into listing dicts."""
    df = _read_csv(source)
    required = {"SYMBOL", "ISINNUMBER"}
    if not required.issubset(df.columns):
        raise ValueError(f"NSE equity file missing columns {required - set(df.columns)}; "
                         f"got {list(df.columns)}")
    out = []
    for _, r in df.iterrows():
        if not _clean(r.get("SYMBOL")):
            continue
        out.append(_listing(
            "NSE", r.get("SYMBOL"), "", r.get("NAMEOFCOMPANY"), r.get("SERIES"),
            _parse_date(r.get("DATEOFLISTING", "")), r.get("ISINNUMBER"),
            face_value=r.get("FACEVALUE", ""), market_lot=r.get("MARKETLOT", "")))
    return out


# BSE header aliases (normalised: uppercase alphanumerics only). Covers the
# BSE security list, equity bhavcopy (SC_CODE/SC_NAME/SC_GROUP/ISIN_CODE)
# and common export variants.
_BSE_ALIASES = {
    "code": ["SCRIPCODE", "SCCODE", "SECURITYCODE", "CODE", "SCRIPCD",
             "FININSTRMID"],
    "symbol": ["SCRIPID", "SECURITYID", "SYMBOL", "SCRIPNAMEID", "SHORTNAME",
               "TCKRSYMB"],
    "name": ["SCRIPNAME", "SCNAME", "SECURITYNAME", "COMPANYNAME", "NAME",
             "NAMEOFCOMPANY", "FININSTRMNM"],
    "group": ["GROUP", "SCGROUP", "SERIES", "SCTYSRS", "CATEGORY"],
    "isin": ["ISIN", "ISINCODE", "ISINNUMBER", "ISINNO"],
    "listing_date": ["LISTINGDATE", "DATEOFLISTING", "LISTDATE"],
    "status": ["STATUS", "SCRIPSTATUS", "TRADINGSTATUS"],
    "face_value": ["FACEVALUE", "FV"],
}


def parse_bse_securities(source) -> list[dict]:
    """Parse a BSE security-master / bhavcopy-style CSV into listing dicts.

    Manual download: bseindia.com > Markets > Equity > Bhavcopy / security
    list, save the CSV, then pass its path here. No automated BSE fetch is
    attempted (no verified clean official public master file at Phase 1).
    """
    df = _read_csv(source)
    cols = {k: _col(df, v) for k, v in _BSE_ALIASES.items()}
    if not any(_clean(v) for v in cols["code"]) and \
       not any(_clean(v) for v in cols["isin"]):
        raise ValueError(f"BSE file has no recognisable scrip-code/ISIN column; "
                         f"got {list(df.columns)}")
    out = []
    for i in df.index:
        code, name = _clean(cols["code"][i]), _clean(cols["name"][i])
        if not code and not name:
            continue
        out.append(_listing(
            "BSE", cols["symbol"][i], code, name, cols["group"][i],
            _parse_date(cols["listing_date"][i]), cols["isin"][i],
            face_value=cols["face_value"][i], status=cols["status"][i]))
    return out


def classify(listings: list[dict]) -> dict:
    """Instrument-type flags from its exchange listings (any-listing wins)."""
    series = {(l["exchange"], l["series"]) for l in listings}
    names = " ".join(l["name"].upper() for l in listings)
    is_sme = any((e == "NSE" and s in NSE_SME_SERIES) or
                 (e == "BSE" and s in BSE_SME_GROUPS) for e, s in series)
    is_t2t = any((e == "NSE" and s in NSE_T2T_SERIES) or
                 (e == "BSE" and s in BSE_T2T_GROUPS) for e, s in series)
    is_etf = bool(ETF_NAME_RE.search(names)) \
        or any((e == "BSE" and s in BSE_FUND_GROUPS) for e, s in series) \
        or any((l.get("isin") or "").startswith("INF") for l in listings)
    is_debt = any((e == "BSE" and s in BSE_DEBT_GROUPS) for e, s in series) \
        or any((l.get("isin") or "").startswith("IN0") for l in listings)
    is_reit_invit = any((e == "BSE" and s in BSE_REIT_INVIT_GROUPS)
                        for e, s in series)
    is_rights = any((e == "BSE" and s in BSE_RIGHTS_GROUPS)
                    for e, s in series)
    suspended = any(l["status"] in {"SUSPENDED", "INACTIVE", "DELISTED", "S"}
                    for l in listings)
    itype = ("ETF" if is_etf else "DEBT" if is_debt else
             "REIT_INVIT" if is_reit_invit else "RIGHTS" if is_rights
             else "EQUITY")
    return {"is_sme": is_sme, "is_t2t": is_t2t, "is_etf": is_etf,
            "is_debt": is_debt, "is_reit_invit": is_reit_invit,
            "is_rights": is_rights, "is_suspended": suspended,
            "instrument_type": itype}


def build_master(listings: list[dict], as_of: _dt.date | None = None,
                 config: EligibilityConfig | None = None) -> pd.DataFrame:
    """Merge listings into one row per instrument (ISIN-canonical).

    Same symbol with different ISINs stays separate and is flagged
    ``symbol_collision``. Missing/invalid ISIN rows stay separate, flagged
    ``missing_isin``, discovery-only.
    """
    as_of = as_of or _dt.date.today()
    cfg = config or EligibilityConfig()
    by_isin: dict[str, list[dict]] = {}
    orphans: list[dict] = []
    for l in listings:
        (by_isin.setdefault(l["isin"], []) if l["isin"] else orphans).append(l)

    groups: list[tuple[str, list[dict]]] = [(k, v) for k, v in by_isin.items()]
    groups += [("", [o]) for o in orphans]

    # Symbol collisions: same exchange symbol claimed by >1 ISIN.
    sym_isins: dict[tuple[str, str], set[str]] = {}
    for isin, ls in by_isin.items():
        for l in ls:
            if l["symbol"]:
                sym_isins.setdefault((l["exchange"], l["symbol"]), set()).add(isin)
    colliding = {k for k, v in sym_isins.items() if len(v) > 1}

    rows = []
    for isin, ls in groups:
        flags = classify(ls)
        nse = next((l for l in ls if l["exchange"] == "NSE"), None)
        bse = next((l for l in ls if l["exchange"] == "BSE"), None)
        dates = [l["listing_date"] for l in ls if l["listing_date"]]
        listing_date = min(dates) if dates else None
        history_days = (as_of - listing_date).days if listing_date else None
        reasons = []
        if not isin:
            reasons.append("missing_isin")
        if flags["is_sme"] and not cfg.include_sme_in_tradable:
            reasons.append("sme")
        if flags["is_etf"] and not cfg.include_etf_in_tradable:
            reasons.append("etf")
        if flags["is_t2t"] and not cfg.include_t2t_in_tradable:
            reasons.append("trade_to_trade")
        if flags["is_suspended"] and not cfg.include_suspended_in_tradable:
            reasons.append("suspended")
        if flags.get("is_debt"):
            reasons.append("debt")
        if flags.get("is_reit_invit"):
            reasons.append("reit_invit")
        if flags.get("is_rights"):
            reasons.append("rights_entitlement")
        if history_days is None:
            reasons.append("unknown_listing_date")
        elif history_days < cfg.min_history_days:
            reasons.append(f"history_{history_days}d<{cfg.min_history_days}d")
        collision = any((l["exchange"], l["symbol"]) in colliding for l in ls)
        if collision:
            reasons.append("symbol_collision")
        rows.append({
            "isin": isin,
            "name": (nse or bse or ls[0])["name"],
            "instrument_type": flags["instrument_type"],
            "nse_symbol": nse["symbol"] if nse else "",
            "nse_series": nse["series"] if nse else "",
            "bse_code": bse["code"] if bse else "",
            "bse_symbol": bse["symbol"] if bse else "",
            "bse_group": bse["series"] if bse else "",
            "listing_date": listing_date.isoformat() if listing_date else "",
            "history_days": history_days,
            "is_sme": flags["is_sme"], "is_t2t": flags["is_t2t"],
            "is_etf": flags["is_etf"], "is_debt": flags.get("is_debt", False),
            "is_reit_invit": flags.get("is_reit_invit", False),
            "is_rights": flags.get("is_rights", False),
            "is_suspended": flags["is_suspended"],
            "missing_isin": not isin,
            "symbol_collision": collision,
            "in_discovery_universe": True,
            "in_tradable_universe": not reasons,
            "exclusion_reasons": ";".join(reasons),
            "as_of": as_of.isoformat(),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values(["in_tradable_universe", "nse_symbol", "bse_code"],
                            ascending=[False, True, True]).reset_index(drop=True)
    return df


def master_summary(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"instruments": 0}
    return {
        "instruments": int(len(df)),
        "with_isin": int((~df["missing_isin"]).sum()),
        "missing_isin": int(df["missing_isin"].sum()),
        "nse_listed": int((df["nse_symbol"] != "").sum()),
        "bse_listed": int((df["bse_code"] != "").sum()),
        "dual_listed": int(((df["nse_symbol"] != "") & (df["bse_code"] != "")).sum()),
        "sme": int(df["is_sme"].sum()), "t2t": int(df["is_t2t"].sum()),
        "etf": int(df["is_etf"].sum()), "suspended": int(df["is_suspended"].sum()),
        "debt": int(df["is_debt"].sum()) if "is_debt" in df else 0,
        "reit_invit": int(df["is_reit_invit"].sum()) if "is_reit_invit" in df else 0,
        "symbol_collisions": int(df["symbol_collision"].sum()),
        "discovery_universe": int(df["in_discovery_universe"].sum()),
        "tradable_universe": int(df["in_tradable_universe"].sum()),
    }


# Effective-date history (SQLite, shapes consistent with storage.py) --------
INSTRUMENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS instruments(
  isin TEXT PRIMARY KEY, name TEXT, instrument_type TEXT,
  first_seen TEXT, last_seen TEXT);
CREATE TABLE IF NOT EXISTS instrument_listings(
  isin TEXT, exchange TEXT, symbol TEXT, code TEXT, series TEXT,
  listing_date TEXT, valid_from TEXT, valid_to TEXT, source TEXT,
  PRIMARY KEY(isin, exchange, symbol, code, valid_from));
CREATE TABLE IF NOT EXISTS instrument_snapshots(
  snapshot_date TEXT, source TEXT, rows INTEGER, content_hash TEXT,
  PRIMARY KEY(snapshot_date, source));
"""


def connect_instruments(db_path: pathlib.Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.executescript(INSTRUMENT_SCHEMA)
    return con


def diff_snapshot(previous: list[dict], current: list[dict]) -> dict:
    """Pure diff between two listing snapshots (same exchange set).

    Returns new / removed (delisting candidates) / symbol_changes
    (same ISIN+exchange, different symbol or code) keyed by ISIN.
    """
    def key(l):
        return (l["isin"], l["exchange"]) if l["isin"] else \
            ("", l["exchange"], l["symbol"], l["code"])
    prev, cur = {key(l): l for l in previous}, {key(l): l for l in current}
    changes = []
    for k in prev.keys() & cur.keys():
        p, c = prev[k], cur[k]
        if (p["symbol"], p["code"]) != (c["symbol"], c["code"]):
            changes.append({"isin": c["isin"], "exchange": c["exchange"],
                            "old_symbol": p["symbol"], "new_symbol": c["symbol"],
                            "old_code": p["code"], "new_code": c["code"]})
    return {
        "new": [cur[k] for k in cur.keys() - prev.keys()],
        "removed": [prev[k] for k in prev.keys() - cur.keys()],
        "symbol_changes": changes,
        "unchanged": len(prev.keys() & cur.keys()) - len(changes),
    }


def apply_snapshot(con: sqlite3.Connection, listings: list[dict],
                   snapshot_date: _dt.date, source: str) -> dict:
    """Upsert a snapshot with valid_from/valid_to history. Returns counts.

    Listings for an exchange present in `source` but absent from this
    snapshot are closed at snapshot_date (delisting detection) — only for
    exchanges actually covered by this snapshot, so an NSE-only file never
    closes BSE listings.
    """
    d = snapshot_date.isoformat()
    exchanges = sorted({l["exchange"] for l in listings})
    seen_keys = set()
    opened = closed = 0
    for l in listings:
        if not l["isin"]:
            continue  # unidentified rows are reported, not historised
        con.execute(
            "INSERT INTO instruments(isin,name,instrument_type,first_seen,last_seen)"
            " VALUES(?,?,?,?,?) ON CONFLICT(isin) DO UPDATE SET"
            " name=excluded.name, last_seen=excluded.last_seen",
            (l["isin"], l["name"], classify([l])["instrument_type"], d, d))
        row = con.execute(
            "SELECT symbol,code,valid_from FROM instrument_listings WHERE"
            " isin=? AND exchange=? AND valid_to IS NULL",
            (l["isin"], l["exchange"])).fetchone()
        seen_keys.add((l["isin"], l["exchange"]))
        if row and (row[0], row[1]) == (l["symbol"], l["code"]):
            continue  # unchanged open listing
        if row:  # symbol/code change: close old, open new
            con.execute("UPDATE instrument_listings SET valid_to=? WHERE"
                        " isin=? AND exchange=? AND valid_to IS NULL",
                        (d, l["isin"], l["exchange"]))
            closed += 1
        con.execute(
            "INSERT OR REPLACE INTO instrument_listings VALUES(?,?,?,?,?,?,?,?,?)",
            (l["isin"], l["exchange"], l["symbol"], l["code"], l["series"],
             l["listing_date"].isoformat() if l["listing_date"] else None,
             d, None, source))
        opened += 1
    # Delisting detection for covered exchanges only.
    for ex in exchanges:
        open_rows = con.execute(
            "SELECT isin FROM instrument_listings WHERE exchange=?"
            " AND valid_to IS NULL", (ex,)).fetchall()
        for (isin,) in open_rows:
            if (isin, ex) not in seen_keys:
                con.execute("UPDATE instrument_listings SET valid_to=? WHERE"
                            " isin=? AND exchange=? AND valid_to IS NULL",
                            (d, isin, ex))
                closed += 1
    digest = hashlib.sha256(
        "|".join(sorted(f"{l['isin']}:{l['exchange']}:{l['symbol']}:{l['code']}"
                        for l in listings)).encode()).hexdigest()
    con.execute("INSERT OR REPLACE INTO instrument_snapshots VALUES(?,?,?,?)",
                (d, source, len(listings), digest))
    con.commit()
    return {"opened": opened, "closed": closed, "exchanges": exchanges,
            "content_hash": digest}


def export_master_csv(df: pd.DataFrame, path: pathlib.Path) -> pathlib.Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    return path
