"""CLI: python -m stock_intel.cli <command>

  sample            ingest bundled Fri 18 Dec 2026 sample, aggregate, rank,
                    write reports/2026-12-21-premarket-draft.md + print top 20
  ingest-export     --file export.csv --scanner SC05 --date 2026-12-21
  ingest-paste      --file paste.txt --date 2026-12-21
  report            --date YYYY-MM-DD [--results long.csv] [--levels levels.csv]
                    [--yfinance]  opt-in tier3 unofficial delayed fetch
  performance       prediction-vs-actual summary from logs/predictions.csv
  instruments       build ISIN instrument master (V2 Phase 1; does not change
                    live report universe): --nse EQUITY_L.csv [--bse file.csv]
                    [--as-of YYYY-MM-DD] [--out master.csv] [--db master.db]
  eod-ingest        ingest official exchange EOD bhavcopy file (V2 Phase 2,
                    broker-independent; does not change live reports):
                    --exchange NSE|BSE --file bhavcopy.csv[.zip]
                    [--source-url URL] [--db data/market/market_data.db]
                    [--raw-dir data/raw] [--master instrument_master.csv]
  eod-coverage      verified stored-data coverage from the market DB
  backtest-adjusted adjusted-history swing evidence vs actual ^NSEI:
                    --bars adjusted_stocks.csv --benchmark nifty50_adjusted.csv
                    [--test-start YYYY-MM-DD] [--capital INR] [--trades-out CSV]
  eod-record-failure record a blocked/failed official fetch (evidence log)
  analytics-shadow  Phase 3 SHADOW_ONLY regime/sector/RS snapshot from
                    stored EOD bars: --as-of YYYY-MM-DD
                    [--db data/market/market_data.db]
                    [--out reports/phase3/daily-market-intelligence.md]
"""
from __future__ import annotations
import argparse, pathlib, sys
import pandas as pd

from . import aggregate as agg_mod, filters as filt, ingest, ranking, report as report_mod
from .config import ROOT, load_profile, load_scanners, scanner_index, load_universe
from .signals import make_signal, swing_levels
from .risk import sizing_table, apply_portfolio_limits
from .tracking import (performance_report, append_predictions,
                       append_paper_trades, paper_performance)
from . import instruments as inst_mod
from .universes import candidate_symbols
from . import eod as eod_mod, market_store as mstore

def _pipeline(results: pd.DataFrame, snapshots: dict | None = None):
    profile, scanners = load_profile(), load_scanners()
    agg = agg_mod.aggregate(results, scanner_index(scanners))
    agg = filt.apply_filters(agg, profile, load_universe(profile), snapshots)
    ranked = ranking.rank(agg, profile, snapshots)
    return profile, scanners, ranked

def _rs_aligned(dates, closes, benchmark_close, period=63):
    """Date-aligned excess return vs benchmark (pp), None if insufficient.
    benchmark_close: pandas Series indexed by date (Phase A wiring)."""
    if benchmark_close is None:
        return None
    bench = {d: float(v) for d, v in benchmark_close.items()}
    common = [(c, bench[d]) for d, c in zip(dates, closes) if d in bench]
    if len(common) <= period:
        return None
    (s_now, b_now), (s_then, b_then) = common[-1], common[-1 - period]
    if not s_then or not b_then:
        return None
    return round(((s_now / s_then) - (b_now / b_then)) * 100, 3)

