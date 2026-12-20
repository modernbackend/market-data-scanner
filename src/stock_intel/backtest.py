"""Backtesting framework — deliberately conservative.

Rules enforced by construction:
- Signal known at close of day t -> entry at OPEN of day t+1 (no lookahead).
- Same-bar ambiguity: stop-loss is assumed hit before target.
- Costs + slippage charged on every trade.
- Point-in-time universe: pass `universe_on(date) -> set[str]`; symbols not
  in the universe ON THE SIGNAL DATE are skipped. Default (current
  membership) is survivorship-biased and the result says so.
- In-sample / out-of-sample split by date; regime split by benchmark trend.
A strategy is not "profitable" until it survives out-of-sample after costs.
"""
from __future__ import annotations
import pandas as pd
from .indicators import ema

def run_event_backtest(prices: dict[str, pd.DataFrame],
                       signals: pd.DataFrame,
                       stop_pct: float = 7.0, target_pct: float = 14.0,
                       max_hold_days: int = 20,
                       cost_pct_round_trip: float = 0.12,
                       slippage_pct_per_side: float = 0.03,
                       universe_on=None,
                       benchmark: pd.Series | None = None,
                       oos_start: str | None = None) -> dict:
    """signals: columns symbol, signal_date (YYYY-MM-DD), direction (long/short).
    prices: {symbol: daily OHLCV with DatetimeIndex}."""
    friction = (cost_pct_round_trip + 2 * slippage_pct_per_side) / 100
    bench_trend = {}
    if benchmark is not None:
        e50 = ema(benchmark, 50)
        bench_trend = {d.strftime("%Y-%m-%d"): ("bull" if benchmark.loc[d] > e50.loc[d] else "bear")
                       for d in benchmark.index if pd.notna(e50.loc[d])}
    trades, skipped_universe, skipped_data = [], 0, 0
    for _, s in signals.iterrows():
        sym, sdate = s["symbol"], str(s["signal_date"])[:10]
        if universe_on is not None and sym not in universe_on(sdate):
            skipped_universe += 1
            continue
        df = prices.get(sym)
        if df is None:
            skipped_data += 1
            continue
        future = df[df.index.strftime("%Y-%m-%d") > sdate].head(max_hold_days)
        if future.empty:
            skipped_data += 1
            continue
        long = str(s.get("direction", "long")).lower() != "short"
        entry = float(future["open"].iloc[0])
        stop = entry * (1 - stop_pct / 100) if long else entry * (1 + stop_pct / 100)
        target = entry * (1 + target_pct / 100) if long else entry * (1 - target_pct / 100)
        exit_price, exit_reason, exit_date = float(future["close"].iloc[-1]), "time", future.index[-1]
        for dt, bar in future.iterrows():
            hit_stop = bar["low"] <= stop if long else bar["high"] >= stop
            hit_target = bar["high"] >= target if long else bar["low"] <= target
            if hit_stop:      # conservative: stop before target on same bar
                exit_price, exit_reason, exit_date = stop, "stop", dt
                break
            if hit_target:
                exit_price, exit_reason, exit_date = target, "target", dt
                break
        gross = (exit_price / entry - 1) if long else (1 - exit_price / entry)
        trades.append({
            "symbol": sym, "signal_date": sdate, "entry": round(entry, 2),
            "exit": round(exit_price, 2), "exit_reason": exit_reason,
            "exit_date": exit_date.strftime("%Y-%m-%d"),
            "net_return_pct": round((gross - friction) * 100, 3),
            "regime": bench_trend.get(sdate, "unknown"),
            "sample": "oos" if oos_start and sdate >= oos_start else "in_sample",
        })
    t = pd.DataFrame(trades)
    def summ(d: pd.DataFrame) -> dict:
        if d.empty:
            return {"trades": 0}
        r = d["net_return_pct"]
        eq = (1 + r / 100).cumprod()
        return {"trades": len(d), "win_rate_pct": round(100 * (r > 0).mean(), 1),
                "avg_net_return_pct": round(float(r.mean()), 3),
                "total_net_return_pct_compounded": round(float(eq.iloc[-1] - 1) * 100, 2),
                "max_drawdown_pct": round(float((eq / eq.cummax() - 1).min()) * 100, 2)}
    return {
        "trades": t,
        "overall": summ(t),
        "in_sample": summ(t[t["sample"] == "in_sample"]) if len(t) else {"trades": 0},
        "out_of_sample": summ(t[t["sample"] == "oos"]) if len(t) else {"trades": 0},
        "by_regime": {k: summ(g) for k, g in t.groupby("regime")} if len(t) else {},
        "skipped_outside_universe": skipped_universe,
        "skipped_no_data": skipped_data,
        "universe_note": ("point-in-time universe supplied" if universe_on
                          else "WARNING: current-membership universe — survivorship bias flatters results"),
    }
