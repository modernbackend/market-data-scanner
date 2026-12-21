"""Phase 3.1 India-native modules tests (runnable without pytest):
PYTHONPATH=src python3 tests/test_phase31_modules.py

Synthetic fixtures, clearly labelled. Covers scanner patterns, entry
wick-vs-close + stale rejection, exit planner R:R/tick, Monte Carlo seed
reproducibility + EV/CI, risk manager both profiles, INR sizing caps,
alerts dedup/calendar, news dedup/classification, fundamentals
missing-data, corporate-action adjustment + discontinuity, and security
(no order-payload / credential fields in any output).
"""
import datetime as dt
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from stock_intel import corporate_actions as CA
from stock_intel.alerts import AlertRule, evaluate_alerts
from stock_intel.backtesting_v2 import (historical_replay, monte_carlo,
                                        paper_outcomes, walk_forward)
from stock_intel.fundamentals import ReportedFinancials, compute_metrics
from stock_intel.india import (IST, Bar, IndianCostModel, MarketCalendar,
                               tick_round)
from stock_intel.news import Catalyst, classify_catalyst, dedupe_catalysts, \
    load_manual_file
from stock_intel.risk_v2 import (OpenPosition, ProposedTrade, evaluate_trade,
                                 plan_exit, size_position, sizing_scenarios)
from stock_intel.strategies.entry import evaluate_entry, opening_range
from stock_intel.strategies.scanner import dedupe_candidates, scan_symbol

FRI = dt.date(2026, 12, 18)
MON = dt.date(2026, 12, 21)


def daily_bars(closes, volumes=None, end=FRI, spread=1.0):
    days, d = [], end
    while len(days) < len(closes):
        if d.weekday() < 5:
            days.append(d)
        d -= dt.timedelta(days=1)
    days.reverse()
    volumes = volumes or [200_000] * len(closes)
    return [Bar(ts=day, open=c, high=c + spread, low=c - spread, close=c,
                volume=v) for day, c, v in zip(days, closes, volumes)]


def intraday_bars(day, specs):
    """specs: (hh, mm, open, high, low, close, volume[, completed])"""
    out = []
    for s in specs:
        hh, mm, o, h, lo, c, v = s[:7]
        out.append(Bar(ts=dt.datetime(day.year, day.month, day.day, hh, mm,
                                      tzinfo=IST),
                       open=o, high=h, low=lo, close=c, volume=v,
                       completed=s[7] if len(s) > 7 else True))
    return out


def patterns(cands):
    return {c.pattern: c for c in cands}


# --- India foundations -------------------------------------------------------

def test_calendar_tick_costs():
    cal = MarketCalendar()
    assert not cal.is_trading_day(dt.date(2026, 12, 25))   # known holiday
    assert not cal.is_trading_day(dt.date(2026, 12, 26))   # Saturday
    assert cal.is_trading_day(MON)
    assert cal.next_trading_day(dt.date(2026, 12, 24)) == dt.date(2026, 12, 28)
    assert tick_round(100.03) == 100.05
    assert tick_round(100.03, mode="down") == 100.0
    assert tick_round(100.01, mode="up") == 100.05
    assert tick_round(100.13, tick=0.10) == 100.1
    delivery = IndianCostModel(segment="delivery").breakdown(100, 100, 110)
    intraday = IndianCostModel(segment="intraday").breakdown(100, 100, 110)
    parts = sum(v for k, v in delivery.items() if k.endswith("_inr")
                and k != "total_inr")
    assert abs(parts - delivery["total_inr"]) < 0.05, delivery
    assert intraday["stt_inr"] < delivery["stt_inr"]
    assert delivery["gst_inr"] > 0 and delivery["stamp_duty_inr"] > 0


# --- Scanner -----------------------------------------------------------------

