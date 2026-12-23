"""Report market-session guard regressions. Synthetic clock only."""
import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from stock_intel.report import generate_report

IST = ZoneInfo("Asia/Kolkata")


def test_post_close_report_is_marked_closed_and_uses_next_session_wording():
    report = generate_report(
        "2026-12-23",
        pd.DataFrame(),
        now=dt.datetime(2026, 12, 23, 15, 31, tzinfo=IST),
    )
    assert report.splitlines()[0] == "Market Closed"
    assert "Conditional Next-Session Plan" in report
    assert "next NSE session" in report
    assert "live signal" not in report.lower()


def test_nse_holiday_is_closed_even_during_regular_session():
    report = generate_report(
        "2026-12-25",
        pd.DataFrame(),
        now=dt.datetime(2026, 12, 25, 10, 30, tzinfo=IST),
    )
    assert report.splitlines()[0] == "Market Closed"
    assert "next NSE session" in report


def test_open_session_report_does_not_prepend_market_closed():
    report = generate_report(
        "2026-12-23",
        pd.DataFrame(),
        now=dt.datetime(2026, 12, 23, 10, 30, tzinfo=IST),
    )
    assert report.splitlines()[0] != "Market Closed"
    assert "Conditional Next-Session Plan" not in report
    assert "next NSE session" not in report


if __name__ == "__main__":
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith("test_") and callable(fn)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as exc:
            failed += 1
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} PASS")
    raise SystemExit(1 if failed else 0)
