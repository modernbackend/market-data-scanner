"""Scenario simulator (Phase 3.1): Monte Carlo + historical replay.

Every output carries label SIMULATION_NOT_PREDICTION and a `kind` that
distinguishes SYNTHETIC_MONTE_CARLO / HISTORICAL_REPLAY / WALK_FORWARD /
PAPER. A simulation describes what *would have* happened under stated
assumptions; it predicts nothing. Sample size is always disclosed and
small samples are flagged. Indian costs (india.IndianCostModel) and
slippage/gap scenarios are charged in R terms. Monte Carlo is seeded and
reproducible: same seed + same inputs = identical output.
"""
from __future__ import annotations

import dataclasses
import enum
import math
import random
import statistics

from ..india import IndianCostModel, completed_bars

SIMULATION_LABEL = "SIMULATION_NOT_PREDICTION"
SMALL_SAMPLE_N = 30


class SimulationKind(str, enum.Enum):
    SYNTHETIC_MONTE_CARLO = "SYNTHETIC_MONTE_CARLO"
    HISTORICAL_REPLAY = "HISTORICAL_REPLAY"
    WALK_FORWARD = "WALK_FORWARD"
    PAPER = "PAPER"


def _percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return float("nan")
    i = min(len(sorted_vals) - 1, max(0, int(q * len(sorted_vals))))
    return sorted_vals[i]


def _r_stats(rs: list[float], seed: int = 0) -> dict:
    """EV, distribution, bootstrap CI for mean R, sample disclosure."""
    n = len(rs)
    if n == 0:
        return {"n": 0, "ev_r": None, "ci95_ev_r": None,
                "sample_disclosure": "n=0: no outcomes; nothing concluded"}
    ev = statistics.fmean(rs)
    if n >= 2:
        rng = random.Random(seed)
        means = sorted(statistics.fmean(rng.choices(rs, k=n))
                       for _ in range(1000))
        ci = [round(_percentile(means, 0.025), 3),
              round(_percentile(means, 0.975), 3)]
    else:
        ci = None
    srt = sorted(rs)
    return {
        "n": n, "ev_r": round(ev, 4), "ci95_ev_r": ci,
        "win_rate_pct": round(100 * sum(1 for r in rs if r > 0) / n, 1),
        "median_r": round(statistics.median(rs), 3),
        "p10_r": round(_percentile(srt, 0.10), 3),
        "p90_r": round(_percentile(srt, 0.90), 3),
        "total_r": round(sum(rs), 2),
        "sample_disclosure": (
            f"n={n}" + (f" (< {SMALL_SAMPLE_N}: SMALL SAMPLE, EV estimate "
                        "is unreliable)" if n < SMALL_SAMPLE_N else "")),
    }


