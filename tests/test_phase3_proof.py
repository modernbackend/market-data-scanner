"""Phase 3 proof: same-code swing backtest, delivery charges, paper
log, BSE EOD refresh. Synthetic symbols only."""
import datetime as dt, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import pandas as pd
from stock_intel import backtest, tracking, eod, market_store
from stock_intel.config import load_profile
from stock_intel.market_data import ProviderUnavailable
from stock_intel.signals import swing_levels

PROFILE = load_profile()

def setup_bars(n=90):
    rows = []
    for i in range(n):
        c = 100 + 0.35 * i + (2.0 if i % 4 == 0 else -1.2 if i % 4 == 2 else 0)
        rows.append({"open": c - .3, "high": c + .7, "low": c - .7,
                     "close": c, "volume": 300000})
    rows[-1]["volume"] = 600000
    return pd.DataFrame(rows)

def dated(df, start="2026-01-01"):
    df = df.copy()
    df["trading_date"] = pd.bdate_range(start, periods=len(df)).strftime("%Y-%m-%d")
    return df

def test_01_delivery_charges_itemised():
    ch = backtest.delivery_charges(100000, 110000, PROFILE)
    assert abs(ch["stt"] - 210.0) < 0.01, ch          # 0.1% buy + 0.1% sell
    assert abs(ch["stamp_duty"] - 15.0) < 0.01, ch    # 0.015% buy only
    assert ch["exchange_txn"] > 0 and ch["sebi"] > 0
    assert ch["gst"] > 0 and ch["dp_charge"] > 0 and ch["brokerage"] >= 0
    assert abs(ch["total"] - sum(v for k, v in ch.items() if k != "total")) < 0.02

def test_02_swing_backtest_partial_trail_no_lookahead():
    base = setup_bars()
    lv = swing_levels(base, PROFILE)
    assert lv["ok"], lv
    # Future: trigger crossed, T1 hit, then T2 hit. Entry must be AFTER
    # signal date (no same-day fill from signal bar).
    fut = pd.DataFrame([
        {"open": lv["entry"] - 1, "high": lv["entry"] + 0.5,
         "low": lv["entry"] - 2, "close": lv["entry"], "volume": 400000},
        {"open": lv["entry"], "high": lv["target1"] + 1,
         "low": lv["entry"] - 1, "close": lv["target1"], "volume": 400000},
        {"open": lv["target1"], "high": lv["target2"] + 1,
         "low": lv["target1"] - 1, "close": lv["target2"], "volume": 400000},
    ])
    df = dated(pd.concat([base, fut], ignore_index=True))
    res = backtest.run_swing_backtest({"SYNTH": df}, PROFILE, capital=200000)
    t = res["trades"]
    assert len(t) >= 1, res
    tr = t.iloc[0]
    assert tr["entry_date"] > tr["signal_date"], tr
    assert tr["partial_qty"] > 0 and tr["exit_reason"] == "target2", tr
    assert tr["charges"] > 0 and tr["net_pnl"] < tr["gross_pnl"], tr
    assert res["overall"]["trades"] == len(t)
    assert "benchmark" in res and "train" in res and "test" in res

def test_03_paper_log_dedup_partial_net():
    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / "paper.csv"
        row = {"signal_date": "2026-01-02", "symbol": "SYNTH",
               "scanner_ids": "SC01 SC08", "regime": "sideways",
               "classification": "BUY SETUP", "entry": 100.0,
               "stop_loss": 95.0, "target1": 107.5, "target2": 112.5,
               "quantity": 100, "strategy": "swing"}
        assert tracking.append_paper_trades(path, [row], PROFILE) == 1
        assert tracking.append_paper_trades(path, [row], PROFILE) == 0  # dedup
        key = tracking.paper_trade_key(row)
        pending = tracking.load_paper_trades(path).iloc[0]
        assert pending["status"] == "pending_trigger", pending
        sessions = ["2026-01-05", "2026-01-06", "2026-01-07",
                    "2026-01-08", "2026-01-09", "2026-01-12"]
        assert tracking.confirm_paper_trigger(
            path, key, "2026-01-05", "2026-01-05T10:00:00+05:30",
            100.25, "synthetic_ohlcv_high", sessions)
        opened = tracking.load_paper_trades(path).iloc[0]
        assert opened["status"] == "open", opened
        assert opened["entry_time"] == "2026-01-05T10:00:00+05:30"
        assert opened["entry_price_source"] == "synthetic_ohlcv_high"
        assert float(opened["entry_fill_price"]) == 100.25
        assert opened["time_stop_session"] == "2026-01-26"
        assert tracking.record_paper_exit(path, key, "2026-01-05", 107.5, 50, PROFILE)
        df = tracking.load_paper_trades(path)
        assert df.iloc[0]["status"] == "partial", df
        assert tracking.record_paper_exit(path, key, "2026-01-07", 112.5, 50, PROFILE)
        df = tracking.load_paper_trades(path)
        r = df.iloc[0]
        assert r["status"] == "closed" and float(r["net_pnl"]) > 0, r
        assert float(r["charges"]) > 0 and float(r["net_pnl"]) < float(r["gross_pnl"])
        assert r["scanner_ids"] == "SC01 SC08" and r["regime"] == "sideways"

