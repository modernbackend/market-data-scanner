"""Universe concepts — all dynamic, no hardcoded symbols (21 Dec 2026).

- instrument_universe: eligible NSE/BSE instruments from the instrument
  master (dynamically sourced exchange files), by metadata attributes.
- discovery_universe: symbols returned by scanners / approved discovery
  tools this run. The only source of candidates.
- tradable_universe: discoveries passing eligibility/liquidity/data-
  quality gates uniformly (filters.py `tradable` flag). Broad: index
  membership is NOT a gate. NIFTY 200 is an overlay attribute/metrics
  only (filters.overlay_metrics); F&O eligibility is separate metadata,
  gating only strategies that explicitly require it.
- candidate_universe: ranked tradable discoveries, rank order — the only
  symbols eligible for strategy evaluation / signal generation.
- monitoring_universe: dynamically generated from top-ranked candidates
  + open paper positions + authorised events (monitoring.py). There is
  no permanent symbol-based monitoring universe.
"""
from __future__ import annotations
import pandas as pd

def _symbols(df) -> list[str]:
    if df is None or getattr(df, "empty", True) or "symbol" not in df:
        return []
    return [str(s).upper() for s in df["symbol"]]

def discovery_symbols(results) -> list[str]:
    """Discovery universe from scanner/source results (DataFrame or rows)."""
    if isinstance(results, pd.DataFrame):
        return list(dict.fromkeys(_symbols(results)))
    out = []
    for r in results or []:
        sym = str(r.get("symbol", "") if isinstance(r, dict) else r).strip().upper()
        if sym and sym not in out:
            out.append(sym)
    return out

def tradable_symbols(ranked) -> list[str]:
    if ranked is None or ranked.empty or "symbol" not in ranked:
        return []
    df = ranked[ranked["tradable"].astype(bool)] if "tradable" in ranked else ranked
    return _symbols(df)

def candidate_symbols(ranked, limit: int | None = None) -> list[str]:
    """Ranked tradable discoveries in rank order, from data alone."""
    if ranked is None or ranked.empty or "symbol" not in ranked:
        return []
    df = ranked
    if "tradable" in df:
        df = df[df["tradable"].astype(bool)]
    if "rank" in df:
        df = df.sort_values("rank")
    symbols = _symbols(df)
    return symbols[:limit] if limit is not None else symbols

def excluded_candidates(ranked) -> list[dict]:
    """Non-tradable discoveries with their gate reasons (report Section E)."""
    if ranked is None or ranked.empty or "tradable" not in ranked:
        return []
    out = []
    for _, r in ranked[~ranked["tradable"].astype(bool)].iterrows():
        out.append({"symbol": str(r["symbol"]).upper(),
                    "reason": str(r.get("filter_flags", "") or "gate failure")})
    return out