def monte_carlo(*, win_rate: float, avg_win_r: float, avg_loss_r: float,
                n_trades_per_run: int = 100, n_runs: int = 1000,
                seed: int = 42, cost_r_per_trade: float = 0.0,
                gap_prob: float = 0.0, gap_extra_loss_r: float = 0.0,
                win_r_sd: float = 0.0, loss_r_sd: float = 0.0) -> dict:
    """Seeded synthetic Monte Carlo over R-multiples.

    win_rate in [0,1]; avg_loss_r is a positive magnitude. gap_prob is the
    per-trade chance a loss gaps through the stop by gap_extra_loss_r.
    Analytic EV is reported beside the simulated distribution."""
    if not 0 <= win_rate <= 1 or avg_win_r < 0 or avg_loss_r < 0:
        raise ValueError("win_rate in [0,1], R magnitudes >= 0")
    if n_trades_per_run < 1 or n_runs < 1:
        raise ValueError("n_trades_per_run and n_runs must be >= 1")
    rng = random.Random(seed)
    analytic_ev = (win_rate * avg_win_r - (1 - win_rate) * avg_loss_r
                   - cost_r_per_trade
                   - (1 - win_rate) * gap_prob * gap_extra_loss_r)
    run_totals, run_max_dd = [], []
    for _ in range(n_runs):
        total = peak = dd = 0.0
        for _ in range(n_trades_per_run):
            if rng.random() < win_rate:
                r = rng.gauss(avg_win_r, win_r_sd) if win_r_sd else avg_win_r
            else:
                r = -(rng.gauss(avg_loss_r, loss_r_sd)
                      if loss_r_sd else avg_loss_r)
                if rng.random() < gap_prob:
                    r -= gap_extra_loss_r
            total += r - cost_r_per_trade
            peak = max(peak, total)
            dd = min(dd, total - peak)
        run_totals.append(total)
        run_max_dd.append(dd)
    srt = sorted(run_totals)
    return {
        "label": SIMULATION_LABEL,
        "kind": SimulationKind.SYNTHETIC_MONTE_CARLO.value,
        "seed": seed, "n_runs": n_runs,
        "n_trades_per_run": n_trades_per_run,
        "assumptions": {"win_rate": win_rate, "avg_win_r": avg_win_r,
                        "avg_loss_r": avg_loss_r,
                        "cost_r_per_trade": cost_r_per_trade,
                        "gap_prob": gap_prob,
                        "gap_extra_loss_r": gap_extra_loss_r},
        "analytic_ev_r_per_trade": round(analytic_ev, 4),
        "simulated_ev_r_per_trade": round(
            statistics.fmean(run_totals) / n_trades_per_run, 4),
        "run_total_r": {"mean": round(statistics.fmean(run_totals), 2),
                        "p5": round(_percentile(srt, 0.05), 2),
                        "p50": round(_percentile(srt, 0.50), 2),
                        "p95": round(_percentile(srt, 0.95), 2),
                        "prob_losing_run_pct": round(
                            100 * sum(1 for t in run_totals if t < 0)
                            / n_runs, 1)},
        "max_drawdown_r": {"median": round(statistics.median(run_max_dd), 2),
                           "p5_worst": round(
                               _percentile(sorted(run_max_dd), 0.05), 2)},
        "sample_disclosure": f"{n_runs} synthetic runs x "
                             f"{n_trades_per_run} trades; inputs are "
                             "assumptions, not observed performance",
    }


def bootstrap_r(r_multiples: list[float], *, seed: int = 42) -> dict:
    """Distribution stats for an observed/paper R list (labelled by caller
    via paper_outcomes; here kind stays PAPER only if caller says so)."""
    return {"label": SIMULATION_LABEL, **_r_stats(list(r_multiples), seed)}


def paper_outcomes(r_multiples: list[float], *, seed: int = 42) -> dict:
    return {"kind": SimulationKind.PAPER.value,
            **bootstrap_r(r_multiples, seed=seed),
            "note": "paper-trade outcomes as supplied; not live performance"}


@dataclasses.dataclass(frozen=True)
class SetupOccurrence:
    """One historical setup instance to replay. Entry is taken at the open
    of bar `entry_index` in that symbol's supplied bar list (the signal
    must therefore be known before that bar: no look-ahead by contract)."""
    symbol: str
    entry_index: int
    stop: float
    target: float
    regime: str = "UNAVAILABLE"


