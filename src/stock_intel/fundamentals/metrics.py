"""Fundamentals metric model (Phase 3.1): filings first, nothing invented.

Reported inputs (from exchange filings / annual reports, supplied by the
caller with period + source) are kept strictly separate from calculated
metrics. Every metric states its basis (reported|calculated), its inputs,
and is None/UNAVAILABLE when an input is missing or a denominator is
zero/negative where that makes the ratio meaningless. No score is
produced here and no metric generates a trade label.
All money values in INR crore unless named otherwise (caller's unit,
stated on the record); ratios are unit-free either way.
"""
from __future__ import annotations

import dataclasses


@dataclasses.dataclass
class ReportedFinancials:
    company: str
    period: str                       # e.g. "FY2026" / "Q2 FY2027"
    source: str                       # filing reference, required honesty
    symbol: str = ""
    isin: str = ""
    unit: str = "INR_crore"
    revenue: float | None = None
    revenue_prev: float | None = None
    ebitda: float | None = None
    ebit: float | None = None
    pat: float | None = None          # profit after tax
    pat_prev: float | None = None
    total_debt: float | None = None
    cash_and_equivalents: float | None = None
    equity: float | None = None
    capital_employed: float | None = None
    operating_cash_flow: float | None = None
    capex: float | None = None
    eps_reported: float | None = None         # INR/share, as reported
    book_value_per_share_reported: float | None = None
    price_inr: float | None = None            # supplied quote, dated by caller


def _metric(value, basis, inputs, note=""):
    if value is None:
        return {"value": None, "status": "UNAVAILABLE", "basis": basis,
                "inputs": inputs, "note": note or "input missing"}
    return {"value": round(value, 4), "status": "OK", "basis": basis,
            "inputs": inputs, "note": note}


def _ratio(num, den):
    if num is None or den is None or den == 0:
        return None
    return num / den


def _growth(now, prev):
    if now is None or prev is None or prev <= 0:
        return None
    return (now / prev - 1) * 100


def compute_metrics(r: ReportedFinancials) -> dict:
    """Growth / margin / leverage / cashflow / return / valuation metrics."""
    m: dict[str, dict] = {}
    m["revenue_growth_pct"] = _metric(
        _growth(r.revenue, r.revenue_prev), "calculated",
        ["revenue", "revenue_prev"])
    m["pat_growth_pct"] = _metric(
        _growth(r.pat, r.pat_prev), "calculated", ["pat", "pat_prev"],
        "" if r.pat_prev is None or r.pat_prev > 0 else
        "prior PAT <= 0: growth % not meaningful")
    m["ebitda_margin_pct"] = _metric(
        None if _ratio(r.ebitda, r.revenue) is None
        else _ratio(r.ebitda, r.revenue) * 100,
        "calculated", ["ebitda", "revenue"])
    m["pat_margin_pct"] = _metric(
        None if _ratio(r.pat, r.revenue) is None
        else _ratio(r.pat, r.revenue) * 100,
        "calculated", ["pat", "revenue"])
    m["debt_to_equity"] = _metric(
        _ratio(r.total_debt, r.equity) if (r.equity or 0) > 0 else None,
        "calculated", ["total_debt", "equity"],
        "" if (r.equity or 0) > 0 else "equity missing/<=0")
    net_debt = None if r.total_debt is None or \
        r.cash_and_equivalents is None else \
        r.total_debt - r.cash_and_equivalents
    m["net_debt"] = _metric(net_debt, "calculated",
                            ["total_debt", "cash_and_equivalents"])
    m["net_debt_to_ebitda"] = _metric(
        _ratio(net_debt, r.ebitda) if (r.ebitda or 0) > 0 else None,
        "calculated", ["net_debt", "ebitda"])
    m["ocf_to_pat"] = _metric(
        _ratio(r.operating_cash_flow, r.pat) if (r.pat or 0) > 0 else None,
        "calculated", ["operating_cash_flow", "pat"],
        "cash conversion; >1 is strong, persistently <0.7 is a flag")
    fcf = None if r.operating_cash_flow is None or r.capex is None \
        else r.operating_cash_flow - abs(r.capex)
    m["free_cash_flow"] = _metric(fcf, "calculated",
                                  ["operating_cash_flow", "capex"])
    m["roe_pct"] = _metric(
        None if (r.equity or 0) <= 0 or r.pat is None
        else r.pat / r.equity * 100,
        "calculated", ["pat", "equity"],
        "period-end equity (average equity not supplied)")
    m["roce_pct"] = _metric(
        None if (r.capital_employed or 0) <= 0 or r.ebit is None
        else r.ebit / r.capital_employed * 100,
        "calculated", ["ebit", "capital_employed"])
    m["eps"] = _metric(r.eps_reported, "reported", ["eps_reported"])
    m["pe_ratio"] = _metric(
        _ratio(r.price_inr, r.eps_reported)
        if (r.eps_reported or 0) > 0 else None,
        "calculated", ["price_inr", "eps_reported"],
        "" if (r.eps_reported or 0) > 0 else
        "EPS missing/<=0: P/E not meaningful")
    m["pb_ratio"] = _metric(
        _ratio(r.price_inr, r.book_value_per_share_reported)
        if (r.book_value_per_share_reported or 0) > 0 else None,
        "calculated", ["price_inr", "book_value_per_share_reported"])
    return {"company": r.company, "symbol": r.symbol, "isin": r.isin,
            "period": r.period, "source": r.source, "unit": r.unit,
            "metrics": m,
            "coverage": f"{sum(1 for v in m.values() if v['status']=='OK')}"
                        f"/{len(m)} metrics available",
            "note": "reported inputs as supplied from filings; calculated "
                    "metrics show inputs; missing = UNAVAILABLE, never "
                    "estimated"}
