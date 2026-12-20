"""Phase 3.1 scenario simulation.

Layout note: src/stock_intel/backtest.py is the V1 cost-aware backtester,
so the new package is backtesting_v2/ to avoid shadowing it. Everything
here is labelled SIMULATION_NOT_PREDICTION and distinguishes synthetic
Monte Carlo, historical replay, walk-forward splits and paper outcomes.
"""
from .scenario_simulator import (SIMULATION_LABEL, SimulationKind,
                                 bootstrap_r, historical_replay,
                                 monte_carlo, paper_outcomes, walk_forward)

__all__ = ["SIMULATION_LABEL", "SimulationKind", "bootstrap_r",
           "historical_replay", "monte_carlo", "paper_outcomes",
           "walk_forward"]