def _replay_one(bars, occ: SetupOccurrence, max_hold_bars: int,
                cost_model: IndianCostModel, quantity: int,
                extra_slippage_r: float) -> dict | None:
    done = completed_bars(bars)
    if not 0 <= occ.entry_index < len(done):
        return None
    entry_bar = done[occ.entry_index]
    entry = entry_bar.open
    long = occ.target > entry > occ.stop
    short = occ.target < entry < occ.stop
    if not (long or short):
        return {"symbol": occ.symbol, "outcome": "INVALID_LEVELS",
                "date": str(entry_bar.day), "regime": occ.regime, "r": None}
    risk = abs(entry - occ.stop)
    exit_price, outcome = None, "NEITHER_TIME_EXIT"
    window = done[occ.entry_index:occ.entry_index + max_hold_bars]
    for bar in window:
        # Gap through stop/target at the open fills at the open, worse.
        if long and bar.open <= occ.stop:
            exit_price, outcome = bar.open, "STOP_FIRST_GAP"
            break
        if short and bar.open >= occ.stop:
            exit_price, outcome = bar.open, "STOP_FIRST_GAP"
            break
        hit_stop = bar.low <= occ.stop if long else bar.high >= occ.stop
        hit_target = bar.high >= occ.target if long \
            else bar.low <= occ.target
        if hit_stop:      # conservative: stop before target same bar (V1 rule)
            exit_price, outcome = occ.stop, "STOP_FIRST"
            break
        if hit_target:
            exit_price, outcome = occ.target, "TARGET_FIRST"
            break
    if exit_price is None:
        exit_price = window[-1].close
    gross_r = ((exit_price - entry) if long else (entry - exit_price)) / risk
    cost_r = cost_model.round_trip_cost_per_share(
        entry, quantity, exit_price) / risk
    return {"symbol": occ.symbol, "date": str(entry_bar.day),
            "regime": occ.regime, "outcome": outcome,
            "entry": round(entry, 2), "exit": round(exit_price, 2),
            "gross_r": round(gross_r, 3), "cost_r": round(cost_r, 3),
            "r": round(gross_r - cost_r - extra_slippage_r, 3),
            "bars_held": len(window)}


def historical_replay(bars_by_symbol: dict, occurrences: list,
                      *, max_hold_bars: int = 20,
                      cost_model: IndianCostModel | None = None,
                      quantity: int = 100, extra_slippage_r: float = 0.0,
                      seed: int = 42,
                      kind: SimulationKind = SimulationKind.HISTORICAL_REPLAY
                      ) -> dict:
    """Replay supplied setup occurrences on supplied bars. Occurrences may
    be SetupOccurrence or dicts with the same fields. Regime segmentation
    uses the regime label carried on each occurrence (supplied, never
    inferred from future bars)."""
    cm = cost_model or IndianCostModel()
    occs = [o if isinstance(o, SetupOccurrence) else SetupOccurrence(**o)
            for o in occurrences]
    results, skipped = [], 0
    for occ in occs:
        bars = bars_by_symbol.get(occ.symbol)
        if bars is None:
            skipped += 1
            continue
        r = _replay_one(bars, occ, max_hold_bars, cm, quantity,
                        extra_slippage_r)
        if r is None:
            skipped += 1
        else:
            results.append(r)
    valid = [r for r in results if r["r"] is not None]
    by_regime: dict[str, list[float]] = {}
    for r in valid:
        by_regime.setdefault(r["regime"], []).append(r["r"])
    outcomes: dict[str, int] = {}
    for r in results:
        outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
    return {
        "label": SIMULATION_LABEL, "kind": kind.value,
        "outcomes": outcomes, "skipped_no_data": skipped,
        "overall": _r_stats([r["r"] for r in valid], seed),
        "by_regime": {k: _r_stats(v, seed)
                      for k, v in sorted(by_regime.items())},
        "cost_basis": "IndianCostModel estimate incl. slippage; "
                      f"quantity {quantity} for flat-brokerage effect",
        "trades": results,
    }


def walk_forward(bars_by_symbol: dict, occurrences: list, *,
                 oos_start_date: str, **kwargs) -> dict:
    """Historical replay split in-sample / out-of-sample by entry date.
    The split is reported, never used to re-tune anything here."""
    full = historical_replay(bars_by_symbol, occurrences,
                             kind=SimulationKind.WALK_FORWARD, **kwargs)
    trades = [t for t in full["trades"] if t["r"] is not None]
    is_rs = [t["r"] for t in trades if t["date"] < oos_start_date]
    oos_rs = [t["r"] for t in trades if t["date"] >= oos_start_date]
    seed = kwargs.get("seed", 42)
    full["in_sample"] = _r_stats(is_rs, seed)
    full["out_of_sample"] = _r_stats(oos_rs, seed)
    full["oos_start_date"] = oos_start_date
    if len(oos_rs) < SMALL_SAMPLE_N:
        full["warning"] = ("out-of-sample n below "
                           f"{SMALL_SAMPLE_N}: do not trust the OOS EV")
    return full
