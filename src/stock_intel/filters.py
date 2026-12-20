"""Universe / liquidity / quality filters — the mandatory overlay.

Almost every audited Chartink scanner (20 Dec 2026) scans the broad cash
universe, so ETFs, penny stocks and illiquid names arrive in bulk. This
overlay is therefore essential, not cosmetic:

Hard flags (`filter_flags`, tradable=False, ranked below all tradable rows):
  - outside the NIFTY 200 universe file
  - known price below the floor (penny)
  - known 20-day average volume below the liquidity floor
  - scanner-day volume below the floor when no average is available
  - known price history below the minimum bars

Warnings (`filter_warnings`, tradable unchanged): data needed to verify a
gate is missing (e.g. no average-volume snapshot). Unverified is stated,
never silently treated as verified — but it does not by itself demote a
stock, because pre-market runs often lack snapshots for every candidate.

Flag, don't silently drop: the report must show what was excluded and why
(esp. cash-segment scanner noise such as SC07/SC15/SC21).
"""
from __future__ import annotations
import pandas as pd

def apply_filters(agg: pd.DataFrame, profile: dict, universe: set[str],
                  snapshots: dict[str, dict] | None = None) -> pd.DataFrame:
    f = profile["filters"]
    out = agg.copy()
    flags, warnings = [], []
    for _, r in out.iterrows():
        fl, wn = [], []
        if universe and r["symbol"] not in universe:
            fl.append("outside NIFTY 200 universe")
        snap = (snapshots or {}).get(r["symbol"], {})
        price = snap.get("close", r.get("close"))
        if pd.notna(price):
            if price < f["min_price_inr"]:
                fl.append(f"price < Rs{f['min_price_inr']}")
        else:
            wn.append("price unverified")
        avg_vol = snap.get("avg_volume_20")
        if avg_vol is not None and pd.notna(avg_vol):
            if avg_vol < f["min_avg_daily_volume"]:
                fl.append("illiquid (avg vol below floor)")
        elif pd.notna(r.get("volume")):
            # No average available: scanner-day volume is a weaker proxy,
            # but a sub-floor print is still a hard liquidity failure.
            if r["volume"] < f["min_avg_daily_volume"]:
                fl.append("illiquid (scanner-day vol below floor, avg unavailable)")
            else:
                wn.append("avg liquidity unverified (scanner-day vol only)")
        else:
            wn.append("liquidity unverified (no volume data)")
        bars = snap.get("bars")
        if bars is not None and pd.notna(bars) and bars < f["min_history_bars"]:
            fl.append("insufficient price history")
        flags.append("; ".join(fl))
        warnings.append("; ".join(wn))
    out["filter_flags"] = flags
    out["filter_warnings"] = warnings
    out["tradable"] = out["filter_flags"] == ""
    return out
