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

# ---------------------------------------------------------------------------
# Phase 3 proof: delivery charges + same-code swing backtest.
# Signal code is the live code (signals.swing_levels + make_signal,
# risk.position_size + apply_portfolio_limits, ranking component scores).
# Historical scanner consensus cannot be replayed (no scanner archive), so
# discovery = swing-setup scan over the eligible universe and score =
# renormalised trend/momentum/relvol components; that deviation is stated
# in every result. Levels, gates, caps and sizing are identical to live.
# ---------------------------------------------------------------------------
import math as _math
from . import indicators as _ind
from .ranking import trend_score as _trend_score, momentum_score as _mom_score, \
    relvol_score as _rv_score
from .risk import position_size as _position_size, \
    apply_portfolio_limits as _apply_caps
from .signals import swing_levels as _swing_levels, make_signal as _make_signal

_CHARGE_DEFAULTS = {
    "stt_pct_buy": 0.1, "stt_pct_sell": 0.1, "stamp_duty_pct_buy": 0.015,
    "exchange_txn_pct": 0.00375, "sebi_pct": 0.0001,
    "brokerage_pct": 0.03, "brokerage_cap_inr": 20.0, "gst_pct": 18.0,
    "dp_charge_inr": 15.34, "slippage_pct_per_side": 0.05,
}

def delivery_charges(buy_value: float, sell_value: float,
                     profile: dict | None = None,
                     sell_legs: int = 1) -> dict:
    """Itemised Indian delivery charges for one round trip.

    Defaults (config `charges:` overrides): STT 0.1% both sides, stamp
    duty 0.015% buy, exchange txn 0.00375%/side (BSE approx), SEBI
    0.0001%/side, brokerage 0.03% capped Rs20 per executed order
    (documented assumption — discount delivery brokerage is often Rs0;
    set brokerage_pct: 0 to model that), GST 18% on brokerage+exchange
    +SEBI, DP Rs15.34 per scrip per sell day (sell_legs = distinct
    sell days). Slippage is NOT here; it is applied to fill prices.
    """
    cfg = {**_CHARGE_DEFAULTS, **((profile or {}).get("charges") or {})}
    def _brok(v):
        return min(v * cfg["brokerage_pct"] / 100, cfg["brokerage_cap_inr"]) \
            if v > 0 else 0.0
    brokerage = _brok(buy_value) + sell_legs * _brok(sell_value / sell_legs) \
        if sell_value > 0 else _brok(buy_value)
    exchange = (buy_value + sell_value) * cfg["exchange_txn_pct"] / 100
    sebi = (buy_value + sell_value) * cfg["sebi_pct"] / 100
    out = {
        "brokerage": round(brokerage, 2),
        "stt": round(buy_value * cfg["stt_pct_buy"] / 100
                     + sell_value * cfg["stt_pct_sell"] / 100, 2),
        "stamp_duty": round(buy_value * cfg["stamp_duty_pct_buy"] / 100, 2),
        "exchange_txn": round(exchange, 2),
        "sebi": round(sebi, 2),
        "gst": round((brokerage + exchange + sebi) * cfg["gst_pct"] / 100, 2),
        "dp_charge": round(cfg["dp_charge_inr"] * sell_legs, 2)
        if sell_value > 0 else 0.0,
    }
    out["total"] = round(sum(out.values()), 2)
    return out

_CA_FACTORS = [0.1, 1/6, 0.2, 0.25, 1/3, 0.4, 3/7, 0.5, 5/9, 0.6, 2/3,
               0.75, 0.8, 1.25, 4/3, 1.5, 2.0, 3.0, 5.0, 10.0]

def _ca_suspect_dates(df: pd.DataFrame) -> set:
    """Strong split/bonus suspects (unadjusted bars, no CA file): ratio
    near a known factor, |return|>=15%, open already reflects factor."""
    out = set()
    close, open_ = df["close"], df["open"]
    ratio = close / close.shift(1)
    for i in range(1, len(df)):
        r = ratio.iloc[i]
        if pd.isna(r) or abs(r - 1) < 0.15:
            continue
        if min(abs(r / f - 1) for f in _CA_FACTORS) > 0.03:
            continue
        if abs(close.iloc[i] / open_.iloc[i] - 1) > 0.10:
            continue
        out.add(str(df["trading_date"].iloc[i])[:10])
    return out

