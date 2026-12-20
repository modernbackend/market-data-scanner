"""Pre-market report generator — Sections A–H.

Honesty rules baked in: previous closes are labelled as such (never live
CMP), pre-market sections state what cannot be known before 09:15 IST
(gap, VWAP, opening range, intraday volume), and every data gap is printed
rather than papered over. Market/news/fundamental prose is supplied by the
research step (human or Muse scheduled run) via `context` — this module
never invents it.
"""
from __future__ import annotations
import pandas as pd

def _fmt(x, nd=2):
    return "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{x:,.{nd}f}"

def generate_report(run_date: str, ranked: pd.DataFrame, watchlist: list[str],
                    scanners: list[dict], signals: list | None = None,
                    context: dict | None = None, draft: bool = False) -> str:
    ctx = context or {}
    signals = signals or []
    L = []
    L.append(f"# Pre-Market Intelligence Report — {run_date} (08:30 IST)"
             + ("  [DRAFT — pending market data]" if draft else ""))
    L.append("")
    L.append("> Educational research only. Signals are conditional; execution is manual. "
             "Prices below are previous-session closes unless explicitly timestamped live. "
             "Gap, VWAP and opening-range confirmation do not exist before 09:15 IST.")
    L.append("")
    # A
    L.append("## Section A — Market Overview")
    L.append(ctx.get("market_overview",
                     "_Pending research step: NIFTY 50 / BANK NIFTY / MIDCAP / SMALLCAP trend, "
                     "India VIX, sectors, FII/DII, breadth, GIFT NIFTY, global cues, regime call._"))
    L.append("")
    # B
    L.append("## Section B — Chartink Scanner Audit")
    L.append("| ID | Scanner | Category | Timeframe | Segment | Direction | Enabled |")
    L.append("|---|---|---|---|---|---|---|")
    for s in scanners:
        L.append(f"| {s['id']} | [{s['name']}]({s['url']}) | {s['category']} | {s['timeframe']} "
                 f"| {s['segment']} | {s['direction']} | {'yes' if s['enabled'] else 'NO'} |")
    L.append("")
    L.append("_Exact conditions and backtest evidence per scanner: `config/scanners.yaml`. "
             "Chartink has no unrestricted public API; results come from public pages/exports._")
    L.append("")
    # C
    L.append("## Section C — Scanner Consensus (top 20)")
    if ranked.empty:
        L.append("_No scanner results ingested for this run — data-access failure, stated explicitly._")
    else:
        L.append("| Rank | Stock | Scanner Count | Category Breadth | Score | Coverage | Bias | Flags |")
        L.append("|---:|---|---:|---:|---:|---:|---|---|")
        for _, r in ranked.head(20).iterrows():
            bias = ctx.get("bias", {}).get(r["symbol"], "—")
            L.append(f"| {int(r['rank'])} | {r['symbol']} | {int(r['scanner_count'])} | "
                     f"{int(r['category_breadth'])} | {r['total_score']} | "
                     f"{int(r['score_coverage_pct'])}% | {bias} | {r.get('filter_flags','') or '—'} |")
    L.append("")
    # D
    L.append("## Section D — Top Stock Analysis")
    L.append(ctx.get("top_analysis",
                     "_Pending research step: per-stock technicals (EMA20/50/100/200, RSI, MACD, "
                     "relative volume, S/R, pivots, RS), fundamentals and dated news with sources._"))
    L.append("")
    # E
    L.append("## Section E — Permanent Watchlist")
    L.append("| Stock | Trend | Scanner Count | Signal | Confidence |")
    L.append("|---|---|---:|---|---:|")
    sig_by = {s.symbol: s for s in signals}
    rank_by = {r["symbol"]: r.to_dict() for _, r in ranked.iterrows()} if not ranked.empty else {}
    for sym in watchlist:
        r = rank_by.get(sym, {})
        s = sig_by.get(sym)
        trend = ctx.get("trend", {}).get(sym, "—")
        L.append(f"| {sym} | {trend} | {int(r['scanner_count']) if r else 0} | "
                 f"{s.classification if s else 'WAIT (no confirmed setup)'} | "
                 f"{s.confidence if s else '—'} |")
    L.append("")
    # F
    L.append("## Section F — Best Opportunities")
    L.append(ctx.get("best_opportunities",
                     "_Pending: best 2–5 overall, best intraday, best swing, strongest bullish/"
                     "bearish, avoid list, monitor list — derived from Sections C–E, never forced._"))
    L.append("")
    # G
    L.append("## Section G — Actionable Trading Plan (conditional)")
    if signals:
        L.append("| Stock | Setup | Entry | Stop Loss | Target 1 | Target 2 | R:R | Qty @ default capital |")
        L.append("|---|---|---:|---:|---:|---:|---:|---:|")
        for s in signals:
            qty = ctx.get("quantities", {}).get(s.symbol, "—")
            L.append(f"| {s.symbol} | {s.setup} | {s.entry_zone} | {_fmt(s.stop_loss)} | "
                     f"{_fmt(s.target1)} | {_fmt(s.target2)} | {s.risk_reward} | {qty} |")
        L.append("")
        for s in signals:
            L.append(f"- **{s.symbol}** ({s.classification}, confidence {s.confidence}/10): "
                     f"trigger — {s.trigger}; invalidation — {s.invalidation}. {s.reason} "
                     + " ".join(s.notes))
    else:
        L.append("_No conditional setups passed the gates (R:R, extension, confirmation). "
                 "Staying in cash is a valid decision._")
    L.append("")
    # H
    L.append("## Section H — Final Market Verdict")
    L.append(ctx.get("verdict",
                     "_Pending: overall bias, risk level, best opportunities, confirmations required "
                     "after 09:15 IST, invalidation of this analysis, trade-or-cash call._"))
    L.append("")
    L.append("---")
    L.append("_Generated by stock-intelligence. Scanner frequency does not guarantee profitability; "
             "see prediction-vs-actual log and backtest evidence before trusting any setup._")
    return "\n".join(L) + "\n"