def test_scanner_breakout_and_wick_and_liquidity():
    closes = [100.0] * 59 + [110.0]
    vols = [200_000] * 59 + [400_000]
    c = patterns(scan_symbol("AAA", daily_bars(closes, vols)))
    assert c["breakout_20d"].status == "CANDIDATE", c["breakout_20d"]
    assert c["breakout_20d"].style == "swing"
    # wick above prior high, close below it -> WAIT, never CANDIDATE
    bars = daily_bars([100.0] * 60, vols)
    bars[-1] = Bar(ts=bars[-1].ts, open=100, high=105, low=99, close=100.5,
                   volume=400_000)
    c = patterns(scan_symbol("AAA", bars))
    assert c["breakout_20d"].status == "WAIT"
    assert "wick" in c["breakout_20d"].evidence[0]
    # illiquid -> REJECT with reasons, visible not dropped
    c = patterns(scan_symbol("AAA", daily_bars(closes, [1_000] * 60)))
    assert c["breakout_20d"].status == "REJECT"
    assert any("liquidity gate" in e for e in c["breakout_20d"].evidence)
    # adverse regime downgrades CANDIDATE -> WAIT
    c = patterns(scan_symbol("AAA", daily_bars(closes, vols),
                             regime="BEARISH"))
    assert c["breakout_20d"].status == "WAIT"
    assert any("regime" in e for e in c["breakout_20d"].evidence)


def test_scanner_bull_flag_ma_reclaim_oversold():
    closes = [100.0] * 51 + [100, 103, 106, 109, 112] + [112, 111.5, 112.5, 114]
    vols = [200_000] * 59 + [400_000]
    bars = daily_bars(closes, vols, spread=0.5)
    c = patterns(scan_symbol("AAA", bars))
    assert c["bull_flag"].status == "CANDIDATE", c.get("bull_flag")

    closes = [120 - 0.33 * i for i in range(59)] + [108.0]
    c = patterns(scan_symbol("AAA", daily_bars(closes, vols)))
    assert "ma_reclaim" in c, list(c)

    closes = [140 - i for i in range(59)] + [83.0]  # relentless fall, bounce
    bars = daily_bars(closes, vols, spread=0.5)
    c = patterns(scan_symbol("AAA", bars))
    assert c["oversold_bounce"].status == "WAIT", c.get("oversold_bounce")
    assert c["oversold_bounce"].metrics["rsi_min_5d"] < 30


def test_scanner_orb_and_dedup():
    daily = daily_bars([100.0] * 60)
    intra = intraday_bars(MON, [
        (9, 15, 100, 102, 99, 101, 100_000),
        (9, 20, 101, 102, 100, 101.5, 100_000),
        (9, 25, 101.5, 102, 101, 101.8, 100_000),
        (9, 30, 102, 103.5, 101.9, 103, 250_000)])
    c = patterns(scan_symbol("AAA", daily, intra))
    assert c["orb_breakout"].status == "CANDIDATE", c.get("orb_breakout")
    assert c["orb_breakout"].style == "intraday"
    dup = dedupe_candidates([c["orb_breakout"], c["orb_breakout"]])
    assert len(dup) == 1


# --- Entry -------------------------------------------------------------------

def _entry_bars(last_close=101.0, last_high=101.5, last_vol=200_000,
                completed=True):
    return intraday_bars(MON, [
        (9, 45, 99, 100, 98.5, 99.5, 100_000),
        (9, 50, 99.5, 100, 99, 99.8, 100_000),
        (9, 55, 99.8, last_high, 99.5, last_close, last_vol, completed)])


