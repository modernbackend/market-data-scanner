"""Phase 2: code-calculated swing levels, Chartink parser, predictions
robustness, stale-data warning. Synthetic symbols only."""
import json, math, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import pandas as pd
from stock_intel import ingest, tracking
from stock_intel.config import load_profile
from stock_intel.signals import swing_levels

PROFILE = load_profile()

def bars(n=90, start=100.0, step=0.6, vol=300000, last_vol=None, dip_at=None):
    rows = []
    for i in range(n):
        c = start + step * i
        if dip_at is not None and i == dip_at:
            c -= 6
        rows.append({"open": c - 0.4, "high": c + 0.8, "low": c - 0.8,
                     "close": c, "volume": vol})
    if last_vol is not None:
        rows[-1]["volume"] = last_vol
    return pd.DataFrame(rows)

def test_01_swing_levels_happy():
    df = bars(last_vol=600000)  # relvol 2x, uptrend, RSI high though...
    lv = swing_levels(df, PROFILE)
    # RSI of a straight ramp is ~100 -> setup must reject with reason
    assert lv["ok"] is False and "RSI" in lv["reason"], lv

def test_02_swing_levels_valid_setup():
    # Oscillating uptrend: RSI mid-range
    rows = []
    for i in range(90):
        c = 100 + 0.35 * i + (2.0 if i % 4 == 0 else -1.2 if i % 4 == 2 else 0)
        rows.append({"open": c - .3, "high": c + .7, "low": c - .7,
                     "close": c, "volume": 300000})
    rows[-1]["volume"] = 600000
    df = pd.DataFrame(rows)
    lv = swing_levels(df, PROFILE)
    assert lv["ok"], lv
    assert lv["entry"] > df["high"].iloc[-1]  # prior-day high + buffer
    assert lv["stop"] < lv["entry"] < lv["target1"] <= lv["target2"]
    r = lv["entry"] - lv["stop"]
    assert abs((lv["target1"] - lv["entry"]) / r - 1.5) < 0.02
    assert (lv["target2"] - lv["entry"]) / r >= 2.0
    assert lv["entry_zone_high"] > lv["entry"]
    assert lv["time_stop_sessions"] == 15

def test_03_swing_rejections():
    # too few bars
    lv = swing_levels(bars(40, last_vol=600000), PROFILE)
    assert not lv["ok"] and "bars" in lv["reason"]
    # low relvol
    rows = []
    for i in range(90):
        c = 100 + 0.35 * i + (2.0 if i % 4 == 0 else -1.2 if i % 4 == 2 else 0)
        rows.append({"open": c-.3, "high": c+.7, "low": c-.7, "close": c,
                     "volume": 300000})
    lv = swing_levels(pd.DataFrame(rows), PROFILE)  # relvol ~1.0
    assert not lv["ok"] and "volume" in lv["reason"].lower(), lv
    # downtrend
    lv = swing_levels(bars(step=-0.4, start=160, last_vol=600000), PROFILE)
    assert not lv["ok"], lv
    # NaN data
    df = bars(last_vol=600000); df.loc[df.index[-1], "close"] = float("nan")
    lv = swing_levels(df, PROFILE)
    assert not lv["ok"], lv

def test_04_chartink_process_parser():
    payload = json.dumps({"draw": 1, "recordsTotal": 2, "data": [
        {"sr": 1, "nsecode": "SYNTHCO", "name": "Synthetic Co",
         "bsecode": "599001", "close": 205.58, "per_chg": -3.48,
         "volume": 14491271},
        {"sr": 2, "nsecode": "DUALCO", "name": "Dual Co",
         "bsecode": "599002", "close": 140.5, "per_chg": 1.2,
         "volume": 500000}]})
    df = ingest.parse_chartink_process_response(payload, "SC01", "2026-12-22")
    assert list(df["symbol"]) == ["SYNTHCO", "DUALCO"]
    assert df.iloc[0]["close"] == 205.58 and df.iloc[0]["pct_change"] == -3.48
    assert df.iloc[0]["source"] == "chartink-process"
    # scan-json extraction from page HTML (real captured format)
    page = ('<meta name="csrf-token" content="TOK123"/>'
            '<scanner :scan-json="{&quot;id&quot;:1,&quot;atlas_query&quot;:'
            '&quot;( {cash} ( latest close &gt; 100 ) )&quot;}"></scanner>')
    csrf, clause = ingest.extract_scan_clause(page)
    assert csrf == "TOK123" and "latest close > 100" in clause

def test_05_predictions_malformed_quarantine():
    with tempfile.TemporaryDirectory() as d:
        p = pathlib.Path(d) / "predictions.csv"
        p.write_text(
            "date,stock,signal,entry,sl,t1,t2,confidence,scanner_count,breadth,regime,status\n"
            "2026-12-21,SYNTHCO,WAIT,100,95,107.5,112.5,6,4,4,sideways,pending\n"
            "2026-12-21,DUALCO,BUY SETUP,Bullish,Swing,100,95,107.5,112.5,1.5,7,70,sideways,SC01 SC03,strategy,,,,win\n"
            "garbage,row,only\n"
            "2026-12-21,BROKEN,BUY,notanumber\n")
        rep = tracking.performance_report(p)  # must not crash
        assert rep["quarantined_rows"] >= 1, rep
        assert rep["legacy_rows"] == 1, rep
        assert rep["overall"]["trades"] == 0  # win row has no exit/pnl -> not closed

def test_06_stale_warning():
    from stock_intel.report import stale_data_warning
    w = stale_data_warning("2026-12-18", "2026-12-22", max_age_days=1)
    assert w and "STALE" in w and "2026-12-18" in w
    assert stale_data_warning("2026-12-22", "2026-12-22", max_age_days=1) is None
    assert stale_data_warning(None, "2026-12-22", max_age_days=1)

if __name__ == "__main__":
    fns = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    for name, fn in fns:
        fn(); print(f"PASS {name}")
    print(f"{len(fns)}/{len(fns)} PASS")