def test_04_eod_refresh_idempotent_and_failure_untouched():
    with tempfile.TemporaryDirectory() as d:
        db = pathlib.Path(d) / "m.db"; raw = pathlib.Path(d) / "raw"
        con = market_store.connect_market(db)
        calls = []
        class Stub:
            def fetch_eod(self, day, *, raw_dir):
                calls.append(day)
                # simulate stored bar for that date
                con.execute(
                    "INSERT INTO ohlcv_bars VALUES(?,?,?,?,?,?,?,?,?,?,?,?,"
                    "?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("BSE", "ISIN:INE000A01018", "INE000A01018", "SYNTH", "",
                     "A", day.isoformat(), "1d", 10, 11, 9, 10.5, None,
                     "UNADJUSTED", 1000, None, None, None, "bse_bhavcopy_file",
                     "VERIFIED", "", "2026-01-02T00:00:00+00:00", "", "h1"))
                con.commit()
                return {"trading_dates": [day.isoformat()]}
        s1 = eod.refresh_bse_eod(con, raw_dir=raw,
                                 target_date=dt.date(2026, 1, 2), provider=Stub())
        assert s1["status"] == "OK" and len(calls) == 1, s1
        s2 = eod.refresh_bse_eod(con, raw_dir=raw,
                                 target_date=dt.date(2026, 1, 2), provider=Stub())
        assert s2["status"] == "UP_TO_DATE" and len(calls) == 1, s2
        class Fail:
            def fetch_eod(self, day, *, raw_dir):
                raise ProviderUnavailable("HTTP 403 from official BSE file")
        s3 = eod.refresh_bse_eod(con, raw_dir=raw,
                                 target_date=dt.date(2026, 1, 5), provider=Fail())
        assert s3["status"] == "FAILED" and "WARNING" in s3["warning"], s3
        n = con.execute("SELECT COUNT(*) FROM ohlcv_bars").fetchone()[0]
        assert n == 1  # failure left data untouched

if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("4/4 PASS")


def test_05_pending_trigger_expires_after_fifth_session():
    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / "paper.csv"
        row = {"signal_date": "2026-01-02", "symbol": "SYNTH",
               "classification": "BUY SETUP", "entry": 100.0,
               "quantity": 10, "strategy": "swing"}
        tracking.append_paper_trades(path, [row], PROFILE)
        sessions = ["2026-01-05", "2026-01-06", "2026-01-07",
                    "2026-01-08", "2026-01-09", "2026-01-12"]
        assert tracking.expire_pending_paper_trades(
            path, "2026-01-09", sessions) == 1
        record = tracking.load_paper_trades(path).iloc[0]
        assert record["status"] == "expired"
        assert record["expiry_session"] == "2026-01-09"
        assert tracking.expire_pending_paper_trades(
            path, "2026-01-12", sessions) == 0


def test_06_exit_refused_before_trigger_confirmation():
    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / "paper.csv"
        row = {"signal_date": "2026-01-02", "symbol": "SYNTH",
               "classification": "BUY SETUP", "entry": 100.0,
               "quantity": 10, "strategy": "swing"}
        tracking.append_paper_trades(path, [row], PROFILE)
        key = tracking.paper_trade_key(row)
        assert not tracking.record_paper_exit(
            path, key, "2026-01-05", 105.0, 10, PROFILE)
        record = tracking.load_paper_trades(path).iloc[0]
        assert record["status"] == "pending_trigger"
        assert record["exits_json"] == "[]"


def test_07_paper_performance_separates_pending_and_open():
    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / "paper.csv"
        rows = [
            {"signal_date": "2026-01-02", "symbol": "SYNTH1",
             "classification": "BUY SETUP", "entry": 100.0,
             "quantity": 10, "strategy": "swing"},
            {"signal_date": "2026-01-02", "symbol": "SYNTH2",
             "classification": "BUY SETUP", "entry": 200.0,
             "quantity": 10, "strategy": "swing"},
        ]
        tracking.append_paper_trades(path, rows, PROFILE)
        df = tracking.load_paper_trades(path)
        key = df.iloc[1]["trade_key"]
        sessions = ["2026-01-05", "2026-01-06", "2026-01-07",
                    "2026-01-08", "2026-01-09"]
        assert tracking.confirm_paper_trigger(
            path, key, "2026-01-05", "2026-01-05T10:00:00+05:30",
            200.5, "synthetic_ohlcv_high", sessions)
        perf = tracking.paper_performance(path)
        assert perf["pending_trigger"] == 1, perf
        assert perf["open"] == 1 and perf["trades"] == 2, perf