def _swing_metrics(t: pd.DataFrame, capital: float) -> dict:
    if t is None or t.empty:
        return {"trades": 0}
    net, r = t["net_pnl"], t["net_r"]
    wins, losses = net[net > 0], net[net <= 0]
    eq = capital + net.cumsum()
    return {
        "trades": int(len(t)),
        "win_rate_pct": round(100 * float((net > 0).mean()), 1),
        "avg_net_r": round(float(r.mean()), 3),
        "expectancy_inr": round(float(net.mean()), 2),
        "total_net_pnl_inr": round(float(net.sum()), 2),
        "total_net_return_pct_on_capital": round(100 * float(net.sum()) / capital, 2),
        "profit_factor": round(float(wins.sum() / abs(losses.sum())), 2)
        if len(losses) and losses.sum() else None,
        "max_drawdown_pct_realised_equity": round(
            float((eq / eq.cummax() - 1).min()) * 100, 2),
        "avg_hold_sessions": round(float(t["hold_sessions"].mean()), 1),
    }

def run_swing_backtest(bars_by_symbol: dict, profile: dict,
                       capital: float = 200000.0,
                       test_start: str | None = None,
                       entry_window_sessions: int = 5) -> dict:
    """Same-code swing backtest. Signal at close t; entry trigger from
    t+1 within entry_window_sessions (fill max(open, trigger), cancel
    on gap above no-chase); partial 50% at T1, stop then to entry
    (breakeven trail), rest to T2 / trailed stop / close<EMA20 (exit
    next open) / 15-session time stop. Same-bar ambiguity: stop first.
    Charges per delivery_charges(); slippage adverse per side.
    CA-suspect trades excluded and counted, never adjusted silently.
    """
    cfg_ch = {**_CHARGE_DEFAULTS, **((profile or {}).get("charges") or {})}
    slip = cfg_ch["slippage_pct_per_side"] / 100
    filt = (profile or {}).get("filters", {})
    min_price = float(filt.get("min_price_inr", 50))
    min_avg_vol = float(filt.get("min_avg_daily_volume", 100000))
    risk_cfg = (profile or {}).get("risk", {})

    data = {}
    for sym, df in (bars_by_symbol or {}).items():
        d = df.copy()
        if "trading_date" not in d.columns:
            d["trading_date"] = pd.DatetimeIndex(d.index).strftime("%Y-%m-%d")
        d["trading_date"] = d["trading_date"].astype(str).str[:10]
        d = d.sort_values("trading_date").reset_index(drop=True)
        d["_ema20"] = _ind.ema(d["close"], 20)
        d["_ema50"] = _ind.ema(d["close"], 50)
        d["_ema200"] = _ind.ema(d["close"], 200)
        d["_rsi"] = _ind.rsi(d["close"])
        d["_avgvol20"] = d["volume"].rolling(20).mean()
        d["_relvol"] = d["volume"] / d["volume"].shift(1).rolling(20).mean()
        data[sym] = {"df": d, "idx": {dt: i for i, dt in
                                      enumerate(d["trading_date"])},
                     "ca": _ca_suspect_dates(d)}
    calendar = sorted({dt for v in data.values()
                       for dt in v["df"]["trading_date"]})
    if not calendar:
        return {"trades": pd.DataFrame(), "overall": {"trades": 0},
                "train": {"trades": 0}, "test": {"trades": 0},
                "benchmark": {}, "excluded_ca_suspect_trades": 0,
                "notes": ["no bars supplied"]}
    if test_start is None:
        test_start = calendar[int(len(calendar) * 0.6)]

    positions, pending, trades = {}, [], []
    excluded_ca = 0

    def _close_trade(pos, exit_date, reason):
        nonlocal excluded_ca
        sell_value = sum(q * p for _, q, p in pos["exits"])
        sell_days = len({d for d, _, _ in pos["exits"]})
        ch = delivery_charges(pos["qty"] * pos["fill"], sell_value,
                              profile, sell_legs=max(1, sell_days))
        gross = sell_value - pos["qty"] * pos["fill"]
        net = gross - ch["total"]
        risk_inr = pos["qty"] * (pos["fill"] - pos["stop0"])
        window_ca = [d for d in data[pos["symbol"]]["ca"]
                     if pos["signal_date"] < d <= exit_date]
        if window_ca:
            excluded_ca += 1
            return
        trades.append({
            "symbol": pos["symbol"], "signal_date": pos["signal_date"],
            "entry_date": pos["entry_date"], "exit_date": exit_date,
            "entry": round(pos["fill"], 2), "stop": pos["stop0"],
            "target1": pos["t1"], "target2": pos["t2"],
            "quantity": pos["qty"], "partial_qty": pos["partial_qty"],
            "exit_reason": reason, "hold_sessions": pos["age"],
            "gross_pnl": round(gross, 2), "charges": ch["total"],
            "net_pnl": round(net, 2),
            "net_r": round(net / risk_inr, 3) if risk_inr else 0.0,
            "score": pos["score"],
            "sample": "test" if pos["signal_date"] >= test_start else "train",
        })

    for day in calendar:
        # --- manage open positions (incl. fills today handled below) ---
        for sym in list(positions):
            pos = positions[sym]
            i = data[sym]["idx"].get(day)
            if i is None or day <= pos["entry_date"]:
                continue
            bar = data[sym]["df"].iloc[i]
            pos["age"] += 1
            stop = pos["stop"]
            if pos.get("exit_next_open"):
                px = float(bar["open"]) * (1 - slip)
                pos["exits"].append((day, pos["qty_open"], px))
                _close_trade(pos, day, pos["exit_next_open"])
                del positions[sym]; continue
            if float(bar["low"]) <= stop:  # stop first, gap-aware
                px = min(stop, float(bar["open"])) * (1 - slip)
                pos["exits"].append((day, pos["qty_open"], px))
                _close_trade(pos, day, "stop" if not pos["partial_done"]
                             else "trailed_stop")
                del positions[sym]; continue
            if not pos["partial_done"] and float(bar["high"]) >= pos["t1"]:
                pq = pos["qty"] // 2
                if pq > 0:
                    pos["exits"].append((day, pq, pos["t1"] * (1 - slip)))
                    pos["partial_qty"] = pq
                    pos["qty_open"] -= pq
                pos["partial_done"] = True
                pos["stop"] = pos["fill"]  # breakeven trail after T1
            if pos["qty_open"] > 0 and float(bar["high"]) >= pos["t2"]:
                pos["exits"].append((day, pos["qty_open"],
                                     pos["t2"] * (1 - slip)))
                _close_trade(pos, day, "target2")
                del positions[sym]; continue
            if pos["age"] >= int((profile.get("swing") or {})
                                 .get("time_stop_sessions", 15)):
                pos["exits"].append((day, pos["qty_open"],
                                     float(bar["close"]) * (1 - slip)))
                _close_trade(pos, day, "time_stop")
                del positions[sym]; continue
            ema20 = data[sym]["df"]["_ema20"].iloc[i]
            if pd.notna(ema20) and float(bar["close"]) < float(ema20):
                pos["exit_next_open"] = "ema20_invalidation"
        # --- pending entries: trigger from t+1, no look-ahead ---
        still = []
        for p in pending:
            if day <= p["signal_date"]:
                still.append(p); continue
            p["waited"] += 1
            i = data[p["symbol"]]["idx"].get(day)
            if i is None:
                if p["waited"] <= entry_window_sessions:
                    still.append(p)
                continue
            bar = data[p["symbol"]]["df"].iloc[i]
            if float(bar["open"]) > p["no_chase"]:
                continue  # gap beyond no-chase: cancelled, never chased
            if float(bar["high"]) >= p["entry"]:
                fill = max(float(bar["open"]), p["entry"]) * (1 + slip)
                positions[p["symbol"]] = {
                    **p, "fill": fill, "entry_date": day, "age": 0,
                    "qty_open": p["qty"], "partial_qty": 0,
                    "partial_done": False, "exits": [],
                    "stop": p["stop"], "stop0": p["stop"]}
                # same-bar stop check after fill (conservative)
                if float(bar["low"]) <= p["stop"]:
                    pos = positions.pop(p["symbol"])
                    pos["exits"].append((day, pos["qty_open"],
                                         p["stop"] * (1 - slip)))
                    _close_trade(pos, day, "stop")
            elif p["waited"] <= entry_window_sessions:
                still.append(p)
        pending = still
        # --- new signals at close t ---
        cands = []
        for sym, v in data.items():
            if sym in positions or any(p["symbol"] == sym for p in pending):
                continue
            i = v["idx"].get(day)
            if i is None or i < 59:
                continue
            d = v["df"]
            row = d.iloc[i]
            if not (row["close"] >= min_price
                    and pd.notna(row["_avgvol20"])
                    and row["_avgvol20"] >= min_avg_vol
                    and pd.notna(row["_ema50"])
                    and row["close"] > row["_ema20"]
                    and row["close"] > row["_ema50"]
                    and 50 <= row["_rsi"] <= 70
                    and pd.notna(row["_relvol"]) and row["_relvol"] >= 1.2):
                continue
            lv = _swing_levels(d.iloc[:i + 1][["open", "high", "low",
                                               "close", "volume"]], profile)
            if not lv["ok"]:
                continue
            # score components from precomputed causal series (identical
            # formulas to indicators.snapshot; avoids recomputing EMAs)
            snap = {"trend": "uptrend" if row["_ema20"] > row["_ema50"]
                    and (pd.isna(row["_ema200"])
                         or row["_ema50"] > row["_ema200"])
                    else "sideways/mixed",
                    "rsi14": float(row["_rsi"]),
                    "rel_volume": float(row["_relvol"]),
                    "macd_hist": float("nan")}
            comps = [(_trend_score(snap), 20), (_mom_score(snap), 15),
                     (_rv_score(snap), 15)]
            covered = sum(w for s, w in comps if s is not None)
            score = (sum(s * w for s, w in comps if s is not None) / covered
                     if covered else 0.0)
            sig = _make_signal(sym, round(score, 1), lv["entry"], lv["stop"],
                               lv["target1"], lv["target2"], profile,
                               setup="Swing")
            if "BUY SETUP" not in sig.classification:
                continue
            qty = _position_size(
                capital, lv["entry"], lv["stop"],
                float(risk_cfg.get("risk_per_trade_pct", 0.75)),
                float(risk_cfg.get("max_single_position_pct", 25)),
                float(risk_cfg.get("round_trip_cost_pct", 0.12)),
                float(risk_cfg.get("slippage_pct_per_side", 0.03)))["quantity"]
            cands.append({"symbol": sym, "entry": lv["entry"],
                          "stop_loss": lv["stop"], "quantity": qty,
                          "score": round(score, 1), "lv": lv})
        cands.sort(key=lambda c: -c["score"])
        existing = [{"symbol": s, "quantity": p["qty_open"],
                     "entry": p["fill"], "stop_loss": p["stop"]}
                    for s, p in positions.items()] + \
                   [{"symbol": p["symbol"], "quantity": p["qty"],
                     "entry": p["entry"], "stop_loss": p["stop"]}
                    for p in pending]
        capped = _apply_caps(cands, existing, capital, profile)
        for c in capped:
            if c["quantity"] <= 0:
                continue
            lv = c["lv"]
            pending.append({
                "symbol": c["symbol"], "signal_date": day,
                "entry": lv["entry"], "no_chase": lv["no_chase_above"],
                "stop": lv["stop"], "t1": lv["target1"], "t2": lv["target2"],
                "qty": c["quantity"], "score": c["score"], "waited": 0})
    # close anything still open at last close (labelled, charges applied)
    for sym, pos in list(positions.items()):
        d = data[sym]["df"]
        last = d.iloc[-1]
        pos["exits"].append((str(last["trading_date"]), pos["qty_open"],
                             float(last["close"]) * (1 - slip)))
        _close_trade(pos, str(last["trading_date"]), "end_of_data")

    t = pd.DataFrame(trades)
    # equal-weight universe buy-and-hold proxy (daily rebalanced, gross)
    bench = {}
    # daily equal-weight return, vectorised per symbol then averaged
    daily = {}
    for v in data.values():
        d = v["df"]
        elig = (d["close"].shift(1) >= min_price) & \
            (d["_avgvol20"].shift(1) >= min_avg_vol)
        ret = (d["close"] / d["close"].shift(1) - 1).where(elig)
        for dt_, r in zip(d["trading_date"], ret):
            if pd.notna(r) and dt_ not in v["ca"]:
                daily.setdefault(dt_, []).append(float(r))
    ew = {dt_: sum(rs) / len(rs) for dt_, rs in daily.items() if rs}
    for label, lo, hi in (("train", calendar[0], test_start),
                          ("test", test_start, calendar[-1]),
                          ("overall", calendar[0], calendar[-1])):
        rets = [ew[dt_] for dt_ in calendar if lo < dt_ <= hi and dt_ in ew]
        bench[label] = {
            "equal_weight_universe_return_pct": round(
                (_math.prod(1 + r for r in rets) - 1) * 100, 2) if rets else None,
            "sessions": len(rets),
            "note": "daily-rebalanced equal-weight eligible-universe proxy, "
                    "gross of costs; NOT an index (official index history "
                    "UNAVAILABLE)"}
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

