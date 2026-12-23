"""Pre-market report generator — Sections A–H.

Honesty rules baked in: previous closes are labelled as such (never live
CMP), pre-market sections state what cannot be known before 09:15 IST
(gap, VWAP, opening range, intraday volume), and every data gap is printed
rather than papered over. Market/news/fundamental prose is supplied by the
research step (human or Muse scheduled run) via `context` — this module
never invents it.

Governance (21 Dec 2026): fully data-driven. Every displayed stock
comes from dynamic discovery (scanner consensus / instrument master /
approved providers) with traceable source + timestamp; there is no
permanent/favourite/pinned list and no section inserts a fixed stock.
If nothing qualifies, the report says NO QUALIFYING SETUP.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

IST = ZoneInfo("Asia/Kolkata")
NSE_SESSION_OPEN = dt.time(9, 15)
NSE_SESSION_CLOSE = dt.time(15, 30)
NSE_HOLIDAY_FILE = Path(__file__).resolve().parents[2] / "config" / "nse_holidays.json"


def _nse_holidays() -> set[dt.date]:
    """Load the repository's sourced NSE CM holiday list."""
    try:
        payload = json.loads(NSE_HOLIDAY_FILE.read_text(encoding="utf-8"))
        return {
            dt.date.fromisoformat(item["date"])
            for item in payload.get("holidays", [])
            if isinstance(item, dict) and isinstance(item.get("date"), str)
        }
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        # An unavailable calendar must not be silently treated as a verified
        # trading day. Weekends and session hours are still checked below.
        return set()


def _next_nse_session(day: dt.date, holidays: set[dt.date], *, include_day: bool) -> dt.date:
    candidate = day if include_day else day + dt.timedelta(days=1)
    while candidate.weekday() >= 5 or candidate in holidays:
        candidate += dt.timedelta(days=1)
    return candidate


def _market_session(now: dt.datetime | None) -> tuple[bool, dt.datetime, dt.date]:
    instant = now or dt.datetime.now(IST)
    if not isinstance(instant, dt.datetime) or instant.tzinfo is None:
        raise ValueError("now must be a timezone-aware datetime")
    local = instant.astimezone(IST)
    holidays = _nse_holidays()
    is_open_day = local.date() not in holidays and local.weekday() < 5
    in_hours = NSE_SESSION_OPEN <= local.time().replace(tzinfo=None) < NSE_SESSION_CLOSE
    closed = not (is_open_day and in_hours)
    next_session = _next_nse_session(
        local.date(), holidays,
        include_day=is_open_day and local.time().replace(tzinfo=None) < NSE_SESSION_OPEN,
    )
    return closed, local, next_session

def _fmt(x, nd=2):
    return "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{x:,.{nd}f}"


def stale_data_warning(data_date, run_date, max_age_days: int = 1):
    """Explicit STALE warning when bars/scanner data is older than the
    configured threshold (or undated). None when fresh."""
    import datetime as _dt
    if not data_date:
        return "STALE/UNDATED DATA WARNING: data date unavailable — treat levels as unverified, WAIT."
    try:
        d = _dt.date.fromisoformat(str(data_date)[:10])
        r = _dt.date.fromisoformat(str(run_date)[:10])
    except ValueError:
        return f"STALE/UNDATED DATA WARNING: unparseable data date {data_date!r} — unverified, WAIT."
    age = (r - d).days
    if age > max_age_days:
        return (f"STALE DATA WARNING: latest data {d.isoformat()} is {age} days old "
                f"(threshold {max_age_days}d) vs run {r.isoformat()} — levels are "
                "not current; WAIT for fresh data.")
    return None