def test_entry_confirmation_wick_stale_expiry_windows():
    now = dt.datetime(2026, 12, 21, 10, 2, tzinfo=IST)
    a = evaluate_entry("AAA", _entry_bars(), 100.0, now=now)
    assert a.status == "CONFIRMED", a
    a = evaluate_entry("AAA", _entry_bars(last_close=99.5, last_high=102),
                       100.0, now=now)
    assert a.status == "WAIT" and "wick" in a.reasons[0]
    a = evaluate_entry("AAA", _entry_bars(last_vol=110_000), 100.0, now=now)
    assert a.status == "WAIT" and "volume" in a.reasons[0]
    # still-forming candle above level does not confirm
    a = evaluate_entry("AAA", _entry_bars(completed=False), 100.0, now=now)
    assert a.status in ("WAIT", "STALE") and a.status != "CONFIRMED"
    a = evaluate_entry("AAA", _entry_bars(), 100.0,
                       now=dt.datetime(2026, 12, 21, 11, 0, tzinfo=IST))
    assert a.status == "STALE"
    a = evaluate_entry("AAA", _entry_bars(), 100.0, now=now,
                       setup_expires_at=dt.datetime(2026, 12, 21, 9, 59,
                                                    tzinfo=IST))
    assert a.status == "EXPIRED"
    a = evaluate_entry("AAA", _entry_bars(), 100.0,
                       now=dt.datetime(2026, 12, 25, 10, 2, tzinfo=IST))
    assert a.status == "REJECT"          # 25 Dec 2026: market closed
    late = intraday_bars(MON, [(15, 0, 100, 101.5, 99.5, 101, 200_000)])
    a = evaluate_entry("AAA", late, 100.0,
                       now=dt.datetime(2026, 12, 21, 15, 6, tzinfo=IST),
                       volume_baseline=100_000)
    assert a.status == "WAIT" and "no-entry" in a.reasons[0]
    orr = opening_range(_entry_bars(), minutes=15)
    assert orr["high"] == 101.5


# --- Exit planner ------------------------------------------------------------

def test_exit_planner_rr_tick_flatby_gap():
    plan = plan_exit(100.0, style="intraday", structural_stop=95.03,
                     atr=4.0, atr_mult=1.5, opening_range_low=96.0,
                     target_levels=[106.0, 108.0])
    assert plan.stop_loss == 96.0 and plan.stop_basis == "opening_range"
    assert plan.stop_candidates["structural"] == 95.0   # tick-rounded down
    assert plan.risk_per_share == 4.0
    t1, t2 = plan.targets
    assert t1["rr"] == 1.5 and t1["meets_1_5r"] and not t1["meets_2r"]
    assert t2["rr"] == 2.0 and t2["meets_2r"]
    assert plan.flat_by_ist == "15:15"
    assert any("Gap risk" in d for d in plan.disclosures)
    swing = plan_exit(100.0, style="swing", structural_stop=95.0)
    assert swing.flat_by_ist is None
    assert [t["rr"] for t in swing.targets] == [1.5, 2.0, 3.0]


# --- Scenario simulator ------------------------------------------------------

def test_monte_carlo_seed_ev_ci():
    kw = dict(win_rate=0.5, avg_win_r=2.0, avg_loss_r=1.0,
              n_trades_per_run=50, n_runs=200, win_r_sd=0.5, loss_r_sd=0.2)
    a, b = monte_carlo(seed=7, **kw), monte_carlo(seed=7, **kw)
    assert a == b                                   # reproducible
    assert a != monte_carlo(seed=8, **kw)
    assert a["label"] == "SIMULATION_NOT_PREDICTION"
    assert a["kind"] == "SYNTHETIC_MONTE_CARLO"
    assert a["analytic_ev_r_per_trade"] == 0.5
    assert abs(a["simulated_ev_r_per_trade"] - 0.5) < 0.15
    gapped = monte_carlo(win_rate=0.5, avg_win_r=2.0, avg_loss_r=1.0,
                         gap_prob=0.2, gap_extra_loss_r=1.0, seed=7,
                         n_runs=50)
    assert gapped["analytic_ev_r_per_trade"] < 0.5
    paper = paper_outcomes([2, -1, 2, -1, 0.5] * 10, seed=3)
    assert paper["kind"] == "PAPER" and paper["n"] == 50
    assert paper["ci95_ev_r"][0] < paper["ev_r"] < paper["ci95_ev_r"][1]
    small = paper_outcomes([2, -1])
    assert "SMALL SAMPLE" in small["sample_disclosure"]


