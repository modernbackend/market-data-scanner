"""Relative-strength engine (Phase 3, SHADOW_ONLY).

RS = stock return - benchmark return (percentage points), computed on
matching session counts from UNADJUSTED closes (corporate actions not
yet ingested — splits/bonuses can distort individual RS values; the
snapshot report discloses this). Relative strength alone never issues
a BUY signal; classifications are research labels with evidence.

Benchmark must be honestly labelled by the caller: a real index when
index history exists, otherwise an explicitly named proxy. This
module never renames a proxy to NIFTY.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt
import math

import pandas as pd

from .common import PERIODS, as_series, clip, ema, pct_return

METHODOLOGY_VERSION = "relative-strength-v1.0"


@dataclasses.dataclass(frozen=True)
class RSConfig:
    min_sessions: int = 63               # need at least 3m history to rank
    min_median_turnover_inr: float = 5_000_000   # ₹50 lakh/day liquidity gate
    min_price_inr: float = 20.0
    top_n: int = 30


@dataclasses.dataclass
class StockRS:
    isin: str
    symbol: str
    sector: str
    last_close: float
    sessions: int
    returns_pct: dict
    rs_pct_points: dict                  # period -> stock minus benchmark
    rs_acceleration: float | None        # RS 1m minus RS 3m/3
    above_ema20: bool | None
    above_ema50: bool | None
    distance_from_52w_high_pct: float | None
    relative_volume: float | None        # 20d avg vol / 60d avg vol
    median_turnover_20d_inr: float | None
    liquidity_eligible: bool
    score: float                         # 0-100 composite, see _score
    classification: str                  # STRONG LEADER|EMERGING LEADER|CONFIRMED LEADER|NEUTRAL|WEAK
    evidence: list[str]
    data_coverage: float

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def _score(rs: dict, accel, above50, dist_high) -> float:
    """Weighted tanh mapping of RS horizons; renormalised on available."""
    parts = []
    for period, weight, scale in (("1m", 25, 8), ("3m", 35, 15),
                                  ("6m", 25, 25), ("12m", 15, 40)):
        v = rs.get(period)
        if v is not None:
            parts.append((clip(50 + 50 * math.tanh(v / scale)), weight))
    if accel is not None:
        parts.append((clip(50 + 50 * math.tanh(accel / 6)), 15))
    if above50 is not None:
        parts.append((75.0 if above50 else 25.0, 10))
    if dist_high is not None:
        parts.append((clip(100 + dist_high * 2), 10))  # -25% -> 50
    if not parts:
        return 0.0
    return sum(v * w for v, w in parts) / sum(w for _, w in parts)


def _classify(score, rs, accel, above50, dist_high) -> str:
    rs1, rs3, rs6 = rs.get("1m"), rs.get("3m"), rs.get("6m")
    if score < 40 or (rs3 is not None and rs3 < -10):
        return "WEAK"
    confirmed = (rs3 is not None and rs3 > 0 and rs6 is not None
                 and rs6 > 0 and above50 and dist_high is not None
                 and dist_high >= -10 and score >= 65)
    if confirmed:
        return "CONFIRMED LEADER"
    if score >= 70 and rs3 is not None and rs3 > 0:
        return "STRONG LEADER"
    emerging = (rs1 is not None and rs1 > 0 and accel is not None
                and accel > 0 and score >= 55)
    if emerging:
        return "EMERGING LEADER"
    return "NEUTRAL"


def compute_relative_strength(*, as_of: _dt.date, bars: pd.DataFrame,
                              benchmark_close, benchmark_label: str,
                              sector_by_isin: dict | None = None,
                              sector_closes: dict | None = None,
                              config: RSConfig | None = None) -> dict:
    """bars: long DataFrame with columns trading_date, isin, symbol,
    close, volume, turnover (one exchange; caller filters universe).
    Only bars with trading_date <= as_of are used (no look-ahead)."""
    cfg = config or RSConfig()
    sector_by_isin = sector_by_isin or {}
    bench = as_series(benchmark_close, as_of)
    bench_rets = {p: pct_return(bench, n) for p, n in PERIODS.items()}
    warnings = []
    if len(bench) == 0:
        return {"status": "UNAVAILABLE", "as_of": as_of.isoformat(),
                "methodology_version": METHODOLOGY_VERSION,
                "benchmark_label": benchmark_label, "stocks": [],
                "top30": [], "emerging_leaders": [], "confirmed_leaders": [],
                "weakening_leaders": [], "sector_leaders": {},
                "warnings": ["no benchmark series; RS refused rather than "
                             "computed against an invented benchmark"],
                "shadow_only": True}
    if bars is None or bars.empty:
        warnings.append("no bars supplied")
        bars = pd.DataFrame(columns=["trading_date", "isin", "symbol",
                                     "close", "volume", "turnover"])
    b = bars.copy()
    b["trading_date"] = pd.to_datetime(b["trading_date"]).dt.date
    b = b[b["trading_date"] <= as_of].sort_values(["isin", "trading_date"])
    sector_rets = {}
    if sector_closes:
        for name, closes in sector_closes.items():
            s = as_series(closes, as_of)
            sector_rets[name] = {p: pct_return(s, n)
                                 for p, n in PERIODS.items()}
    results: list[StockRS] = []
    if not b.empty:
        # Vectorised pivots (Phase 3 real-data scale: ~2.6k stocks x
        # 259 sessions); per-stock pandas loops were too slow.
        closes_p = b.pivot_table(index="trading_date", columns="isin",
                                 values="close", aggfunc="last").sort_index()
        closes_p = closes_p.where(closes_p > 0)
        vol_p = b.pivot_table(index="trading_date", columns="isin",
                              values="volume", aggfunc="last").reindex(
                                  index=closes_p.index, columns=closes_p.columns)
        turn_p = b.pivot_table(index="trading_date", columns="isin",
                               values="turnover", aggfunc="last").reindex(
                                   index=closes_p.index, columns=closes_p.columns)
        ema20_p = closes_p.ewm(span=20, adjust=False).mean()
        ema50_p = closes_p.ewm(span=50, adjust=False).mean()
        symbols = b.groupby("isin")["symbol"].last().to_dict()
        sessions_ct = closes_p.notna().sum()
        last_close = closes_p.apply(lambda c: c.dropna().iloc[-1]
                                    if c.notna().any() else None)
        high_window = closes_p.iloc[-252:].max()
        med_turn = turn_p.iloc[-20:].median()
        rel_vol_s = (vol_p.iloc[-20:].mean() / vol_p.iloc[-60:].mean()
                     if len(vol_p) >= 60 else pd.Series(dtype=float))
        ret_p = {}
        for period, n in PERIODS.items():
            if len(closes_p) > n:
                ret_p[period] = (closes_p.iloc[-1] / closes_p.iloc[-n - 1]
                                 - 1) * 100
            else:
                ret_p[period] = pd.Series(dtype=float)
        for isin in closes_p.columns:
            if not isin or sessions_ct.get(isin, 0) < cfg.min_sessions:
                continue
            last = last_close.get(isin)
            if last is None or pd.isna(last):
                continue
            rets = {}
            for period in PERIODS:
                v = ret_p[period].get(isin) if len(ret_p[period]) else None
                # require the stock itself traded at both ends
                n = PERIODS[period]
                ok = len(closes_p) > n and pd.notna(closes_p[isin].iloc[-1]) \
                    and pd.notna(closes_p[isin].iloc[-n - 1])
                rets[period] = float(v) if (ok and v is not None
                                            and pd.notna(v)) else None
            rs = {p_: (rets[p_] - bench_rets[p_]) if (rets[p_] is not None
                                                      and bench_rets[p_] is not None)
                  else None for p_ in PERIODS}
            accel = (rs["1m"] - rs["3m"] / 3) if (rs["1m"] is not None
                                                   and rs["3m"] is not None) else None
            e20 = ema20_p[isin].iloc[-1]; e50 = ema50_p[isin].iloc[-1]
            window_len = min(252, len(closes_p))
            dist_high = float((last / high_window[isin] - 1) * 100) \
                if pd.notna(high_window.get(isin)) else None
            rv = rel_vol_s.get(isin) if len(rel_vol_s) else None
            rel_vol = float(rv) if rv is not None and pd.notna(rv) and rv > 0 else None
            mt = med_turn.get(isin)
            med_turnover = float(mt) if mt is not None and pd.notna(mt) else None
            eligible = bool(last >= cfg.min_price_inr
                            and med_turnover is not None
                            and med_turnover >= cfg.min_median_turnover_inr)
            sector = sector_by_isin.get(isin, "")
            above50 = bool(last > e50) if pd.notna(e50) else None
            score = _score(rs, accel, above50, dist_high)
            cls = _classify(score, rs, accel, above50, dist_high)
            evidence = []
            if rs["3m"] is not None:
                evidence.append(f"RS 3m {rs['3m']:+.2f}pp vs {benchmark_label}")
            if rs["1m"] is not None:
                evidence.append(f"RS 1m {rs['1m']:+.2f}pp")
            if accel is not None:
                evidence.append(f"RS acceleration {accel:+.2f}pp")
            if dist_high is not None:
                evidence.append(f"{dist_high:.1f}% from {window_len}-session high")
            if rel_vol is not None:
                evidence.append(f"relative volume {rel_vol:.2f}x")
            if sector and sector in sector_rets and rets["3m"] is not None \
                    and sector_rets[sector]["3m"] is not None:
                evidence.append(f"RS vs sector 3m "
                                f"{rets['3m'] - sector_rets[sector]['3m']:+.2f}pp")
            if not eligible:
                evidence.append("fails liquidity/price gate; excluded from top lists")
            coverage = sum(1 for v in rs.values() if v is not None) / len(rs)
            results.append(StockRS(
                isin=isin, symbol=str(symbols.get(isin, "")), sector=sector,
                last_close=float(last), sessions=int(sessions_ct[isin]),
                returns_pct={k: round(v, 2) if v is not None else None
                             for k, v in rets.items()},
                rs_pct_points={k: round(v, 2) if v is not None else None
                               for k, v in rs.items()},
                rs_acceleration=round(accel, 2) if accel is not None else None,
                above_ema20=bool(last > e20) if pd.notna(e20) else None,
                above_ema50=above50,
                distance_from_52w_high_pct=round(dist_high, 2)
                if dist_high is not None else None,
                relative_volume=round(rel_vol, 3) if rel_vol else None,
                median_turnover_20d_inr=med_turnover,
                liquidity_eligible=eligible, score=round(score, 2),
                classification=cls, evidence=evidence,
                data_coverage=round(coverage, 3)))
    eligible = sorted([r for r in results if r.liquidity_eligible],
                      key=lambda r: -r.score)
    weakening = [r for r in eligible
                 if r.classification in ("STRONG LEADER", "CONFIRMED LEADER")
                 and (r.rs_acceleration or 0) < 0][:10]
    # Also surface former leaders now fading: high 6m RS, negative accel.
    if not weakening:
        weakening = sorted(
            [r for r in eligible if (r.rs_pct_points.get("6m") or 0) > 10
             and (r.rs_acceleration or 0) < -2],
            key=lambda r: r.rs_acceleration)[:10]
    sector_leaders: dict[str, list] = {}
    for r in eligible:
        if r.sector:
            sector_leaders.setdefault(r.sector, [])
            if len(sector_leaders[r.sector]) < 3:
                sector_leaders[r.sector].append(
                    {"isin": r.isin, "symbol": r.symbol, "score": r.score,
                     "classification": r.classification})
    return {
        "status": "OK" if results else "UNAVAILABLE",
        "as_of": as_of.isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "benchmark_label": benchmark_label,
        "benchmark_returns_pct": {k: round(v, 2) if v is not None else None
                                  for k, v in bench_rets.items()},
        "universe_evaluated": len(results),
        "liquidity_eligible": len(eligible),
        "stocks": [r.to_dict() for r in eligible],
        "top30": [r.to_dict() for r in eligible[:cfg.top_n]],
        "emerging_leaders": [r.to_dict() for r in eligible
                             if r.classification == "EMERGING LEADER"][:10],
        "confirmed_leaders": [r.to_dict() for r in eligible
                              if r.classification == "CONFIRMED LEADER"][:10],
        "weakening_leaders": [r.to_dict() for r in weakening],
        "sector_leaders": sector_leaders,
        "warnings": warnings + [
            "RS uses unadjusted closes; splits/bonuses not yet adjusted",
            "relative strength alone never issues a BUY signal"],
        "shadow_only": True,
    }