def build_snapshots(levels_csv=None, results=None, symbols=None,
                    market_db=None, bars_by_symbol=None,
                    benchmark_close=None, benchmark_label=None) -> dict:
    """Real price snapshots from real data only (Phase 1 bug 3).
    Sources, in increasing richness: scanner-results close/volume;
    levels-file fields (close/RSI/EMA/volume — only fields actually
    present); EOD store bars -> indicators.snapshot; caller-supplied
    bars_by_symbol (e.g. Phase A yfinance tier3 bars). When a labelled
    benchmark_close series is supplied, rs_vs_bench_pp is computed
    date-aligned from bars+benchmark and ranking coverage reflects the
    RS component; without it RS stays missing (never invented).
    Missing fields stay missing (NaN/None) with snapshot_source
    labelled; nothing is fabricated (previously bars=252 was invented
    — removed)."""
    import math, sqlite3
    from . import indicators
    out: dict[str, dict] = {}
    def _num(v):
        try:
            f = float(v)
            return f if math.isfinite(f) else None
        except (TypeError, ValueError):
            return None
    if results is not None and len(results):
        for sym, g in results.groupby("symbol"):
            close = g["close"].dropna() if "close" in g else []
            vol = g["volume"].dropna() if "volume" in g else []
            out[str(sym)] = {
                "close": _num(close.iloc[-1]) if len(close) else None,
                "volume": _num(vol.iloc[-1]) if len(vol) else None,
                "snapshot_source": "scanner-results"}
    if levels_csv is not None and pathlib.Path(levels_csv).exists():
        lv = pd.read_csv(levels_csv)
        for _, r in lv.iterrows():
            sym = str(r["symbol"])
            s = out.setdefault(sym, {})
            trend = None
            if {"ema20", "ema50", "close"} <= set(lv.columns) \
                    and _num(r.get("ema20")) and _num(r.get("ema50")) and _num(r.get("close")):
                trend = ("uptrend" if r["close"] > r["ema20"] > r["ema50"]
                         else "downtrend" if r["close"] < r["ema20"] < r["ema50"]
                         else "sideways/mixed")
            avg_vol = _num(r.get("avg_volume_20"))
            vol = _num(r.get("fri_volume")) or _num(r.get("volume"))
            s.update({
                "close": _num(r.get("close")) or s.get("close"),
                "trend": trend,
                "rsi14": _num(r.get("rsi14")),
                "macd_hist": _num(r.get("macd_hist")),
                "avg_volume_20": avg_vol,
                "rel_volume": (vol / avg_vol) if (vol and avg_vol) else None,
                "rs_vs_bench_pp": _num(r.get("rs_vs_bench_pp")),
                "bars": _num(r.get("bars")),   # only if the file states it
                "snapshot_source": "levels-file"})
    if market_db is not None and pathlib.Path(market_db).exists():
        syms = [str(s) for s in (symbols or list(out))]
        if syms:
            con = sqlite3.connect(f"file:{market_db}?mode=ro", uri=True)
            try:
                q = ("SELECT symbol, trading_date, open, high, low, close, volume "
                     "FROM ohlcv_bars WHERE symbol IN (%s) "
                     "ORDER BY symbol, trading_date" % ",".join("?" * len(syms)))
                bars = pd.read_sql(q, con, params=syms)
            except Exception:
                bars = pd.DataFrame()
            con.close()
            for sym, g in bars.groupby("symbol"):
                g = g.tail(260)
                if len(g) < 60:
                    continue
                snap = indicators.snapshot(
                    g[["open", "high", "low", "close", "volume"]].reset_index(drop=True))
                snap["snapshot_source"] = f"eod-store (last bar {g['trading_date'].iloc[-1]})"
                if benchmark_close is not None:
                    import datetime as _dt
                    dates = [_dt.date.fromisoformat(str(d)[:10])
                             for d in g["trading_date"]]
                    snap["rs_vs_bench_pp"] = _rs_aligned(
                        dates, list(g["close"]), benchmark_close)
                    snap["benchmark_label"] = benchmark_label
                out[str(sym)] = {**out.get(str(sym), {}), **snap}
    if bars_by_symbol:
        for sym, bars in bars_by_symbol.items():
            if bars is None or not len(bars):
                continue
            if isinstance(bars, pd.DataFrame):
                df = bars.tail(260).reset_index(drop=True)
                dates = list(df["trading_date"]) if "trading_date" in df else []
                closes = list(df["close"])
                source = "caller-bars"
            else:  # OHLCVBar list (e.g. yfinance tier3)
                bars = sorted(bars, key=lambda b: b.trading_date)[-260:]
                df = pd.DataFrame([{"open": b.open, "high": b.high,
                                    "low": b.low, "close": b.close,
                                    "volume": b.volume} for b in bars])
                dates = [b.trading_date for b in bars]
                closes = [b.close for b in bars]
                source = bars[-1].source
            if len(df) < 60:
                continue
            snap = indicators.snapshot(df)
            snap["snapshot_source"] = f"{source} (last bar {dates[-1]})" if dates else source
            if benchmark_close is not None:
                snap["rs_vs_bench_pp"] = _rs_aligned(dates, closes,
                                                     benchmark_close)
                snap["benchmark_label"] = benchmark_label
            out[str(sym)] = {**out.get(str(sym), {}), **snap}
    return out

def _snapshots_from_levels(levels_csv: pathlib.Path) -> dict:
    return build_snapshots(levels_csv=levels_csv)