def _replay_bars(specs, end=FRI):
    return daily_bars([s[3] for s in specs], end=end, spread=0) \
        if False else [Bar(ts=d, open=o, high=h, low=lo, close=c,
                           volume=200_000)
                       for d, (o, h, lo, c) in
                       zip([b.ts for b in daily_bars([1] * len(specs),
                                                     end=end)], specs)]


def test_historical_replay_outcomes_regimes_walkforward():
    target = _replay_bars([(100, 101, 99, 100), (102, 111, 101, 110)])
    stop = _replay_bars([(100, 101, 99, 100), (99, 100, 94, 95)])
    neither = _replay_bars([(100, 101, 99, 100), (101, 102, 100, 101.5)])
    gap = _replay_bars([(100, 101, 99, 100), (90, 91, 89, 90)])
    bars = {"TGT": target, "STP": stop, "NEI": neither, "GAP": gap}
    occ = [{"symbol": s, "entry_index": 0, "stop": 95, "target": 110,
            "regime": "BULLISH" if s in ("TGT", "NEI") else "BEARISH"}
           for s in bars]
    r = historical_replay(bars, occ, max_hold_bars=5)
    assert r["label"] == "SIMULATION_NOT_PREDICTION"
    assert r["kind"] == "HISTORICAL_REPLAY"
    assert r["outcomes"] == {"TARGET_FIRST": 1, "STOP_FIRST": 1,
                             "NEITHER_TIME_EXIT": 1, "STOP_FIRST_GAP": 1}, r
    by_sym = {t["symbol"]: t for t in r["trades"]}
    assert 1.5 < by_sym["TGT"]["r"] < 2.0        # 2R gross minus costs
    assert by_sym["GAP"]["r"] < -2.0              # gap through stop
    assert set(r["by_regime"]) == {"BULLISH", "BEARISH"}
    assert r["overall"]["n"] == 4
    wf = walk_forward(bars, occ, oos_start_date="2026-12-18",
                      max_hold_bars=5)
    assert wf["kind"] == "WALK_FORWARD" and "out_of_sample" in wf


# --- Risk manager + sizer ----------------------------------------------------

def test_risk_manager_both_profiles():
    big = ProposedTrade("AAA", sector="IT", value_inr=40_000,
                        risk_inr=1_600, avg_daily_turnover_inr=10_000_000,
                        price_band_pct=20)
    d = evaluate_trade(big, [], capital_inr=200_000)          # v1 default
    assert d.profile == "v1" and not d.allowed                # 0.8% > 0.75%
    ok = ProposedTrade("AAA", sector="IT", value_inr=40_000, risk_inr=1_400,
                       avg_daily_turnover_inr=10_000_000, price_band_pct=20)
    d = evaluate_trade(ok, [], capital_inr=200_000)
    assert d.allowed, d.checks
    daily = {c["name"]: c for c in d.checks}["daily_loss"]
    assert daily["status"] == "NOT_CONFIGURED"     # v1 has no daily limit
    # concurrency: 4 open passes v1 (max 5), fails v2 (max 4)
    open4 = [OpenPosition(f"S{i}", "Bank", 20_000, 1_000) for i in range(4)]
    assert evaluate_trade(ok, open4, capital_inr=200_000).allowed
    d2 = evaluate_trade(ok, open4, capital_inr=200_000,
                        profile="v2_pending_approval")
    assert not d2.allowed and d2.profile_status.startswith("PENDING")
    # v2 daily loss limit 1.5%
    d2 = evaluate_trade(ok, [], capital_inr=200_000,
                        realised_pnl_today_inr=-4_000,
                        profile="v2_pending_approval")
    assert not d2.allowed
    # v2 sector cap, duplicate, circuit, liquidity, correlation
    sector_open = [OpenPosition("BBB", "IT", 50_000, 1_000)]
    d2 = evaluate_trade(ok, sector_open, capital_inr=200_000,
                        profile="v2_pending_approval")
    assert {c["name"]: c["status"] for c in d2.checks}[
        "sector_concentration"] == "FAIL"
    dup = evaluate_trade(ok, [OpenPosition("AAA", "IT", 10_000, 500)],
                         capital_inr=200_000)
    assert not dup.allowed
    locked = ProposedTrade("AAA", value_inr=10_000, risk_inr=500,
                           circuit_locked=True)
    assert not evaluate_trade(locked, [], capital_inr=200_000).allowed
    series = {"AAA": [0.01, -0.02, 0.03] * 10, "BBB": [0.01, -0.02, 0.03] * 10}
    d = evaluate_trade(ok, sector_open, capital_inr=200_000,
                       return_series=series)
    assert {c["name"]: c["status"] for c in d.checks}[
        "correlation"] == "FAIL"
    d = evaluate_trade(ok, sector_open, capital_inr=200_000)
    assert {c["name"]: c["status"] for c in d.checks}[
        "correlation"] == "UNAVAILABLE"