# ---------------------------------------------------------------------------
# Phase 3 proof: delivery charges + same-code swing backtest.
# Signal code is the live code (signals.swing_levels + make_signal,
# risk.position_size + apply_portfolio_limits, ranking component scores).
# Historical scanner consensus cannot be replayed (no scanner archive), so
# discovery = swing-setup scan over the eligible universe and score =
# renormalised trend/momentum/relvol components; that deviation is stated
# in every result. Levels, gates, caps and sizing are identical to live.
# ---------------------------------------------------------------------------
import math as _math
from . import indicators as _ind
from .ranking import trend_score as _trend_score, momentum_score as _mom_score, \
    relvol_score as _rv_score
from .risk import position_size as _position_size, \
    apply_portfolio_limits as _apply_caps
from .signals import swing_levels as _swing_levels, make_signal as _make_signal

_CHARGE_DEFAULTS = {
    "stt_pct_buy": 0.1, "stt_pct_sell": 0.1, "stamp_duty_pct_buy": 0.015,
    "exchange_txn_pct": 0.00375, "sebi_pct": 0.0001,
    "brokerage_pct": 0.03, "brokerage_cap_inr": 20.0, "gst_pct": 18.0,
    "dp_charge_inr": 15.34, "slippage_pct_per_side": 0.05,
}