def _signals_from_levels(levels_csv: pathlib.Path, ranked: pd.DataFrame, profile: dict,
                         open_positions: list | None = None):
    """Build conditional swing signals for candidate-universe symbols present
    in a levels file (symbol, swing_entry_trigger, swing_sl, swing_t1,
    swing_t2, ...).

    Governance: candidates are ranked tradable discoveries in rank order
    (universes.candidate_symbols) from dynamic discovery only. No symbol
    list is read here; symbols absent from discoveries or flagged
    non-tradable get no signal.
    """
    if not levels_csv.exists():
        return [], {}
    lv = pd.read_csv(levels_csv).set_index("symbol")
    score = {r["symbol"]: r["total_score"] for _, r in ranked.iterrows()}
    coverage = {r["symbol"]: r.get("score_coverage_pct") for _, r in ranked.iterrows()}
    # Active-scanner overlap from this run's aggregation (excludes reserve/
    # broken scanners); the levels file's historical overlap may include them.
    overlap = {r["symbol"]: int(r["scanner_count"]) for _, r in ranked.iterrows()}
    signals, quantities = [], {}
    for sym in candidate_symbols(ranked):
        if sym not in lv.index:
            continue
        r = lv.loc[sym]
        # Extended-move flag is data-driven for every symbol alike: explicit
        # `extended` column if supplied, else a >=8% day move in the levels
        # data. (Previously one symbol was hardcoded by name/date.)
        if "extended" in lv.columns and pd.notna(r.get("extended")):
            extended = str(r["extended"]).strip().lower() in ("true", "1", "yes")
        elif "day_chg_pct" in lv.columns and pd.notna(r.get("day_chg_pct")):
            extended = float(r["day_chg_pct"]) >= 8.0
        else:
            extended = False
        chg = (f" ({float(r['day_chg_pct']):+.2f}%)"
               if "day_chg_pct" in lv.columns and pd.notna(r.get("day_chg_pct")) else "")
        s = make_signal(sym, score.get(sym, 50), float(r["swing_entry_trigger"]),
                        float(r["swing_sl"]), float(r["swing_t1"]), float(r["swing_t2"]),
                        profile, setup="Swing", extended=extended,
                        trigger=f"close above {float(r['swing_entry_trigger']):.2f} with volume; "
                                "recheck gap at open",
                        reason=f"Active-scanner overlap {overlap.get(sym, 0)}; RSI {r['rsi14']}; "
                               f"previous close {r['close']}{chg}.",
                        score_coverage_pct=coverage.get(sym))
        signals.append(s)
        quantities[sym] = sizing_table(float(r["swing_entry_trigger"]),
                                       float(r["swing_sl"]), profile)[1]["quantity"]
    # Portfolio caps (Phase 1 bug 2): actionable setups in rank order must
    # respect max positions / total value / total open risk incl. existing.
    capital = profile["capital_inr"]["default"]
    actionable = [s for s in signals
                  if s.classification in ("BUY SETUP", "SELL SETUP",
                                          "STRONG BUY SETUP", "STRONG SELL SETUP")]
    capped = apply_portfolio_limits(
        [{"symbol": s.symbol, "entry": float(s.entry_zone),
          "stop_loss": s.stop_loss, "quantity": quantities[s.symbol]}
         for s in actionable],
        open_positions or [], capital, profile)
    for s, c in zip(actionable, capped):
        quantities[s.symbol] = c["quantity"]
        if c["quantity"] <= 0:
            s.classification = "WAIT"
            s.notes.append(c["portfolio_note"])
        elif c["portfolio_note"]:
            s.notes.append(c["portfolio_note"])
    return signals, quantities


def _apply_caps(signals, quantities, profile, open_positions):
    capital = profile["capital_inr"]["default"]
    actionable = [s for s in signals if s.classification in
                  ("BUY SETUP", "SELL SETUP", "STRONG BUY SETUP", "STRONG SELL SETUP")]
    capped = apply_portfolio_limits(
        [{"symbol": s.symbol, "entry": float(s.entry_zone),
          "stop_loss": s.stop_loss, "quantity": quantities[s.symbol]}
         for s in actionable], open_positions or [], capital, profile)
    for s, c in zip(actionable, capped):
        quantities[s.symbol] = c["quantity"]
        if c["quantity"] <= 0:
            s.classification = "WAIT"; s.notes.append(c["portfolio_note"])
        elif c["portfolio_note"]:
            s.notes.append(c["portfolio_note"])
    return signals, quantities

def load_bars(market_db, symbols):
    """Daily bars per symbol from EOD store (real data only)."""
    import sqlite3
    out = {}
    if not market_db or not pathlib.Path(market_db).exists() or not symbols:
        return out
    con = sqlite3.connect(f"file:{market_db}?mode=ro", uri=True)
    try:
        q = ("SELECT symbol, trading_date, open, high, low, close, volume "
             "FROM ohlcv_bars WHERE symbol IN (%s) ORDER BY symbol, trading_date"
             % ",".join("?" * len(symbols)))
        bars = pd.read_sql(q, con, params=list(symbols))
    except Exception:
        bars = pd.DataFrame()
    con.close()
    for sym, g in bars.groupby("symbol"):
        out[str(sym)] = g.tail(260).reset_index(drop=True)
    return out