def test_position_sizer_caps_and_scenarios():
    scenarios = sizing_scenarios(100.0, 95.0)
    assert [s.capital_inr for s in scenarios] == [100_000, 200_000, 300_000]
    assert scenarios[0].quantity < scenarios[1].quantity \
        < scenarios[2].quantity
    assert all(s.risk_pct_of_capital <= 0.76 for s in scenarios)
    tight_stop = size_position(100.0, 99.0, capital_inr=100_000)
    assert tight_stop.capped_by == "exposure_cap"
    assert tight_stop.quantity == 250
    cash = size_position(100.0, 95.0, capital_inr=200_000,
                         available_cash_inr=5_000)
    assert cash.capped_by == "cash_after_reserve" and cash.quantity == 50
    lot = size_position(100.0, 95.0, capital_inr=200_000, lot_size=25)
    assert lot.quantity % 25 == 0
    band = size_position(100.0, 95.0, capital_inr=200_000, price_band_pct=5)
    assert "price_band_haircut" in band.caps
    liq = size_position(100.0, 95.0, capital_inr=300_000,
                        avg_daily_volume=2_000)
    assert liq.capped_by == "liquidity_participation"
    assert scenarios[1].costs_estimate["stt_inr"] > 0


# --- Alerts / news / fundamentals -------------------------------------------

def test_alerts_dedup_cooldown_calendar():
    now = dt.datetime(2026, 12, 21, 10, 0, tzinfo=IST)
    rules = [AlertRule("r1", "AAA", "price_above", level=100),
             AlertRule("r2", "AAA", "data_staleness", stale_after_minutes=15),
             AlertRule("r3", "BBB", "news")]
    quotes = {"AAA": {"price": 101.0,
                      "observed_at": dt.datetime(2026, 12, 21, 9, 30,
                                                 tzinfo=IST)}}
    out = evaluate_alerts(rules, quotes, now=now, news_symbols={"BBB"})
    assert {e["kind"] for e in out["events"]} == \
        {"price_above", "data_staleness", "news"}
    assert all(e["informational_only"] for e in out["events"])
    cooled = evaluate_alerts(rules, quotes, now=now,
                             last_fired={"r1": now - dt.timedelta(minutes=5)},
                             news_symbols={"BBB"})
    assert "price_above" not in {e["kind"] for e in cooled["events"]}
    assert any(s["reason"].startswith("cooldown")
               for s in cooled["suppressed"])
    holiday = evaluate_alerts(rules, quotes,
                              now=dt.datetime(2026, 12, 25, 10, 0, tzinfo=IST))
    assert "price_above" not in {e["kind"] for e in holiday["events"]}
    assert not holiday["trading_day"]
    end = evaluate_alerts([AlertRule("r9", "AAA", "session_end")], {},
                          now=dt.datetime(2026, 12, 21, 15, 20, tzinfo=IST))
    assert end["events"] and end["events"][0]["kind"] == "session_end"