def delivery_charges(buy_value: float, sell_value: float,
                     profile: dict | None = None,
                     sell_legs: int = 1) -> dict:
    """Itemised Indian delivery charges for one round trip.

    Defaults (config `charges:` overrides): STT 0.1% both sides, stamp
    duty 0.015% buy, exchange txn 0.00375%/side (BSE approx), SEBI
    0.0001%/side, brokerage 0.03% capped Rs20 per executed order
    (documented assumption — discount delivery brokerage is often Rs0;
    set brokerage_pct: 0 to model that), GST 18% on brokerage+exchange
    +SEBI, DP Rs15.34 per scrip per sell day (sell_legs = distinct
    sell days). Slippage is NOT here; it is applied to fill prices.
    """
    cfg = {**_CHARGE_DEFAULTS, **((profile or {}).get("charges") or {})}
    def _brok(v):
        return min(v * cfg["brokerage_pct"] / 100, cfg["brokerage_cap_inr"]) \
            if v > 0 else 0.0
    brokerage = _brok(buy_value) + sell_legs * _brok(sell_value / sell_legs) \
        if sell_value > 0 else _brok(buy_value)
    exchange = (buy_value + sell_value) * cfg["exchange_txn_pct"] / 100
    sebi = (buy_value + sell_value) * cfg["sebi_pct"] / 100
    out = {
        "brokerage": round(brokerage, 2),
        "stt": round(buy_value * cfg["stt_pct_buy"] / 100
                     + sell_value * cfg["stt_pct_sell"] / 100, 2),
        "stamp_duty": round(buy_value * cfg["stamp_duty_pct_buy"] / 100, 2),
        "exchange_txn": round(exchange, 2),
        "sebi": round(sebi, 2),
        "gst": round((brokerage + exchange + sebi) * cfg["gst_pct"] / 100, 2),
        "dp_charge": round(cfg["dp_charge_inr"] * sell_legs, 2)
        if sell_value > 0 else 0.0,
    }
    out["total"] = round(sum(out.values()), 2)
    return out

