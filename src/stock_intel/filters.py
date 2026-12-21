"""Uniform eligibility gates + NIFTY 200 overlay (21 Dec 2026).

Discovery is broad: eligible NSE/BSE equity instruments returned by
scanners / approved sources. NIFTY 200 membership is a benchmark /
liquidity / quality OVERLAY attribute only (`in_nifty200`,
`nifty200_overlay`, `overlay_metrics`) — never a tradability gate and
never a ranking bonus. Almost every audited Chartink scanner scans the
broad cash universe, so ETFs, penny stocks and illiquid names arrive
in bulk; the uniform gates below are therefore essential:

Hard flags (`filter_flags`, tradable=False, ranked below all tradable
rows), applied identically regardless of index membership or symbol:
  - known price below the floor (penny)
  - known 20-day average volume below the liquidity floor
  - scanner-day volume below the floor when no average is available
  - known price history below the minimum bars
  - known suspension (snapshot metadata)
  - F&O ineligibility ONLY when a strategy explicitly requires it
    (`filters.fno_required`, default False; F&O eligibility is a
    separate attribute, `fno_eligible`, from instrument metadata)

Empty `universe` means overlay UNAVAILABLE (missing/unverified/stale
membership data): membership is then unknown for every row, affects
nothing, and is reported as such — never fail-open into a gate.

Warnings (`filter_warnings`, tradable unchanged): data needed to verify a
gate is missing (unverified price, unverified average liquidity,
scanner-day volume proxy, unverified price history). Unverified is
stated, never silently treated as verified — but it does not by itself
demote a stock, because pre-market runs often lack snapshots for every
candidate. Policy decision (21 Dec 2026): verified history is NOT
required for tradability under the current configurable policy
(`filters.require_verified_history`, default False); known history below
`min_history_bars` is a hard exclusion, missing history is an explicit
warning. Setting require_verified_history=True makes missing history a
hard exclusion instead. Warnings are displayed in report Section E
separately from hard exclusions, including for tradable stocks.

Flag, don't silently drop: the report must show what was excluded and why
(esp. cash-segment scanner noise such as SC07/SC15/SC21).
"""
from __future__ import annotations
import pandas as pd

def apply_filters(agg: pd.DataFrame, profile: dict, universe: set[str],
                  snapshots: dict[str, dict] | None = None) -> pd.DataFrame:
    f = profile["filters"]
    out = agg.copy()
    flags, warnings, overlay, member, fno = [], [], [], [], []
    for _, r in out.iterrows():
        fl, wn = [], []
        if universe:
            is_member = str(r["symbol"]).upper() in universe
            member.append(is_member)
            overlay.append("member" if is_member else "non-member")
        else:
            member.append(pd.NA)
            overlay.append("UNAVAILABLE")
        snap = (snapshots or {}).get(r["symbol"], {})
        fno_val = snap.get("fno_eligible", r.get("fno_eligible"))
        fno.append(pd.NA if fno_val is None or (isinstance(fno_val, float)
                   and pd.isna(fno_val)) else bool(fno_val))
        if snap.get("suspended") or r.get("suspended") is True:
            fl.append("suspended")
        if f.get("fno_required") and fno[-1] is not True:
            fl.append("F&O eligibility required by strategy, not verified eligible")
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
                wn.append("avg liquidity unverified (scanner-day volume proxy)")
        else:
            wn.append("liquidity unverified (no volume data)")
        bars = snap.get("bars", r.get("bars"))
        if bars is not None and pd.notna(bars):
            if bars < f["min_history_bars"]:
                fl.append("insufficient price history")
        elif f.get("require_verified_history"):
            fl.append("price history unverified (verified history required)")
        else:
            wn.append("price history unverified (no history data)")
        flags.append("; ".join(fl))
        warnings.append("; ".join(wn))
    out["filter_flags"] = flags
    out["filter_warnings"] = warnings
    out["in_nifty200"] = pd.array(member, dtype="boolean")
    out["nifty200_overlay"] = overlay
    out["fno_eligible"] = pd.array(fno, dtype="boolean")
    out["tradable"] = out["filter_flags"] == ""
    return out

def overlay_metrics(df: pd.DataFrame) -> dict:
    """NIFTY 200 overlay statistics, separately available for reporting.

    Counts only; membership never affects tradability or ranking.
    """
    if df is None or df.empty or "nifty200_overlay" not in df:
        return {"overlay_status": "UNAVAILABLE", "discoveries": 0,
                "members": 0, "non_members": 0, "tradable_members": 0,
                "tradable_non_members": 0}
    ov = df["nifty200_overlay"]
    tradable = df["tradable"].astype(bool) if "tradable" in df else pd.Series(True, index=df.index)
    return {
        "overlay_status": "UNAVAILABLE" if (ov == "UNAVAILABLE").all() else "available",
        "discoveries": int(len(df)),
        "members": int((ov == "member").sum()),
        "non_members": int((ov == "non-member").sum()),
        "tradable_members": int((tradable & (ov == "member")).sum()),
        "tradable_non_members": int((tradable & (ov == "non-member")).sum()),
    }