def test_news_classification_dedup_manual_file():
    t = dt.datetime(2026, 12, 21, 9, 0, tzinfo=IST)
    pos = classify_catalyst(Catalyst("Acme Ltd", "Order win worth Rs 500 cr",
                                     "BSE filing", t, symbol="ACME",
                                     source_type="exchange_filing"))
    assert pos.classification == "POSITIVE"
    assert pos.action_label == "INFORMATION_ONLY"
    cond = classify_catalyst(Catalyst(
        "Acme Ltd", "Proposed buyback subject to shareholder approval",
        "BSE filing", t, symbol="ACME", source_type="exchange_filing"))
    assert cond.classification == "CONDITIONAL"
    neg = classify_catalyst(Catalyst("Acme Ltd", "Auditor qualified report; "
                                     "net loss widens", "press", t,
                                     symbol="ACME", source_type="press"))
    assert neg.classification == "NEGATIVE"
    dupe = Catalyst("Acme Ltd", "Order win worth Rs 500 cr", "news site", t,
                    symbol="ACME", source_type="press")
    reworded = Catalyst("Acme Ltd", "Acme bags Rs 500 cr order", "press", t,
                        symbol="ACME", source_type="press")
    kept = dedupe_catalysts([dupe, pos, reworded])
    assert len(kept) == 1 and kept[0].source_type == "exchange_filing"
    with tempfile.TemporaryDirectory() as tmp:
        p = pathlib.Path(tmp) / "filings.json"
        p.write_text(json.dumps([{
            "company": "Acme Ltd", "headline": "Dividend declared",
            "source": "NSE filing", "published_at": t.isoformat(),
            "symbol": "ACME", "source_type": "exchange_filing"}]))
        loaded = load_manual_file(p)
    assert loaded[0].classification == "POSITIVE"


def test_fundamentals_metrics_and_missing():
    full = compute_metrics(ReportedFinancials(
        company="Acme Ltd", period="FY2026", source="annual report filing",
        revenue=1000, revenue_prev=800, ebitda=200, ebit=150, pat=100,
        pat_prev=80, total_debt=300, cash_and_equivalents=100, equity=500,
        capital_employed=750, operating_cash_flow=120, capex=40,
        eps_reported=10, book_value_per_share_reported=50, price_inr=200))
    m = full["metrics"]
    assert m["revenue_growth_pct"]["value"] == 25.0
    assert m["ebitda_margin_pct"]["value"] == 20.0
    assert m["debt_to_equity"]["value"] == 0.6
    assert m["net_debt"]["value"] == 200
    assert m["ocf_to_pat"]["value"] == 1.2
    assert m["free_cash_flow"]["value"] == 80
    assert m["roe_pct"]["value"] == 20.0 and m["roce_pct"]["value"] == 20.0
    assert m["pe_ratio"]["value"] == 20.0 and m["pb_ratio"]["value"] == 4.0
    assert m["eps"]["basis"] == "reported"
    sparse = compute_metrics(ReportedFinancials(
        company="Acme Ltd", period="Q2 FY2027", source="results filing",
        revenue=250, equity=-10))
    m = sparse["metrics"]
    assert m["revenue_growth_pct"]["status"] == "UNAVAILABLE"
    assert m["revenue_growth_pct"]["value"] is None
    assert m["debt_to_equity"]["status"] == "UNAVAILABLE"  # negative equity
    assert m["pe_ratio"]["value"] is None


# --- Corporate actions --------------------------------------------------------