def _signals_from_bars(ranked, profile, market_db, open_positions=None):
    """Phase 2 end-to-end: code-calculated swing levels from price bars,
    no levels file. Candidates failing swing rules get no signal (reason
    recorded in returned notes dict); stale bars => WAIT via caller ctx."""
    symbols = candidate_symbols(ranked)
    bars = load_bars(market_db, symbols)
    score = {r["symbol"]: r["total_score"] for _, r in ranked.iterrows()}
    coverage = {r["symbol"]: r.get("score_coverage_pct") for _, r in ranked.iterrows()}
    signals, quantities, notes, last_bar = [], {}, {}, None
    for sym in symbols:
        df = bars.get(sym)
        if df is None or not len(df):
            notes[sym] = "no price bars in EOD store — unverified, WAIT"; continue
        last_bar = max(last_bar or "", str(df["trading_date"].iloc[-1]))
        lv = swing_levels(df[["open","high","low","close","volume"]], profile)
        if not lv["ok"]:
            notes[sym] = lv["reason"]; continue
        s = make_signal(sym, score.get(sym, 50), lv["entry"], lv["stop"],
                        lv["target1"], lv["target2"], profile, setup="Swing",
                        trigger=f"close above {lv['entry']:.2f} with volume; "
                                f"zone to {lv['entry_zone_high']:.2f}, "
                                f"no chase above {lv['no_chase_above']:.2f}",
                        reason=f"Code-calculated swing levels; RSI {lv['rsi14']}, "
                               f"relvol {lv['rel_volume']}x, ATR {lv['atr14']}, "
                               f"partial 50% at T1, time stop {lv['time_stop_sessions']} sessions.",
                        score_coverage_pct=coverage.get(sym))
        s.invalidation = lv["invalidation"]
        signals.append(s)
        quantities[sym] = sizing_table(lv["entry"], lv["stop"], profile)[1]["quantity"]
    signals, quantities = _apply_caps(signals, quantities, profile, open_positions)
    return signals, quantities, notes, last_bar

def cmd_sample(_args) -> int:
    """Bundled dated sample: every symbol/verdict derives from the sample
    scanner-results file + levels file at runtime — nothing hardcoded."""
    sample = ROOT / "data/sample/scanner_results_2026-12-18.csv"
    results = ingest.from_long_csv(sample)
    levels = pathlib.Path.home() / "workspace/chartink-scanners/results/common_stock_levels.csv"
    snapshots = build_snapshots(
        levels_csv=levels, results=results,
        symbols=sorted(results["symbol"].unique()),
        market_db=ROOT / "data/market/market_data.db")
    profile, scanners, ranked = _pipeline(results, snapshots)
    signals, quantities = _signals_from_levels(levels, ranked, profile)
    top = candidate_symbols(ranked, limit=5)
    extended = []
    if levels.exists():
        lv = pd.read_csv(levels)
        if "day_chg_pct" in lv.columns:
            extended = [str(r["symbol"]) for _, r in lv.iterrows()
                        if pd.notna(r.get("day_chg_pct")) and float(r["day_chg_pct"]) >= 8.0
                        and str(r["symbol"]) in set(ranked["symbol"])]
    verdict = ("_Draft verdict (derived from sample data): conditional only. "
               + (f"Top-ranked candidates: {', '.join(top)}. " if top else "NO QUALIFYING SETUP. ")
               + (f"Extended, do not chase: {', '.join(extended)}. " if extended else "")
               + "Confirm gap/triggers after 09:15 IST; sample data is dated, not live._")
    ctx = {
        "market_overview": ("_Draft from bundled sample scanner results "
                            f"({sample.name}); market overview pending research step — "
                            "do not trade this draft as live._"),
        "discovery_source": f"bundled sample {sample.name}",
        "discovery_timestamp": "2026-12-18",
        "quantities": quantities,
        "verdict": verdict,
    }
    md = report_mod.generate_report("2026-12-21", ranked, scanners, signals, ctx, draft=True)
    out = ROOT / "reports/2026-12-21-premarket-draft.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    print(ranked.head(20)[["rank", "symbol", "scanner_count", "category_breadth",
                           "total_score", "score_coverage_pct", "filter_flags"]]
          .to_string(index=False))
    print(f"\n{len(ranked)} unique symbols ranked; report -> {out}")
    return 0

def cmd_ingest(args) -> int:
    if args.cmd == "ingest-export":
        df = ingest.from_chartink_export(args.file, args.scanner, args.date)
    else:
        df = ingest.from_manual_paste(pathlib.Path(args.file).read_text(), args.date)
    out = ROOT / f"data/results-{args.date}.csv"
    df.to_csv(out, mode="a", header=not out.exists(), index=False)
    print(f"ingested {len(df)} rows -> {out}")
    return 0