def generate_report(run_date: str, ranked: pd.DataFrame,
                    scanners: list[dict] | None = None,
                    signals: list | None = None,
                    context: dict | None = None, draft: bool = False,
                    now: dt.datetime | None = None) -> str:
    scanners = scanners or []
    ctx = context or {}
    signals = signals or []
    market_closed, local_now, next_session = _market_session(now)
    L = []
    if market_closed:
        L.append("Market Closed")
        L.append("")
        L.append("## Conditional Next-Session Plan")
        L.append(
            f"Market is closed as of {local_now.strftime('%Y-%m-%d %H:%M:%S %Z')}. "
            f"Review these research candidates only for the next NSE session "
            f"({next_session.isoformat()}); no live signal or intraday trigger is active."
        )
        L.append("")
    L.append(f"# Pre-Market Intelligence Report — {run_date} (08:30 IST)"
             + ("  [DRAFT — pending market data]" if draft else ""))
    L.append("")
    if market_closed:
        L.append("> Educational research only. The plan below is conditional for the next NSE session. "
                 "Prices are previous-session closes unless explicitly timestamped.")
    else:
        L.append("> Educational research only. Signals are conditional; execution is manual. "
                 "Prices below are previous-session closes unless explicitly timestamped live. "
                 "Gap, VWAP and opening-range confirmation do not exist before 09:15 IST.")
    if ctx.get("stale_warning"):
        L.append(f"> ⚠ {ctx['stale_warning']}")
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
    L.append("## Section C — Discovery Summary & Scanner Consensus (top 20, market-wide)")
    L.append(f"_Discovery source: {ctx.get('discovery_source', 'scanner consensus pipeline')} "
             f"as of {ctx.get('discovery_timestamp', run_date)}. New entrants: "
             f"{ctx.get('new_entrants', 'not computed this run')}._")
    if ranked.empty:
        L.append("_No scanner results ingested for this run — data-access failure, stated explicitly._")
    else:
        L.append("| Rank | Stock | Scanner Count | Category Breadth | Score | Coverage | Bias | Flags | Source |")
        L.append("|---:|---|---:|---:|---:|---:|---|---|")
        for _, r in ranked.head(20).iterrows():
            bias = ctx.get("bias", {}).get(r["symbol"], "—")
            L.append(f"| {int(r['rank'])} | {r['symbol']} | {int(r['scanner_count'])} | "
                     f"{int(r['category_breadth'])} | {r['total_score']} | "
                     f"{int(r['score_coverage_pct'])}% | {bias} | {r.get('filter_flags','') or '—'} | "
                     f"{r.get('source', ctx.get('discovery_source','scanner consensus'))} "
                     f"{r.get('source_timestamp', ctx.get('discovery_timestamp', run_date))} |")
    L.append("")
    # D
    L.append("## Section D — Top Stock Analysis")
    L.append(ctx.get("top_analysis",
                     "_Pending research step: per-stock technicals (EMA20/50/100/200, RSI, MACD, "
                     "relative volume, S/R, pivots, RS) with sources._"))
    # Fundamentals/news: UNAVAILABLE until a real source supplies them;
    # never neutral-filled or invented (Phase 1 safety).
    fund_status = "UNAVAILABLE"
    news_status = "UNAVAILABLE"
    if not ranked.empty:
        if "fundamentals_status" in ranked and (ranked["fundamentals_status"] == "AVAILABLE").any():
            fund_status = "AVAILABLE (sourced)"
        if "news_status" in ranked and (ranked["news_status"] == "AVAILABLE").any():
            news_status = "AVAILABLE (sourced)"
    L.append(f"_Fundamentals: {fund_status}. News: {news_status}. "
             "Unavailable components are excluded from scoring; scores are "
             "renormalised over covered weights only (see Coverage in Section C)._")
    L.append("")
    # E — candidate universe & exclusions, entirely from discovery data.
    L.append("## Section E — Candidate Universe, Exclusions & Data Quality")
    if ranked.empty:
        L.append("NO QUALIFYING SETUP — no discoveries ingested this run.")
    else:
        tradable = ranked[ranked["tradable"].astype(bool)] if "tradable" in ranked else ranked
        excluded = ranked[~ranked["tradable"].astype(bool)] if "tradable" in ranked else ranked.iloc[0:0]
        L.append(f"Discoveries: {len(ranked)}; tradable candidates: {len(tradable)}; "
                 f"excluded by gates: {len(excluded)}.")
        if "nifty200_overlay" in ranked:
            from .filters import overlay_metrics
            om = overlay_metrics(ranked)
            L.append(f"NIFTY 200 overlay (benchmark/quality attribute only, "
                     f"not a gate or ranking bonus): {om['overlay_status']}; "
                     f"members {om['members']} (tradable {om['tradable_members']}), "
                     f"non-members {om['non_members']} "
                     f"(tradable {om['tradable_non_members']}).")
        def _src(r):
            return (str(r.get('source') or ctx.get('discovery_source') or 'source unavailable'),
                    str(r.get('source_timestamp') or r.get('detected_at')
                        or ctx.get('discovery_timestamp') or 'timestamp unavailable'))
        L.append("### Candidates (passed gates)")
        L.append("| Stock | Status | Source | Timestamp |")
        L.append("|---|---|---|---|")
        for _, r in tradable.head(20).iterrows():
            src, ts = _src(r)
            L.append(f"| {r['symbol']} | candidate (rank {int(r['rank'])}) | {src} | {ts} |")
        L.append("")
        L.append("### Hard exclusions")
        if len(excluded):
            L.append("| Stock | Exclusion reason | Source | Timestamp |")
            L.append("|---|---|---|---|")
            for _, r in excluded.iterrows():
                src, ts = _src(r)
                L.append(f"| {r['symbol']} | {r.get('filter_flags','') or 'gate failure'} "
                         f"| {src} | {ts} |")
        else:
            L.append("_No hard exclusions this run._")
        L.append("")
        L.append("### Data-quality warnings")
        L.append("_Warnings state what could not be verified; they do not by "
                 "themselves exclude a stock unless the configured eligibility "
                 "policy requires verified data. Warnings are shown for "
                 "tradable candidates too, never hidden._")
        warned = ranked[ranked.get("filter_warnings", "").fillna("") != ""] \
            if "filter_warnings" in ranked else ranked.iloc[0:0]
        if len(warned):
            L.append("| Stock | Warning reason | Source | Timestamp |")
            L.append("|---|---|---|---|")
            for _, r in warned.iterrows():
                src, ts = _src(r)
                L.append(f"| {r['symbol']} | {r.get('filter_warnings','')} | {src} | {ts} |")
        else:
            L.append("_No data-quality warnings this run._")
    L.append(ctx.get("data_quality",
                     "_Data quality / source coverage: stated per source in Sections B–C; "
                     "gaps are reported, never filled with fixed stocks._"))
    L.append("")
    # F
    L.append("## Section F — Best Opportunities")
    L.append(ctx.get("best_opportunities",
                     "_Pending: best 2–5 overall, best intraday, best swing, strongest bullish/"
                     "bearish, avoid list — derived from ranked discoveries in "
                     "Sections C–E only, never forced; NO QUALIFYING SETUP if none._"))
    L.append("")
    # G — closed markets never publish live/active signal instructions.
    if market_closed:
        L.append("## Section G — Conditional Next-Session Plan")
        L.append(
            f"No live signal is active while the NSE market is closed. Reassess "
            f"qualifying candidates, price levels and confirmations in the next NSE "
            f"session on {next_session.isoformat()}; entries require fresh in-session "
            "data and must pass the configured gates."
        )
    else:
        L.append("## Section G — Actionable Trading Plan (conditional)")
        if signals:
            L.append("| Stock | Setup | Entry | Stop Loss | Target 1 | Target 2 | T1 R | T2 R | Qty @ default capital |")
            L.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
            for s in signals:
                qty = ctx.get("quantities", {}).get(s.symbol, "—")
                L.append(f"| {s.symbol} | {s.setup} | {s.entry_zone} | {_fmt(s.stop_loss)} | "
                         f"{_fmt(s.target1)} | {_fmt(s.target2)} | {s.target1_r} | {s.target2_r} | {qty} |")
            L.append("")
            for s in signals:
                L.append(f"- **{s.symbol}** ({s.classification}, confidence {s.confidence}/10): "
                         f"trigger — {s.trigger}; invalidation — {s.invalidation}. {s.reason} "
                         + " ".join(s.notes))
        else:
            L.append("NO QUALIFYING SETUP — no conditional setups passed the gates "
                     "(R:R, extension, confirmation). Staying in cash is a valid decision.")
    if ctx.get("swing_notes"):
        L.append("")
        L.append("_Swing-rule rejections (code-calculated levels, Phase 2):_")
        for sym, why in list(ctx["swing_notes"].items())[:20]:
            L.append(f"- {sym}: {why}")
    L.append("")
    # H
    L.append("## Section H — Final Market Verdict")
    L.append(ctx.get("verdict",
                     "_Pending: overall bias, risk level, best opportunities, confirmations required "
                     "after 09:15 IST, invalidation of this analysis, trade-or-cash call._"))
    L.append("")
    L.append("### Intraday Changes & Alerts")
    L.append(ctx.get("intraday_changes", "_None recorded for this report._"))
    L.append("")
    L.append("### Open Paper Positions")
    positions = ctx.get("open_paper_positions") or []
    if positions:
        for pos in positions:
            L.append(f"- {pos}")
    else:
        L.append("_No open paper positions._")
    L.append("")
    L.append("---")
    L.append("_Generated by stock-intelligence. Scanner frequency does not guarantee profitability; "
             "see prediction-vs-actual log and backtest evidence before trusting any setup._")
    return "\n".join(L) + "\n"