def test_corporate_actions_adjustment_and_discontinuity():
    bars = daily_bars([200.0, 202.0, 101.0, 102.0], end=MON)
    ex = bars[2].day
    rec = CA.record_from_terms(ex_date=ex, action_type="SPLIT",
                               source="exchange filing", split_new=2,
                               split_old=1)
    assert rec.factor == 0.5
    assert CA.bonus_factor(1, 1) == 0.5
    adj = CA.adjust_series(bars, [rec])
    assert adj.adjusted_bars[0].close == 100.0
    assert adj.adjusted_bars[0].volume == bars[0].volume * 2
    assert adj.adjusted_bars[2].close == 101.0      # ex-date bar untouched
    assert adj.raw_bars[0].close == 200.0           # raw preserved
    assert adj.applied_records[0]["source"] == "exchange filing"
    pit = CA.adjust_series(bars, [rec], as_of=bars[1].day)
    assert pit.adjusted_bars[0].close == 200.0      # not yet effective PIT
    flags = CA.detect_discontinuities(bars)
    assert flags and flags[0]["status"] == "SUSPECT_UNEXPLAINED"
    flags = CA.detect_discontinuities(bars, records=[rec])
    assert flags[0]["status"] == "EXPLAINED_BY_RECORD"
    try:
        CA.record_from_terms(ex_date=ex, action_type="RIGHTS",
                             source="filing")
        raise AssertionError("rights without factor must refuse")
    except ValueError:
        pass


# --- Security -----------------------------------------------------------------

FORBIDDEN_KEYS = {"order_type", "order_id", "product", "validity",
                  "exchange_order_id", "api_key", "api_secret", "password",
                  "access_token", "secret", "credential", "credentials",
                  "pin", "totp"}


def _all_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _all_keys(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _all_keys(v)


def test_security_no_order_or_credential_fields():
    outputs = [
        size_position(100.0, 95.0).to_dict(),
        evaluate_trade(ProposedTrade("AAA", value_inr=10_000, risk_inr=500),
                       [], capital_inr=200_000).to_dict(),
        plan_exit(100.0, structural_stop=95.0).to_dict(),
        monte_carlo(win_rate=0.5, avg_win_r=2, avg_loss_r=1, n_runs=5),
        [c.to_dict() for c in scan_symbol(
            "AAA", daily_bars([100.0] * 59 + [110.0],
                              [200_000] * 59 + [400_000]))],
        evaluate_alerts([AlertRule("r", "AAA", "price_above", level=1)],
                        {"AAA": {"price": 2.0, "observed_at":
                                 dt.datetime(2026, 12, 21, 10, 0,
                                             tzinfo=IST)}},
                        now=dt.datetime(2026, 12, 21, 10, 1, tzinfo=IST)),
        classify_catalyst(Catalyst("Acme", "Order win", "filing",
                                   dt.datetime(2026, 12, 21, tzinfo=IST)
                                   )).to_dict(),
        compute_metrics(ReportedFinancials("Acme", "FY2026", "filing")),
    ]
    for out in outputs:
        bad = FORBIDDEN_KEYS & set(_all_keys(out))
        assert not bad, bad
        assert "BUY" not in json.dumps(out, default=str)
    # source scan of the new modules for execution/credential machinery
    src = pathlib.Path(__file__).resolve().parents[1] / "src" / "stock_intel"
    new_files = [src / "india.py", src / "corporate_actions.py"] + \
        [p for pkg in ("strategies", "risk_v2", "backtesting_v2", "news",
                       "alerts", "fundamentals")
         for p in (src / pkg).rglob("*.py")]
    for p in new_files:
        text = p.read_text()
        for needle in ("place_order", "api_key", "password", "access_token",
                       "requests.", "urllib", "socket"):
            assert needle not in text, (p, needle)


if __name__ == "__main__":
    fns = [(n, f) for n, f in sorted(globals().items())
           if n.startswith("test_") and callable(f)]
    for name, fn in fns:
        fn(); print(f"PASS {name}")
    print(f"{len(fns)}/{len(fns)} PASS")