def _yfinance_snapshots_input(args, symbols, profile):
    """Phase A opt-in live fetch (tier3 unofficial delayed). Only runs
    when --yfinance is passed or profile yfinance.enabled is true.
    Returns (bars_by_symbol, benchmark_close, benchmark_label, notes);
    failures are explicit UNAVAILABLE notes, never a silent fallback."""
    import datetime as dt
    cfg = profile.get("yfinance", {}) or {}
    if not (getattr(args, "yfinance", False) or cfg.get("enabled")):
        return None, None, None, []
    from .yfinance_provider import (YFinanceProvider, compare_with_stored,
                                    last_bar_calendar_check, resolve_benchmark)
    from .market_data import OHLCVBar
    end = dt.date.fromisoformat(args.date)
    start = end - dt.timedelta(days=400)
    cache = cfg.get("cache_path", "data/market/yfinance_cache.db")
    provider = YFinanceProvider(
        cache_path=ROOT / cache,
        min_interval_seconds=float(cfg.get("min_interval_seconds", 1.0)),
        max_retries=int(cfg.get("max_retries", 2)),
        backoff_base_seconds=float(cfg.get("backoff_base_seconds", 1.0)),
        cache_ttl_hours=float(cfg.get("cache_ttl_hours", 12)))
    notes = ["yfinance tier3 unofficial delayed fetch enabled for this run"]
    bench_series, bench_label, bench_warn = resolve_benchmark(
        provider, start=start, end=end)
    notes += bench_warn
    if bench_series is None:
        notes.append("benchmark UNAVAILABLE; RS component not computed, "
                     "ranking coverage reduced accordingly")
    bars_by_symbol = provider.fetch_many(symbols, exchange="NSE",
                                         start=start, end=end)
    notes += provider.warnings
    missing = [s for s in symbols if s not in bars_by_symbol]
    if missing:
        notes.append(f"yfinance bars UNAVAILABLE for {len(missing)} "
                     f"symbol(s): {', '.join(missing[:10])}")
    # Discrepancy vs stored EOD overlap + calendar check (flag, not hide).
    disc_pct = float(profile.get("data_quality", {})
                     .get("yfinance_discrepancy_pct", 1.0))
    stored = load_bars(ROOT / "data/market/market_data.db",
                       list(bars_by_symbol))
    for sym, bars in bars_by_symbol.items():
        chk = last_bar_calendar_check(bars, as_of=end)
        if chk["status"] != "OK":
            notes.append(f"{sym} last-bar calendar check: {chk}")
        df = stored.get(sym)
        if df is not None and len(df):
            stored_bars = [OHLCVBar(
                exchange="BSE",
                trading_date=dt.date.fromisoformat(str(r.trading_date)[:10]),
                open=r.open, high=r.high, low=r.low, close=r.close,
                volume=r.volume, source="stored EOD",
                retrieved_at=dt.datetime.now(dt.timezone.utc), symbol=sym)
                for r in df.itertuples()]
            cmp_ = compare_with_stored(bars, stored_bars,
                                       discrepancy_pct=disc_pct)
            if cmp_["status"] == "DISCREPANCY":
                notes.append(f"{sym} DISCREPANCY vs stored EOD: {cmp_}")
    return bars_by_symbol, bench_series, bench_label, notes

def cmd_report(args) -> int:
    results = ingest.from_long_csv(args.results)
    levels = pathlib.Path(args.levels) if args.levels else None
    profile0 = load_profile()
    symbols = sorted(results["symbol"].unique())
    yf_bars, bench_close, bench_label, yf_notes = _yfinance_snapshots_input(
        args, symbols, profile0)
    for note in yf_notes:
        print(f"[yfinance] {note}")
    snapshots = build_snapshots(
        levels_csv=levels, results=results,
        symbols=symbols,
        market_db=ROOT / "data/market/market_data.db",
        bars_by_symbol=yf_bars, benchmark_close=bench_close,
        benchmark_label=bench_label)
    profile, scanners, ranked = _pipeline(results, snapshots)
    signals, quantities = ([], {})
    open_positions = []
    if getattr(args, "open_positions", None):
        op = pd.read_csv(args.open_positions)
        open_positions = op.to_dict("records")  # symbol,quantity,entry,stop_loss
    swing_notes, last_bar = {}, None
    if levels:
        signals, quantities = _signals_from_levels(levels, ranked, profile,
                                                   open_positions=open_positions)
    else:
        signals, quantities, swing_notes, last_bar = _signals_from_bars(
            ranked, profile, ROOT / "data/market/market_data.db",
            open_positions=open_positions)
    stale = report_mod.stale_data_warning(
        last_bar, args.date,
        max_age_days=int(profile.get("data_quality", {}).get("stale_max_age_days", 1)))
    md = report_mod.generate_report(args.date, ranked, scanners, signals,
                                    {"quantities": quantities,
                                     "discovery_source": str(args.results),
                                     "discovery_timestamp": args.date,
                                     "stale_warning": stale,
                                     "swing_notes": swing_notes},
                                    draft=args.draft)
    out = ROOT / f"reports/{args.date}-premarket.md"
    out.write_text(md)
    if signals:
        append_predictions(ROOT / "logs/predictions.csv", [{
            "run_date": args.date, "symbol": s.symbol, "classification": s.classification,
            "direction": s.direction, "setup": s.setup, "entry": s.entry_zone,
            "stop_loss": s.stop_loss, "target1": s.target1, "target2": s.target2,
            "risk_reward": s.risk_reward, "confidence": s.confidence,
            "setup_score": s.setup_score, "strategy": "scanner-consensus",
        } for s in signals])
        # Paper-trade log (Phase 3): automatic, idempotent by trade_key.
        _scan = {r["symbol"]: r.get("scanners", "")
                 for _, r in ranked.iterrows()}
        append_paper_trades(ROOT / "logs/paper_trades.csv", [{
            "signal_date": args.date, "symbol": s.symbol,
            "scanner_ids": _scan.get(s.symbol, ""), "regime": "unknown",
            "classification": s.classification, "strategy": "swing",
            "entry": float(s.entry_zone), "stop_loss": s.stop_loss,
            "target1": s.target1, "target2": s.target2,
            "quantity": quantities.get(s.symbol, 0),
        } for s in signals
            if "BUY SETUP" in s.classification or "SELL SETUP" in s.classification
            if quantities.get(s.symbol, 0) > 0], profile)
    print(f"report -> {out} ({len(ranked)} symbols, {len(signals)} conditional setups)")
    return 0

