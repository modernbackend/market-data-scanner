"""Phase B: staged scan, ORB timer, Time Machine replay, Indian costs.
OFFLINE, synthetic symbols/fixtures only, mocked provider."""
import datetime as dt
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from stock_intel.config import load_profile
from stock_intel.daytrade import (DayTradeConfig, orb_timer, staged_scan,
                                  time_machine)
from stock_intel.india import IST, Bar, IndianCostModel
from stock_intel.market_data import ProviderUnavailable

PROFILE = load_profile()
DAY = dt.date(2026, 12, 22)  # Tuesday


def bar(day, hh, mm, o, h, l, c, v=100000, completed=True):
    return Bar(ts=dt.datetime.combine(day, dt.time(hh, mm), IST),
               open=o, high=h, low=l, close=c, volume=v,
               symbol="SYNTH", completed=completed)


def orb_day(day=DAY, breakout=True, vol_mult=3.0):
    bars = [bar(day, 9, 15, 100, 102, 99, 101),
            bar(day, 9, 20, 101, 103, 100, 102),
            bar(day, 9, 25, 102, 103, 101, 102.5)]  # OR 15m: high 103 low 99
    if breakout:
        bars.append(bar(day, 9, 30, 102.5, 105, 102, 104.5,
                        v=int(100000 * vol_mult)))
    else:
        bars.append(bar(day, 9, 30, 102.5, 103.5, 101, 102.8))  # wick only
    return bars


class MockProvider:
    name = "mock"

    def __init__(self, fail=()):
        self.calls = []
        self.fail = set(fail)

    def fetch_intraday(self, *, exchange, symbol, day, interval="5m"):
        self.calls.append(symbol)
        if symbol in self.fail:
            raise ProviderUnavailable("mock down")
        return orb_day(day)


def test_01_staged_scan_top_n_only():
    master = [{"symbol": f"SYN{i}", "exchange": "NSE", "tradable": True,
               "avg_daily_volume": 500000, "last_price": 100 + i}
              for i in range(50)]
    master.append({"symbol": "ILLIQ", "exchange": "NSE", "tradable": True,
                   "avg_daily_volume": 10, "last_price": 100})
    master.append({"symbol": "NOTRAD", "exchange": "NSE", "tradable": False,
                   "avg_daily_volume": 500000, "last_price": 100})
    discovery = [{"symbol": f"SYN{i}", "score": 100 - i} for i in range(20)]
    discovery += [{"symbol": "ILLIQ", "score": 999},
                  {"symbol": "NOTRAD", "score": 998},
                  {"symbol": "GHOST", "score": 997}]
    prov = MockProvider(fail={"SYN1"})
    out = staged_scan(master, discovery, prov, day=DAY, top_n=5,
                      profile=PROFILE)
    assert out["stages"]["master"] == 52
    assert out["stages"]["prefilter_pass"] == 50, out["stages"]
    assert out["stages"]["discovery_matched"] == 20
    assert prov.calls == ["SYN0", "SYN1", "SYN2", "SYN3", "SYN4"], prov.calls
    assert len(out["candidates"]) == 4  # SYN1 provider failure = warning
    assert any("SYN1" in w for w in out["warnings"]), out["warnings"]
    assert out["candidates"][0]["symbol"] == "SYN0"
    assert out["candidates"][0]["bars"]


def test_02_orb_confirmed_and_wick_wait():
    now = dt.datetime.combine(DAY, dt.time(9, 36), IST)
    ok = orb_timer("SYNTH", orb_day(), now=now, profile=PROFILE)
    assert ok["status"] == "CONFIRMED", ok
    assert ok["opening_range"]["high"] == 103
    assert ok["stop_loss"] < ok["entry_reference"] < ok["target"]
    wick = orb_timer("SYNTH", orb_day(breakout=False), now=now,
                     profile=PROFILE)
    assert wick["status"] == "WAIT", wick


def test_03_orb_cutoff_flat_and_volume_optional():
    bars = orb_day()
    late = dt.datetime.combine(DAY, dt.time(14, 45), IST)
    out = orb_timer("SYNTH", bars, now=late, profile=PROFILE)
    assert out["status"] in ("NO_NEW_ENTRY", "STALE"), out
    flat = dt.datetime.combine(DAY, dt.time(15, 20), IST)
    out2 = orb_timer("SYNTH", bars, now=flat, profile=PROFILE)
    assert out2["status"] == "FLAT_BEFORE_CLOSE", out2
    # volume check off: weak-volume breakout still confirms
    cfg = DayTradeConfig(volume_required=False)
    now = dt.datetime.combine(DAY, dt.time(9, 36), IST)
    weak = orb_timer("SYNTH", orb_day(vol_mult=0.5), now=now, config=cfg)
    assert weak["status"] == "CONFIRMED", weak
    strong_req = orb_timer("SYNTH", orb_day(vol_mult=0.5), now=now,
                           profile=PROFILE)
    assert strong_req["status"] == "WAIT", strong_req


def test_04_costs_delivery_vs_intraday_dp():
    d = IndianCostModel.from_profile(PROFILE, segment="delivery")
    i = IndianCostModel.from_profile(PROFILE, segment="intraday")
    bd, bi = d.breakdown(100, 100.0, 110.0), i.breakdown(100, 100.0, 110.0)
    assert bd["dp_charge_inr"] > 0, bd          # delivery sell: DP applies
    assert bi["dp_charge_inr"] == 0, bi         # intraday: no DP
    assert bd["stt_inr"] > bi["stt_inr"]        # 0.1% both vs 0.025% sell
    assert abs(bd["stt_inr"] - 21.0) < 0.01, bd
    assert abs(bi["stt_inr"] - 2.75) < 0.01, bi
    for b in (bd, bi):
        parts = sum(v for k, v in b.items() if k.endswith("_inr")
                    and k != "total_inr")
        assert abs(b["total_inr"] - parts) < 0.05, b
        assert b["slippage_inr"] > 0 and b["gst_inr"] > 0


def _history(days=25, win=True):
    bars, d = [], dt.date(2026, 11, 2)  # Monday
    made = 0
    while made < days:
        if d.weekday() < 5:
            day_bars = orb_day(d)
            # entry next bar after breakout close; then target or stop hit
            if win:
                day_bars.append(bar(d, 9, 35, 104.5, 113, 104, 112))
            else:
                day_bars.append(bar(d, 9, 35, 104.5, 105, 98, 99))
            bars += day_bars
            made += 1
        d += dt.timedelta(days=1)
    return bars


def test_05_time_machine_odds_and_small_sample():
    out = time_machine("SYNTH", _history(25, win=True), profile=PROFILE)
    assert out["sample_size"] == 25, out
    assert out["odds_win_pct"] > 90, out
    assert "INSUFFICIENT" in out["verdict"].upper() or out["sample_size"] >= 30
    small = time_machine("SYNTH", _history(3, win=True), profile=PROFILE)
    assert small["sample_size"] == 3
    assert "INSUFFICIENT" in small["verdict"].upper(), small
    assert "edge" not in small["verdict"].lower() or \
        "no edge" in small["verdict"].lower()
    lose = time_machine("SYNTH", _history(25, win=False), profile=PROFILE)
    assert lose["odds_win_pct"] < 10, lose
    assert lose["avg_net_r"] < 0, lose


if __name__ == "__main__":
    fns = [(k, v) for k, v in sorted(globals().items())
           if k.startswith("test_")]
    for name, fn in fns:
        fn()
        print(f"PASS {name}")
    print(f"{len(fns)}/{len(fns)} phaseB tests passed")
