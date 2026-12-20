"""Unified daily analytics snapshot (Phase 3, SHADOW_ONLY).

Runs regime + sector rotation + relative strength over stored EOD
bars and persists results with provenance. Current real-data reality
(21 Dec 2026): BSE equity EOD history only; NSE bhavcopy and NSE
index files returned HTTP 403, so there is NO real index/sector
history yet. Therefore:

- Benchmark = explicitly labelled equal-weight proxy built from
  eligible BSE A/B-group bars (daily mean return, winsorised at
  +/-20% to damp unadjusted corporate-action jumps). It is never
  called NIFTY and is not comparable to a cap-weighted index.
- Sector rotation = UNAVAILABLE (no sector index/membership data);
  engine is fixture-tested, rankings are not fabricated.
- Prices are UNADJUSTED; splits/bonuses distort individual series.

Shadow output must not feed V1 reports/signals/schedules.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import pathlib
import sqlite3
import uuid

import pandas as pd

from . import regime as regime_mod
from . import relative_strength as rs_mod
from . import sector_rotation as sector_mod

METHODOLOGY_VERSION = "unified-snapshot-v1.0"
PROXY_LABEL = ("BSE A/B-group equal-weight proxy (unadjusted, "
               "winsorised +/-20%; NOT a NIFTY index)")
ELIGIBLE_SERIES = {"A", "B"}

ANALYTICS_SCHEMA = """
CREATE TABLE IF NOT EXISTS analytics_runs(
  run_id TEXT PRIMARY KEY, as_of TEXT, started_at TEXT, finished_at TEXT,
  status TEXT, methodology_version TEXT, benchmark_label TEXT,
  data_status TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS regime_snapshots(
  run_id TEXT, trading_date TEXT, regime TEXT, confidence REAL,
  composite_score REAL, trend_score REAL, breadth_score REAL,
  volatility_score REAL, momentum_score REAL, data_coverage REAL,
  missing_inputs TEXT, warnings TEXT, evidence TEXT,
  benchmark_label TEXT, methodology_version TEXT, source TEXT,
  exchange TEXT, retrieved_at TEXT, data_status TEXT,
  PRIMARY KEY(run_id, trading_date));
CREATE TABLE IF NOT EXISTS sector_snapshots(
  run_id TEXT, trading_date TEXT, sector TEXT, score REAL,
  classification TEXT, returns_pct TEXT, rs_vs_benchmark_3m REAL,
  acceleration REAL, breadth_pct_above_ema50 REAL, data_coverage REAL,
  leading_stocks TEXT, evidence TEXT, methodology_version TEXT,
  source TEXT, exchange TEXT, retrieved_at TEXT, data_status TEXT,
  PRIMARY KEY(run_id, trading_date, sector));
CREATE TABLE IF NOT EXISTS sector_constituents_history(
  sector TEXT, isin TEXT, symbol TEXT, valid_from TEXT, valid_to TEXT,
  source TEXT, retrieved_at TEXT, data_status TEXT,
  PRIMARY KEY(sector, isin, valid_from));
CREATE TABLE IF NOT EXISTS relative_strength_snapshots(
  run_id TEXT, trading_date TEXT, isin TEXT, symbol TEXT, sector TEXT,
  score REAL, classification TEXT, returns_pct TEXT, rs_pct_points TEXT,
  rs_acceleration REAL, distance_from_52w_high_pct REAL,
  relative_volume REAL, liquidity_eligible INTEGER, evidence TEXT,
  data_coverage REAL, benchmark_label TEXT, methodology_version TEXT,
  source TEXT, exchange TEXT, retrieved_at TEXT, data_status TEXT,
  PRIMARY KEY(run_id, trading_date, isin));
CREATE TABLE IF NOT EXISTS analytics_data_quality(
  run_id TEXT, trading_date TEXT, check_name TEXT, status TEXT,
  detail TEXT, created_at TEXT);
"""


def connect_analytics(db_path: pathlib.Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(ANALYTICS_SCHEMA)
    return con


def load_bars(con: sqlite3.Connection, *, as_of: _dt.date,
              exchange: str = "BSE", eligible_only: bool = False) -> pd.DataFrame:
    """Stored bars with trading_date <= as_of. Note: backfilled bars
    were retrieved after their trading date; price look-ahead is
    prevented by the trading_date bound, retrieval-time point-in-time
    is disclosed in the report (not claimed)."""
    sql = ("SELECT trading_date, isin, symbol, security_code, series, open,"
           " high, low, close, volume, turnover, source, status"
           " FROM ohlcv_bars NOT INDEXED WHERE exchange=? AND trading_date<=?")
    if eligible_only:
        sql += " AND series IN ('A','B') AND isin LIKE 'INE%' AND close>0"
    rows = con.execute(sql,  # sequential scan; pivots sort downstream
                       (exchange, as_of.isoformat())).fetchall()
    return pd.DataFrame([dict(r) for r in rows])


def eligible_bars(bars: pd.DataFrame) -> pd.DataFrame:
    if bars.empty:
        return bars
    return bars[bars["series"].isin(ELIGIBLE_SERIES)
                & bars["isin"].str.startswith("INE", na=False)
                & (bars["close"] > 0)].copy()


def proxy_benchmark(bars: pd.DataFrame) -> pd.Series:
    """Equal-weight index level (base 100) from eligible bars."""
    el = eligible_bars(bars)
    if el.empty:
        return pd.Series(dtype=float)
    piv = el.pivot_table(index="trading_date", columns="isin",
                         values="close", aggfunc="last").sort_index()
    rets = piv.pct_change(fill_method=None).clip(-0.20, 0.20)
    daily = rets.mean(axis=1, skipna=True).fillna(0.0)
    level = 100 * (1 + daily).cumprod()
    level.index = pd.to_datetime(level.index).date
    return level


def breadth_inputs(bars: pd.DataFrame, as_of: _dt.date) -> dict:
    el = eligible_bars(bars)
    out = {"pct_above_ema20": None, "pct_above_ema50": None,
           "adv_dec_ratio": None, "new_highs": None, "new_lows": None,
           "universe": 0, "window_sessions": 0}
    if el.empty:
        return out
    piv = el.pivot_table(index="trading_date", columns="isin",
                         values="close", aggfunc="last").sort_index()
    out["window_sessions"] = int(len(piv))
    last = piv.iloc[-1]
    out["universe"] = int(last.notna().sum())
    for span, key in ((20, "pct_above_ema20"), (50, "pct_above_ema50")):
        if len(piv) >= span:
            ema = piv.ewm(span=span, adjust=False).mean().iloc[-1]
            both = pd.concat([last, ema], axis=1).dropna()
            if len(both):
                out[key] = round(float((both.iloc[:, 0]
                                        > both.iloc[:, 1]).mean() * 100), 2)
    if len(piv) >= 2:
        chg = piv.iloc[-1] - piv.iloc[-2]
        adv, dec = int((chg > 0).sum()), int((chg < 0).sum())
        out["adv_dec_ratio"] = round(adv / dec, 3) if dec else None
        out["advancers"], out["decliners"] = adv, dec
    if len(piv) >= 60:
        hi = piv.iloc[:-1].max()
        lo = piv.iloc[:-1].min()
        out["new_highs"] = int((last >= hi).sum())
        out["new_lows"] = int((last <= lo).sum())
        out["high_low_window"] = int(len(piv) - 1)
    return out


def build_snapshot(*, as_of: _dt.date, bars: pd.DataFrame,
                   sector_closes: dict | None = None,
                   benchmark_close=None,
                   benchmark_label: str | None = None) -> dict:
    """Pure snapshot construction (no DB writes) — deterministic for
    identical inputs, which the replay test relies on."""
    if bars is not None and not bars.empty:
        bars = bars[pd.to_datetime(bars["trading_date"]).dt.date <= as_of]
    proxy = proxy_benchmark(bars) if benchmark_close is None else None
    bench = benchmark_close if benchmark_close is not None else proxy
    label = benchmark_label or PROXY_LABEL
    breadth = breadth_inputs(bars, as_of)
    regime = regime_mod.classify_regime(
        as_of=as_of, benchmark_close=bench, benchmark_label=label,
        pct_above_ema20=breadth["pct_above_ema20"],
        pct_above_ema50=breadth["pct_above_ema50"],
        adv_dec_ratio=breadth["adv_dec_ratio"],
        new_highs=breadth["new_highs"], new_lows=breadth["new_lows"])
    sectors = sector_mod.score_sectors(
        as_of=as_of, sector_closes=sector_closes, benchmark_close=bench,
        benchmark_label=label,
        membership_note=("no sector index/membership history ingested "
                         "(NSE index files HTTP 403); sector rotation "
                         "UNAVAILABLE" if not sector_closes else ""))
    rs = rs_mod.compute_relative_strength(
        as_of=as_of, bars=eligible_bars(bars), benchmark_close=bench,
        benchmark_label=label)
    sessions = sorted(bars["trading_date"].unique()) if not bars.empty else []
    return {
        "as_of": as_of.isoformat(), "shadow_only": True,
        "methodology_version": METHODOLOGY_VERSION,
        "benchmark_label": label,
        "coverage": {
            "exchange": "BSE", "sessions": len(sessions),
            "first_session": str(sessions[0]) if sessions else None,
            "last_session": str(sessions[-1]) if sessions else None,
            "bars": int(len(bars)),
            "eligible_bars": int(len(eligible_bars(bars))),
            "breadth": breadth,
            "index_history": "UNAVAILABLE (NSE index files HTTP 403)",
            "sector_history": "UNAVAILABLE",
            "nse_equity_history": "MANUAL_REQUIRED (bhavcopy HTTP 403)",
            "prices": "UNADJUSTED (corporate actions not ingested)",
        },
        "regime": regime.to_dict(),
        "sector_rotation": sectors,
        "relative_strength": rs,
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
    }


def snapshot_digest(snapshot: dict) -> str:
    """Stable digest excluding generated_at — replay determinism check."""
    payload = {k: v for k, v in snapshot.items() if k != "generated_at"}
    return hashlib.sha256(json.dumps(payload, sort_keys=True,
                                     default=str).encode()).hexdigest()


def persist_snapshot(con: sqlite3.Connection, snapshot: dict,
                     *, source: str = "bse_bhavcopy_file",
                     exchange: str = "BSE") -> str:
    run_id = uuid.uuid4().hex[:16]
    now = _dt.datetime.now(_dt.timezone.utc).isoformat()
    as_of = snapshot["as_of"]
    con.execute("INSERT INTO analytics_runs VALUES(?,?,?,?,?,?,?,?,?)",
                (run_id, as_of, now, now, "OK", METHODOLOGY_VERSION,
                 snapshot["benchmark_label"], "SHADOW_ONLY",
                 f"digest={snapshot_digest(snapshot)}"))
    r = snapshot["regime"]
    con.execute(
        "INSERT OR REPLACE INTO regime_snapshots VALUES("
        + ",".join("?" * 19) + ")",
        (run_id, as_of, r["regime"], r["confidence"], r["composite_score"],
         r["trend_score"], r["breadth_score"], r["volatility_score"],
         r["momentum_score"], r["data_coverage"],
         json.dumps(r["missing_inputs"]), json.dumps(r["warnings"]),
         json.dumps(r["evidence"]), snapshot["benchmark_label"],
         r["methodology_version"], source, exchange, now, "SHADOW_ONLY"))
    for s in snapshot["sector_rotation"].get("sectors", []):
        con.execute(
            "INSERT OR REPLACE INTO sector_snapshots VALUES("
            + ",".join("?" * 17) + ")",
            (run_id, as_of, s["sector"], s["score"], s["classification"],
             json.dumps(s["returns_pct"]), s["rs_vs_benchmark_3m"],
             s["acceleration"], s["breadth_pct_above_ema50"],
             s["data_coverage"], json.dumps(s["leading_stocks"]),
             json.dumps(s["evidence"]),
             snapshot["sector_rotation"]["methodology_version"],
             source, exchange, now, "SHADOW_ONLY"))
    for st in snapshot["relative_strength"].get("stocks", []):
        con.execute(
            "INSERT OR REPLACE INTO relative_strength_snapshots VALUES("
            + ",".join("?" * 21) + ")",
            (run_id, as_of, st["isin"], st["symbol"], st["sector"],
             st["score"], st["classification"],
             json.dumps(st["returns_pct"]), json.dumps(st["rs_pct_points"]),
             st["rs_acceleration"], st["distance_from_52w_high_pct"],
             st["relative_volume"], int(st["liquidity_eligible"]),
             json.dumps(st["evidence"]), st["data_coverage"],
             snapshot["benchmark_label"],
             snapshot["relative_strength"]["methodology_version"],
             source, exchange, now, "SHADOW_ONLY"))
    for check, status, detail in (
            ("coverage", "SHADOW_ONLY", json.dumps(snapshot["coverage"])),
            ("sector_rotation", snapshot["sector_rotation"]["status"],
             "; ".join(snapshot["sector_rotation"].get("warnings", []))),
            ("regime_missing_inputs",
             "PARTIAL" if r["missing_inputs"] else "OK",
             ", ".join(r["missing_inputs"]))):
        con.execute("INSERT INTO analytics_data_quality VALUES(?,?,?,?,?,?)",
                    (run_id, as_of, check, status, detail, now))
    con.commit()
    return run_id


def render_report(snapshot: dict) -> str:
    r, sec, rs, cov = (snapshot["regime"], snapshot["sector_rotation"],
                       snapshot["relative_strength"], snapshot["coverage"])
    L = []
    L.append(f"# Daily market intelligence — SHADOW ONLY (Phase 3 V2)")
    L.append(f"\nAs of **{snapshot['as_of']}** · generated "
             f"{snapshot['generated_at']} · methodology "
             f"{snapshot['methodology_version']} · **not** the V1 A–H "
             f"report, feeds no signals/schedules.")
    L.append(f"\nBenchmark: {snapshot['benchmark_label']}")
    L.append("\n## A. Market regime and breadth")
    L.append(f"- Regime: **{r['regime']}** (confidence {r['confidence']}, "
             f"composite {r['composite_score']}, coverage "
             f"{r['data_coverage']:.0%})")
    L.append(f"- Scores: trend {r['trend_score']}, breadth "
             f"{r['breadth_score']}, momentum {r['momentum_score']}, "
             f"volatility(calm) {r['volatility_score']}")
    for e in r["evidence"]:
        L.append(f"- {e}")
    for w in r["warnings"]:
        L.append(f"- ⚠ {w}")
    L.append("\n## B. Index trend and volatility")
    L.append("- Real index history (NIFTY 50/100/200/500, Bank Nifty, "
             "India VIX): **UNAVAILABLE** — NSE index files returned "
             "HTTP 403; not substituted with unofficial data.")
    L.append(f"- Proxy benchmark returns %: {rs['benchmark_returns_pct']}")
    L.append("\n## C. Sector rotation")
    if sec["status"] != "OK":
        L.append("- **UNAVAILABLE** — no sector index/membership history "
                 "ingested. Rankings are not fabricated.")
    else:
        for s in sec["sectors"]:
            L.append(f"- {s['sector']}: {s['score']} ({s['classification']})")
    L.append("\n## D. Top five leading sectors")
    L.append(f"- {sec['top_leading'] or 'UNAVAILABLE'}")
    L.append("\n## E. Top five improving sectors")
    L.append(f"- {sec['top_improving'] or 'UNAVAILABLE'}")
    L.append("\n## F. Top 30 relative-strength stocks")
    L.append(f"Universe evaluated {rs['universe_evaluated']}, liquidity-"
             f"eligible {rs['liquidity_eligible']} (BSE A/B, unadjusted).")
    L.append("\n| # | Symbol | Score | Class | RS 1m pp | RS 3m pp | "
             "% from high | Rel vol |")
    L.append("|---|---|---|---|---|---|---|---|")
    for i, st in enumerate(rs["top30"], 1):
        L.append(f"| {i} | {st['symbol']} | {st['score']} | "
                 f"{st['classification']} | {st['rs_pct_points'].get('1m')} "
                 f"| {st['rs_pct_points'].get('3m')} | "
                 f"{st['distance_from_52w_high_pct']} | "
                 f"{st['relative_volume']} |")
    L.append("\n## G. Emerging leaders")
    for st in rs["emerging_leaders"]:
        L.append(f"- {st['symbol']} score {st['score']}: "
                 + "; ".join(st["evidence"]))
    if not rs["emerging_leaders"]:
        L.append("- none classified EMERGING LEADER in eligible universe")
    L.append("\n## H. Weakening stocks and sectors")
    for st in rs["weakening_leaders"]:
        L.append(f"- {st['symbol']} score {st['score']}, RS acceleration "
                 f"{st['rs_acceleration']}pp")
    if not rs["weakening_leaders"]:
        L.append("- no weakening leaders detected by current rules")
    L.append(f"- Weakest sectors: {sec['weakest'] or 'UNAVAILABLE'}")
    L.append("\n## I. Data coverage and reliability")
    for k, v in cov.items():
        L.append(f"- {k}: {v}")
    L.append("\n## J. Research observations and limitations")
    L.append("- Shadow research only. No BUY/SELL is issued from regime, "
             "sector or relative-strength output alone.")
    L.append("- Prices unadjusted; corporate actions not ingested, so "
             "individual RS/breadth values around splits/bonuses may be "
             "distorted. Proxy winsorisation dampens but does not fix this.")
    L.append("- BSE-only history; NSE equity/index history blocked "
             "(HTTP 403) pending manual files or broker selection.")
    L.append("- Backfilled bars were retrieved after their trading dates; "
             "calculations use trading-date point-in-time only.")
    return "\n".join(L) + "\n"