def cmd_performance(_args) -> int:
    import json
    print(json.dumps(performance_report(ROOT / "logs/predictions.csv"), indent=2, default=str))
    return 0

def cmd_instruments(args) -> int:
    import datetime as dt, json
    as_of = dt.date.fromisoformat(args.as_of) if args.as_of else dt.date.today()
    listings = []
    if args.nse:
        listings += inst_mod.parse_nse_equity(args.nse)
    if args.bse:
        listings += inst_mod.parse_bse_securities(args.bse)
    if not listings:
        print("no listings: pass --nse and/or --bse file"); return 2
    master = inst_mod.build_master(listings, as_of=as_of)
    out = pathlib.Path(args.out) if args.out else \
        ROOT / f"data/instruments/instrument_master_{as_of.isoformat()}.csv"
    inst_mod.export_master_csv(master, out)
    summary = inst_mod.master_summary(master)
    if args.db:
        con = inst_mod.connect_instruments(pathlib.Path(args.db))
        summary["snapshot"] = inst_mod.apply_snapshot(
            con, listings, as_of, source=",".join(
                x for x in ["NSE" if args.nse else "", "BSE" if args.bse else ""] if x))
    print(json.dumps(summary, indent=2))
    print(f"master -> {out}")
    return 0

def cmd_eod_ingest(args) -> int:
    import datetime as dt, json
    db = pathlib.Path(args.db) if args.db else ROOT / "data/market/market_data.db"
    raw_dir = pathlib.Path(args.raw_dir) if args.raw_dir else ROOT / "data/raw"
    con = mstore.connect_market(db)
    provider_cls = {"NSE": eod_mod.NseEodProvider,
                    "BSE": eod_mod.BseEodProvider}[args.exchange]
    master_isins = None
    if args.master:
        master_isins = set(pd.read_csv(args.master, dtype=str)["isin"])
    retrieved = (dt.datetime.fromisoformat(args.retrieved_at)
                 if args.retrieved_at else None)
    summary = provider_cls(con=con, raw_dir=raw_dir).ingest_eod_file(
        args.file, source_url=args.source_url or "",
        retrieved_at=retrieved, master_isins=master_isins)
    print(json.dumps({k: v for k, v in summary.items()
                      if not k.startswith("_")}, indent=2, default=str))
    return 0

def cmd_eod_coverage(args) -> int:
    import json
    db = pathlib.Path(args.db) if args.db else ROOT / "data/market/market_data.db"
    con = mstore.connect_market(db)
    print(json.dumps({"coverage": mstore.coverage(con),
                      "runs": [dict(r) for r in con.execute(
                          "SELECT exchange,dataset,status,rows_seen,"
                          "rows_stored,rows_quarantined,detail,source_url "
                          "FROM data_ingestion_runs ORDER BY started_at")]},
                     indent=2, default=str))
    return 0

def cmd_eod_record_failure(args) -> int:
    db = pathlib.Path(args.db) if args.db else ROOT / "data/market/market_data.db"
    con = mstore.connect_market(db)
    run_id = mstore.log_failed_run(
        con, source=args.source, exchange=args.exchange,
        dataset=args.dataset, detail=args.detail,
        source_url=args.source_url or "", status=args.status)
    print(f"recorded {args.status} run {run_id}")
    return 0

def cmd_analytics_shadow(args) -> int:
    import datetime as dt, json
    from .analytics import snapshot as snap_mod
    as_of = dt.date.fromisoformat(args.as_of)
    db = pathlib.Path(args.db) if args.db else ROOT / "data/market/market_data.db"
    con = snap_mod.connect_analytics(db)
    bars = snap_mod.load_bars(con, as_of=as_of, exchange="BSE", eligible_only=True)
    snapshot = snap_mod.build_snapshot(as_of=as_of, bars=bars)
    run_id = snap_mod.persist_snapshot(con, snapshot)
    out = pathlib.Path(args.out) if args.out else \
        ROOT / "reports/phase3/daily-market-intelligence.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(snap_mod.render_report(snapshot))
    print(json.dumps({"run_id": run_id, "report": str(out),
                      "regime": snapshot["regime"]["regime"],
                      "confidence": snapshot["regime"]["confidence"],
                      "coverage": snapshot["coverage"],
                      "sector_status": snapshot["sector_rotation"]["status"],
                      "rs_top5": [x["symbol"] for x in
                                  snapshot["relative_strength"]["top30"][:5]]},
                     indent=2, default=str))
    return 0

