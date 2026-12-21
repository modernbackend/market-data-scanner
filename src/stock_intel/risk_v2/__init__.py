"""Phase 3.1 risk modules: exit planner, risk manager, position sizer.

Layout note (deviation from the Phase 3.1 brief's suggested paths):
src/stock_intel/risk.py is the V1 position-sizing module imported by the
live pipeline, so a risk/ package would shadow/conflict with it. The new
modules therefore live in risk_v2/ (likewise backtesting_v2/ beside V1
backtest.py). V1 defaults (0.75% risk/trade, max 5 positions, 1.5R/2R
gate) are preserved; V2 proposals exist only as a separate, clearly
labelled profile pending approval. Research proposals only: no order
payloads, no credentials, no execution.
"""
from .exit_planner import ExitPlan, plan_exit
from .position_sizer import SizingProposal, size_position, sizing_scenarios
from .risk_manager import (PROFILES, OpenPosition, ProposedTrade,
                           RiskDecision, RiskProfile, evaluate_trade)

__all__ = ["ExitPlan", "plan_exit", "SizingProposal", "size_position",
           "sizing_scenarios", "PROFILES", "OpenPosition", "ProposedTrade",
           "RiskDecision", "RiskProfile", "evaluate_trade"]