_CA_FACTORS = [0.1, 1/6, 0.2, 0.25, 1/3, 0.4, 3/7, 0.5, 5/9, 0.6, 2/3,
               0.75, 0.8, 1.25, 4/3, 1.5, 2.0, 3.0, 5.0, 10.0]

def _ca_suspect_dates(df: pd.DataFrame) -> set:
    """Strong split/bonus suspects (unadjusted bars, no CA file): ratio
    near a known factor, |return|>=15%, open already reflects factor."""
    out = set()
    close, open_ = df["close"], df["open"]
    ratio = close / close.shift(1)
    for i in range(1, len(df)):
        r = ratio.iloc[i]
        if pd.isna(r) or abs(r - 1) < 0.15:
            continue
        if min(abs(r / f - 1) for f in _CA_FACTORS) > 0.03:
            continue
        if abs(close.iloc[i] / open_.iloc[i] - 1) > 0.10:
            continue
        out.add(str(df["trading_date"].iloc[i])[:10])
    return out

def _swing_metrics(t: pd.DataFrame, capital: float) -> dict:
    if t is None or t.empty:
        return {"trades": 0}
    net, r = t["net_pnl"], t["net_r"]
    wins, losses = net[net > 0], net[net <= 0]
    eq = capital + net.cumsum()
    return {
        "trades": int(len(t)),
        "win_rate_pct": round(100 * float((net > 0).mean()), 1),
        "avg_net_r": round(float(r.mean()), 3),
        "expectancy_inr": round(float(net.mean()), 2),
        "total_net_pnl_inr": round(float(net.sum()), 2),
        "total_net_return_pct_on_capital": round(100 * float(net.sum()) / capital, 2),
        "profit_factor": round(float(wins.sum() / abs(losses.sum())), 2)
        if len(losses) and losses.sum() else None,
        "max_drawdown_pct_realised_equity": round(
            float((eq / eq.cummax() - 1).min()) * 100, 2),
        "avg_hold_sessions": round(float(t["hold_sessions"].mean()), 1),
    }