def cmd_backtest_swing(args) -> int:
    """Phase 3 proof: same-code swing backtest over stored BSE bars."""
    import datetime as dt, json, sqlite3
    from .backtest import run_swing_backtest
    profile = load_profile()
    db = pathlib.Path(args.db) if args.db else ROOT / "data/market/market_data.db"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    # Eligible-universe prefilter (point-in-time gates still applied in
    # the backtest): equity-like series, enough history, ever-liquid.
    bars = pd.read_sql(
        "SELECT symbol, trading_date, open, high, low, close, volume "
        "FROM ohlcv_bars WHERE exchange='BSE' AND symbol IS NOT NULL "
        "AND symbol != '' AND close >= 50 "
        "AND series IN ('A','B','T','X','XT','M','MT','Z','MS') "
        "ORDER BY symbol, trading_date", con)  # equity groups; excl debt/ETF/govt
    con.close()
    by_symbol = {}
    for sym, g in bars.groupby("symbol"):
        if len(g) < 120:
            continue
        if g["volume"].rolling(20).mean().max() < 100000:
            continue
        by_symbol[str(sym)] = g.reset_index(drop=True)
    capital = float(profile["capital_inr"]["default"])
    res = run_swing_backtest(by_symbol, profile, capital=capital,
                             test_start=args.test_start)
    out = {k: res[k] for k in ("overall", "train", "test", "test_start",
                               "benchmark", "excluded_ca_suspect_trades",
                               "pending_unfilled_at_end", "notes")}
    out["universe_symbols"] = len(by_symbol)
    out["capital_inr"] = capital
    if args.trades_out and len(res["trades"]):
        res["trades"].to_csv(args.trades_out, index=False)
        out["trades_out"] = args.trades_out
    print(json.dumps(out, indent=2, default=str))
    return 0

def cmd_backtest_adjusted(args) -> int:
    """Phase C: adjusted stock history vs actual adjusted NIFTY 50 (^NSEI)."""
    import json
    from .backtest import run_adjusted_swing_backtest
    stocks = pd.read_csv(args.bars)
    if "symbol" not in stocks.columns:
        raise ValueError("--bars CSV requires a symbol column")
    by_symbol = {str(sym): group.drop(columns=["symbol"]).reset_index(drop=True)
                 for sym, group in stocks.groupby("symbol")}
    benchmark = pd.read_csv(args.benchmark)
    if "symbol" not in benchmark.columns:
        raise ValueError("--benchmark CSV requires a symbol column identifying ^NSEI")
    symbols = set(benchmark["symbol"].dropna().astype(str))
    if symbols != {"^NSEI"}:
        raise ValueError(f"--benchmark CSV must contain only ^NSEI, found {sorted(symbols)}")
    benchmark = benchmark.drop(columns=["symbol"])
    profile = load_profile()
    capital = float(args.capital if args.capital is not None
                    else profile["capital_inr"]["default"])
    result = run_adjusted_swing_backtest(
        by_symbol, benchmark, profile, capital=capital,
        test_start=args.test_start)
    out = {k: result[k] for k in (
        "strategy", "benchmark", "test_start", "excluded_ca_suspect_trades",
        "pending_unfilled_at_end", "notes")}
    out["universe_symbols"] = len(by_symbol)
    out["capital_inr"] = capital
    if args.trades_out:
        result["trades"].to_csv(args.trades_out, index=False)
        out["trades_out"] = args.trades_out
        out["trade_rows"] = len(result["trades"])
    print(json.dumps(out, indent=2, default=str))
    return 0


def cmd_eod_refresh_bse(args) -> int:
    import datetime as dt, json
    db = pathlib.Path(args.db) if args.db else ROOT / "data/market/market_data.db"
    raw_dir = pathlib.Path(args.raw_dir) if args.raw_dir else ROOT / "data/raw"
    target = dt.date.fromisoformat(args.target) if args.target else dt.date.today()
    con = mstore.connect_market(db)
    summary = eod_mod.refresh_bse_eod(con, raw_dir=raw_dir, target_date=target)
    print(json.dumps(summary, indent=2, default=str))
    return 0 if summary["status"] in ("OK", "UP_TO_DATE") else 1

def cmd_paper_performance(_args) -> int:
    import json
    print(json.dumps(paper_performance(ROOT / "logs/paper_trades.csv"),
                     indent=2, default=str))
    return 0

def _read_intraday_csv(path):
    """CSV ts,open,high,low,close,volume (IST) -> list[india.Bar]."""
    import datetime as dt
    from .india import IST, Bar
    df = pd.read_csv(path)
    bars = []
    for _, r in df.iterrows():
        ts = dt.datetime.fromisoformat(str(r["ts"]))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=IST)
        bars.append(Bar(ts=ts, open=float(r["open"]), high=float(r["high"]),
                        low=float(r["low"]), close=float(r["close"]),
                        volume=float(r.get("volume") or 0)))
    return bars

