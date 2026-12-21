"""Phase 3.1 CA discontinuity detection tests (synthetic fixtures):
PYTHONPATH=src python3 tests/test_phase31_ca_discontinuities.py
Detection only — asserts prices are flagged, never adjusted."""
import pathlib
import sys

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from stock_intel.analytics.corporate_action_discontinuities import (
    detect_discontinuities)

DATES = pd.bdate_range("2026-11-02", periods=30).date


def _bars(isin, symbol, closes, volumes=None, dates=None):
    dates = list(dates or DATES[:len(closes)])
    return pd.DataFrame({
        "trading_date": dates, "isin": isin, "symbol": symbol,
        "series": "B", "open": closes, "close": closes,
        "volume": volumes or [1000] * len(closes)})


def test_split_and_bonus_flagged():
    split = _bars("INE001A01001", "SPLIT",
                  [100.0] * 25 + [51.0, 52.0, 51.5, 52.5, 53.0],
                  [1000] * 25 + [2100] * 5)
    bonus = _bars("INE002A01002", "BONUS",
                  [90.0] * 25 + [61.0, 62.0, 61.0, 62.0, 63.0])
    events, summary = detect_discontinuities(
        pd.concat([split, bonus], ignore_index=True))
    suspect = events[events.classification == "SUSPECT_CA_STRONG"]
    assert set(suspect.symbol) == {"SPLIT", "BONUS"}, events
    assert summary["suspect_ca_ratio"] == 2
    assert summary["suspect_isins"] == 2
    row = suspect[suspect.symbol == "SPLIT"].iloc[0]
    assert abs(row.ratio - 0.51) < 1e-9
    assert row.volume_ratio_vs_median20 > 2.0
    assert "UNADJUSTED" in summary["price_status"]


def test_crash_and_normal_move_not_suspect():
    crash = _bars("INE003A01003", "CRASH",
                  [100.0] * 25 + [70.0, 68.0, 69.0, 67.0, 66.0])
    calm = _bars("INE004A01004", "CALM",
                 [100.0] * 25 + [105.0, 104.0, 106.0, 105.0, 107.0])
    events, summary = detect_discontinuities(
        pd.concat([crash, calm], ignore_index=True))
    assert summary["suspect_ca_ratio"] == 0, events
    assert summary["large_move_unexplained"] == 1, events
    assert set(events.symbol) == {"CRASH"}


def test_suspension_gap_not_suspect():
    # -50% after a 10-session absence: reported as non-adjacent only.
    dates = list(DATES[:25]) + [DATES[29]]
    gap = _bars("INE005A01005", "GAP", [100.0] * 25 + [50.0], dates=dates)
    # second stock supplies the full calendar
    filler = _bars("INE006A01006", "FILL", [10.0] * 30)
    events, summary = detect_discontinuities(
        pd.concat([gap, filler], ignore_index=True))
    assert summary["suspect_ca_ratio"] == 0, events
    assert summary["nonadjacent_large_moves"] == 1, summary


def test_circuit_crash_is_weak_not_strong():
    # Opens at prev close, falls to -20% intraday: ratio 0.80 matches a
    # 1:4 bonus by close alone but must not be a strong suspect.
    closes = [100.0] * 25 + [80.0, 82.0, 81.0, 83.0, 84.0]
    df = _bars("INE008A01008", "CIRCUIT", closes)
    df.loc[df.index[25], "open"] = 100.0
    events, summary = detect_discontinuities(df)
    assert summary["suspect_ca_strong"] == 0, events
    assert summary["suspect_ca_weak"] == 1, events


def test_consolidation_flagged_and_empty_input():
    cons = _bars("INE007A01007", "CONS",
                 [50.0] * 25 + [102.0, 101.0, 103.0, 102.0, 104.0])
    events, summary = detect_discontinuities(cons)
    assert summary["suspect_ca_ratio"] == 1, events
    assert "consolidation" in events.iloc[0].factor_label
    events, summary = detect_discontinuities(pd.DataFrame())
    assert len(events) == 0 and summary["bars"] == 0


if __name__ == "__main__":
    fns = [(n, f) for n, f in sorted(globals().items())
           if n.startswith("test_") and callable(f)]
    for name, fn in fns:
        fn(); print(f"PASS {name}")
    print(f"{len(fns)}/{len(fns)} PASS")