def run_swing_backtest(bars_by_symbol: dict, profile: dict,
                       capital: float = 200000.0,
                       test_start: str | None = None,
                       entry_window_sessions: int = 5) -> dict:
    """Same-code swing backtest. Signal at close t; entry trigger from
    t+1 within entry_window_sessions (fill max(open, trigger), cancel
    on gap above no-chase); partial 50% at T1, stop then to entry
    (breakeven trail), rest to T2 / trailed stop / close<EMA20 (exit
    next open) / 15-session time stop. Same-bar ambiguity: stop first.
    Charges per delivery_charges(); slippage adverse per side.
    CA-suspect trades excluded and counted, never adjusted silently.
    """
    cfg_ch = {**_CHARGE_DEFAULTS, **((profile or {}).get("charges") or {})}
    slip = cfg_ch["slippage_pct_per_side"] / 100
    filt = (profile or {}).get("filters", {})
    min_price = float(filt.get("min_price_inr", 50))
    min_avg_vol = float(filt.get("min_avg_daily_volume", 100000))
    risk_cfg = (profile or {}).get("risk", {})

    data = {}
    for sym, df in (bars_by_symbol or {}).items():
        d = df.copy()
        if "trading_date" not in d.columns:
            d["trading_date"] = pd.DatetimeIndex(d.index).strftime("%Y-%m-%d")
        d["trading_date"] = d["trading_date"].astype(str).str[:10]
        d = d.sort_values("trading_date").reset_index(drop=True)
        d["_ema20"] = _ind.ema(d["close"], 20)
        d["_ema50"] = _ind.ema(d["close"], 50)
        d["_ema200"] = _ind.ema(d["close"], 200)
        d["_rsi"] = _ind.rsi(d["close"])
        d["_avgvol20"] = d["volume"].rolling(20).mean()
        d["_relvol"] = d["volume"] / d["volume"].shift(1).rolling(20).mean()
        data[sym] = {"df": d, "idx": {dt: i for i, dt in
                                      enumerate(d["trading_date"])},
                     "ca": _ca_suspect_dates(d)}
    calendar = sorted({dt for v in data.values()
                       for dt in v["df"]["trading_date"]})
    if not calendar:
        return {"trades": pd.DataFrame(), "overall": {"trades": 0},
                "train": {"trades": 0}, "test": {"trades": 0},
                "benchmark": {}, "excluded_ca_suspect_trades": 0,
                "notes": ["no bars supplied"]}
    if test_start is None:
        test_start = calendar[int(len(calendar) * 0.6)]

    positions, pending, trades = {}, [], []
    excluded_ca = 0

    def _close_trade(pos, exit_date, reason):
        nonlocal excluded_ca
        sell_value = sum(q * p for _, q, p in pos["exits"])
        sell_days = len({d for d, _, _ in pos["exits"]})
        ch = delivery_charges(pos["qty"] * pos["fill"], sell_value,
                              profile, sell_legs=max(1, sell_days))
        gross = sell_value - pos["qty"] * pos["fill"]
        net = gross - ch["total"]
        risk_inr = pos["qty"] * (pos["fill"] - pos["stop0"])
        window_ca = [d for d in data[pos["symbol"]]["ca"]
                     if pos["signal_date"] < d <= exit_date]
        if window_ca:
            excluded_ca += 1
            return
        trades.append({
            "symbol": pos["symbol"], "signal_date": pos["signal_date"],
            "entry_date": pos["entry_date"], "exit_date": exit_date,
            "entry": round(pos["fill"], 2), "stop": pos["stop0"],
            "target1": pos["t1"], "target2": pos["t2"],
            "quantity": pos["qty"], "partial_qty": pos["partial_qty"],
            "exit_reason": reason, "hold_sessions": pos["age"],
            "gross_pnl": round(gross, 2), "charges": ch["total"],
            "net_pnl": round(net, 2),
            "net_r": round(net / risk_inr, 3) if risk_inr else 0.0,
            "score": pos["score"],
            "sample": "test" if pos["signal_date"] >= test_start else "train",
        })

    for day in calendar:
        # --- manage open positions (incl. fills today handled below) ---
        for sym in list(positions):
            pos = positions[sym]
            i = data[sym]["idx"].get(day)
            if i is None or day <= pos["entry_date"]:
                continue
            bar = data[sym]["df"].iloc[i]
            pos["age"] += 1
            stop = pos["stop"]
            if pos.get("exit_next_open"):
                px = float(bar["open"]) * (1 - slip)
                pos["exits"].append((day, pos["qty_open"], px))
                _close_trade(pos, day, pos["exit_next_open"])
                del positions[sym]; continue
            if float(bar["low"]) <= stop:  # stop first, gap-aware
                px = min(stop, float(bar["open"])) * (1 - slip)
                pos["exits"].append((day, pos["qty_open"], px))
                _close_trade(pos, day, "stop" if not pos["partial_done"]
                             else "trailed_stop")
                del positions[sym]; continue
            if not pos["partial_done"] and float(bar["high"]) >= pos["t1"]:
                pq = pos["qty"] // 2
                if pq > 0:
                    pos["exits"].append((day, pq, pos["t1"] * (1 - slip)))
                    pos["partial_qty"] = pq
                    pos["qty_open"] -= pq
                pos["partial_done"] = True
                pos["stop"] = pos["fill"]  # breakeven trail after T1
            if pos["qty_open"] > 0 and float(bar["high"]) >= pos["t2"]:
                pos["exits"].append((day, pos["qty_open"],
                                     pos["t2"] * (1 - slip)))
                _close_trade(pos, day, "target2")
                del positions[sym]; continue
            if pos["age"] >= int((profile.get("swing") or {})
                                 .get("time_stop_sessions", 15)):
                pos["exits"].append((day, pos["qty_open"],
                                     float(bar["close"]) * (1 - slip)))
                _close_trade(pos, day, "time_stop")
                del positions[sym]; continue
            ema20 = data[sym]["df"]["_ema20"].iloc[i]
            if pd.notna(ema20) and float(bar["close"]) < float(ema20):
                pos["exit_next_open"] = "ema20_invalidation"
        # --- pending entries: trigger from t+1, no look-ahead ---
        still = []
        for p in pending:
            if day <= p["signal_date"]:
                still.append(p); continue
            p["waited"] += 1
            i = data[p["symbol"]]["idx"].get(day)
            if i is None:
                if p["waited"] <= entry_window_sessions:
                    still.append(p)
                continue
            bar = data[p["symbol"]]["df"].iloc[i]
            if float(bar["open"]) > p["no_chase"]:
                continue  # gap beyond no-chase: cancelled, never chased
            if float(bar["high"]) >= p["entry"]:
                fill = max(float(bar["open"]), p["entry"]) * (1 + slip)
                positions[p["symbol"]] = {
                    **p, "fill": fill, "entry_date": day, "age": 0,
                    "qty_open": p["qty"], "partial_qty": 0,
                    "partial_done": False, "exits": [],
                    "stop": p["stop"], "stop0": p["stop"]}
                # same-bar stop check after fill (conservative)
                if float(bar["low"]) <= p["stop"]:
                    pos = positions.pop(p["symbol"])
                    pos["exits"].append((day, pos["qty_open"],
                                         p["stop"] * (1 - slip)))
                    _close_trade(pos, day, "stop")
            elif p["waited"] <= entry_window_sessions:
                still.append(p)
        pending = still
        # --- new signals at close t ---
        cands = []
        for sym, v in data.items():
            if sym in positions or any(p["symbol"] == sym for p in pending):
                continue
            i = v["idx"].get(day)
            if i is None or i < 59:
                continue
            d = v["df"]
            row = d.iloc[i]
            if not (row["close"] >= min_price
                    and pd.notna(row["_avgvol20"])
                    and row["_avgvol20"] >= min_avg_vol
                    and pd.notna(row["_ema50"])
                    and row["close"] > row["_ema20"]
                    and row["close"] > row["_ema50"]
                    and 50 <= row["_rsi"] <= 70
                    and pd.notna(row["_relvol"]) and row["_relvol"] >= 1.2):
                continue
            lv = _swing_levels(d.iloc[:i + 1][["open", "high", "low",
                                               "close", "volume"]], profile)
            if not lv["ok"]:
                continue
            # score components from precomputed causal series (identical
            # formulas to indicators.snapshot; avoids recomputing EMAs)
            snap = {"trend": "uptrend" if row["_ema20"] > row["_ema50"]
                    and (pd.isna(row["_ema200"])
                         or row["_ema50"] > row["_ema200"])
                    else "sideways/mixed",
                    "rsi14": float(row["_rsi"]),
                    "rel_volume": float(row["_relvol"]),
                    "macd_hist": float("nan")}
            comps = [(_trend_score(snap), 20), (_mom_score(snap), 15),
                     (_rv_score(snap), 15)]
            covered = sum(w for s, w in comps if s is not None)
            score = (sum(s * w for s, w in comps if s is not None) / covered
                     if covered else 0.0)
            sig = _make_signal(sym, round(score, 1), lv["entry"], lv["stop"],
                               lv["target1"], lv["target2"], profile,
                               setup="Swing")
            if "BUY SETUP" not in sig.classification:
                continue
            qty = _position_size(
                capital, lv["entry"], lv["stop"],
                float(risk_cfg.get("risk_per_trade_pct", 0.75)),
                float(risk_cfg.get("max_single_position_pct", 25)),
                float(risk_cfg.get("round_trip_cost_pct", 0.12)),
                float(risk_cfg.get("slippage_pct_per_side", 0.03)))["quantity"]
            cands.append({"symbol": sym, "entry": lv["entry"],
                          "stop_loss": lv["stop"], "quantity": qty,
                          "score": round(score, 1), "lv": lv})
        cands.sort(key=lambda c: -c["score"])
        existing = [{"symbol": s, "quantity": p["qty_open"],
                     "entry": p["fill"], "stop_loss": p["stop"]}
                    for s, p in positions.items()] + \
                   [{"symbol": p["symbol"], "quantity": p["qty"],
                     "entry": p["entry"], "stop_loss": p["stop"]}
                    for p in pending]
        capped = _apply_caps(cands, existing, capital, profile)
        for c in capped:
            if c["quantity"] <= 0:
                continue
            lv = c["lv"]
            pending.append({
                "symbol": c["symbol"], "signal_date": day,
                "entry": lv["entry"], "no_chase": lv["no_chase_above"],
                "stop": lv["stop"], "t1": lv["target1"], "t2": lv["target2"],
                "qty": c["quantity"], "score": c["score"], "waited": 0})
    # close anything still open at last close (labelled, charges applied)
    for sym, pos in list(positions.items()):
        d = data[sym]["df"]
        last = d.iloc[-1]
        pos["exits"].append((str(last["trading_date"]), pos["qty_open"],
                             float(last["close"]) * (1 - slip)))
        _close_trade(pos, str(last["trading_date"]), "end_of_data")

    t = pd.DataFrame(trades)
    # equal-weight universe buy-and-hold proxy (daily rebalanced, gross)
    bench = {}
    for label, lo, hi in (("train", calendar[0], test_start),
                          ("test", test_start, calendar[-1]),
                          ("overall", calendar[0], calendar[-1])):
        rets = []
        for day in calendar:
            if not (lo < day <= hi):
                continue
            day_rets = []
            for v in data.values():
                i = v["idx"].get(day)
                if i is None or i == 0:
                    continue
                d = v["df"]
                if d["close"].iloc[i - 1] >= min_price and \
                        pd.notna(d["_avgvol20"].iloc[i - 1]) and \
                        d["_avgvol20"].iloc[i - 1] >= min_avg_vol and \
                        day not in v["ca"]:
                    day_rets.append(d["close"].iloc[i]
                                    / d["close"].iloc[i - 1] - 1)
            if day_rets:
                rets.append(sum(day_rets) / len(day_rets))
        bench[label] = {
            "equal_weight_universe_return_pct": round(
                (_math.prod(1 + r for r in rets) - 1) * 100, 2) if rets else None,
            "sessions": len(rets),
            "note": "daily-rebalanced equal-weight eligible-universe proxy, "
                    "gross of costs; NOT an index (official index history "
                    "UNAVAILABLE)"}
    return {
        "trades": t,
        "overall": _swing_metrics(t, capital),
        "train": _swing_metrics(t[t["sample"] == "train"], capital)
        if len(t) else {"trades": 0},
        "test": _swing_metrics(t[t["sample"] == "test"], capital)
        if len(t) else {"trades": 0},
        "test_start": test_start,
        "benchmark": bench,
        "excluded_ca_suspect_trades": excluded_ca,
        "pending_unfilled_at_end": len(pending),
        "notes": [
            "same live code: swing_levels + make_signal + position_size + "
            "apply_portfolio_limits; ranking components trend/momentum/relvol",
            "discovery deviation: historical scanner consensus cannot be "
            "replayed (no archive); setup scan over eligible universe, "
            "score renormalised over trend/momentum/relvol only",
            "bars UNADJUSTED; no corporate-action file ingested; strong "
            "split/bonus suspect trades excluded and counted, never adjusted",
            "signal close t, trigger entry t+1..t+5, stop-first same bar, "
            "partial 50% T1 then stop to entry, EMA20 exit next open",
        ],
    }