def cmd_daytrade_orb(args) -> int:
    import datetime as dt, json
    from .daytrade import orb_timer
    from .india import now_ist
    now = dt.datetime.fromisoformat(args.now) if args.now else now_ist()
    out = orb_timer(args.symbol, _read_intraday_csv(args.bars), now=now,
                    profile=load_profile())
    print(json.dumps(out, indent=2, default=str))
    return 0

def cmd_daytrade_replay(args) -> int:
    import json
    from .daytrade import time_machine
    out = time_machine(args.symbol, _read_intraday_csv(args.bars),
                       profile=load_profile())
    print(json.dumps(out, indent=2, default=str))
    return 0

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="stock_intel")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sample")
    for name in ("ingest-export", "ingest-paste"):
        q = sub.add_parser(name)
        q.add_argument("--file", required=True)
        q.add_argument("--date", required=True)
        if name == "ingest-export":
            q.add_argument("--scanner", required=True)
    q = sub.add_parser("report")
    q.add_argument("--date", required=True)
    q.add_argument("--results", required=True)
    q.add_argument("--levels")
    q.add_argument("--open-positions",
                   help="CSV symbol,quantity,entry,stop_loss of existing open "
                        "positions; counted against portfolio caps")
    q.add_argument("--draft", action="store_true")
    q.add_argument("--yfinance", action="store_true",
                   help="opt-in Phase A tier3 unofficial delayed fetch "
                        "(benchmark + discovered symbols); default off "
                        "unless profile yfinance.enabled")
    sub.add_parser("performance")
    q = sub.add_parser("instruments")
    q.add_argument("--nse"); q.add_argument("--bse")
    q.add_argument("--as-of"); q.add_argument("--out"); q.add_argument("--db")
    q = sub.add_parser("eod-ingest")
    q.add_argument("--exchange", required=True, choices=["NSE", "BSE"])
    q.add_argument("--file", required=True); q.add_argument("--source-url")
    q.add_argument("--db"); q.add_argument("--raw-dir"); q.add_argument("--master")
    q.add_argument("--retrieved-at")
    q = sub.add_parser("eod-coverage"); q.add_argument("--db")
    q = sub.add_parser("eod-record-failure")
    q.add_argument("--exchange", required=True); q.add_argument("--source", required=True)
    q.add_argument("--dataset", required=True); q.add_argument("--detail", required=True)
    q.add_argument("--source-url"); q.add_argument("--db")
    q.add_argument("--status", default="FAILED",
                   choices=["FAILED", "BLOCKED", "PARTIAL"])
    q = sub.add_parser("backtest-swing")
    q.add_argument("--db"); q.add_argument("--test-start")
    q.add_argument("--trades-out")
    q = sub.add_parser("backtest-adjusted")
    q.add_argument("--bars", required=True,
                   help="CSV symbol,trading_date,open,high,low,close,volume,adjustment_status,source")
    q.add_argument("--benchmark", required=True,
                   help="CSV for adjusted ^NSEI: trading_date,OHLCV,adjustment_status,source")
    q.add_argument("--test-start")
    q.add_argument("--capital", type=float)
    q.add_argument("--trades-out")
    q = sub.add_parser("eod-refresh-bse")
    q.add_argument("--target"); q.add_argument("--db"); q.add_argument("--raw-dir")
    sub.add_parser("paper-performance")
    for name in ("daytrade-orb", "daytrade-replay"):
        q = sub.add_parser(name)
        q.add_argument("--symbol", required=True)
        q.add_argument("--bars", required=True,
                       help="CSV ts,open,high,low,close,volume (IST 5m)")
        if name == "daytrade-orb":
            q.add_argument("--now", help="ISO IST datetime; default now")
    q = sub.add_parser("analytics-shadow")
    q.add_argument("--as-of", required=True); q.add_argument("--db")
    q.add_argument("--out")
    args = p.parse_args(argv)
    return {"sample": cmd_sample, "ingest-export": cmd_ingest,
            "ingest-paste": cmd_ingest, "report": cmd_report,
            "performance": cmd_performance, "instruments": cmd_instruments,
            "eod-ingest": cmd_eod_ingest, "eod-coverage": cmd_eod_coverage,
            "eod-record-failure": cmd_eod_record_failure,
            "analytics-shadow": cmd_analytics_shadow,
            "backtest-swing": cmd_backtest_swing,
            "backtest-adjusted": cmd_backtest_adjusted,
            "eod-refresh-bse": cmd_eod_refresh_bse,
            "paper-performance": cmd_paper_performance,
            "daytrade-orb": cmd_daytrade_orb,
            "daytrade-replay": cmd_daytrade_replay}[args.cmd](args)

if __name__ == "__main__":
    sys.exit(main())
