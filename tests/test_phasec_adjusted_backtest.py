"""Phase C acceptance tests: adjusted-history swing evidence vs ^NSEI.

All fixtures are synthetic and offline. These tests intentionally describe
the Phase C contract before its implementation; do not add production code
until Muse has run this test-only branch and posted the exact output.
"""
import ast
import datetime as dt
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
import pandas as pd

from stock_intel import backtest
from stock_intel.market_data import OHLCVBar
from stock_intel.yfinance_provider import YFinanceProvider, SOURCE_LABEL

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_01_backtest_module_has_single_public_definition_per_api():
    """Regression: duplicated definitions silently shadow the first body."""
    source = (ROOT / "src/stock_intel/backtest.py").read_text()
    tree = ast.parse(source)
    counts = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in {"run_swing_backtest", "delivery_charges"}:
                counts[node.name] = counts.get(node.name, 0) + 1
    assert counts.get("run_swing_backtest", 0) == 1, counts
    assert counts.get("delivery_charges", 0) == 1, counts


def test_02_yfinance_adjusted_ohlc_is_scaled_consistently():
    """Adj Close ratio must scale O/H/L/C; volume remains unchanged."""
    provider = YFinanceProvider(
        transport=lambda *args: None, min_interval_seconds=0,
        now=lambda: dt.datetime(2026, 12, 22, 10, 0,
                                tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30))))
    payload = {"chart": {"result": [{
        "timestamp": [int(dt.datetime(2026, 1, 2, tzinfo=dt.timezone.utc).timestamp())],
        "indicators": {
            "quote": [{"open": [100.0], "high": [110.0], "low": [90.0],
                       "close": [100.0], "volume": [12345.0]}],
            "adjclose": [{"adjclose": [50.0]}],
        },
    }], "error": None}}
    bars = provider._parse(payload, exchange="NSE", symbol="SYNTH",
                           interval="1d")
    assert len(bars) == 1, bars
    bar = bars[0]
    assert (bar.open, bar.high, bar.low, bar.close) == (50.0, 55.0, 45.0, 50.0), bar
    assert bar.volume == 12345.0
    assert bar.adjustment_status == "ADJUSTED"
    assert bar.source == SOURCE_LABEL


def _bars(start, closes, *, adjusted=True):
    dates = pd.bdate_range(start, periods=len(closes))
    rows = []
    for i, (day, close) in enumerate(zip(dates, closes)):
        rows.append({
            "trading_date": day.strftime("%Y-%m-%d"),
            "open": close * 0.999, "high": close * 1.012,
            "low": close * 0.988, "close": close,
            "volume": 350000 + (i % 7) * 10000,
            "adjustment_status": "ADJUSTED" if adjusted else "UNKNOWN",
            "source": SOURCE_LABEL,
        })
    return pd.DataFrame(rows)


def _synthetic_inputs(test_tail_multiplier=1.0):
    # Smooth but non-flat series with deterministic momentum/volatility.
    n = 180
    stock = [100 + i * 0.42 + (2.0 if i % 5 == 0 else -0.7 if i % 5 == 2 else 0)
             for i in range(n)]
    bench = [22000 + i * 22.0 + (35 if i % 6 == 0 else -12 if i % 6 == 3 else 0)
             for i in range(n)]
    split = 125
    stock[split:] = [v * test_tail_multiplier for v in stock[split:]]
    benchmark = _bars("2026-01-01", bench)
    return {"SYNTH": _bars("2026-01-01", stock)}, benchmark, split


def test_03_adjusted_backtest_compares_strategy_with_nifty50_benchmark():
    """The benchmark is real ^NSEI identity, not an equal-weight proxy."""
    bars, benchmark, split = _synthetic_inputs()
    run = getattr(backtest, "run_adjusted_swing_backtest", None)
    assert callable(run), "Phase C must expose run_adjusted_swing_backtest"
    test_start = bars["SYNTH"].iloc[split]["trading_date"]
    result = run(bars, benchmark, {"charges": {"slippage_pct_per_side": 0.05}},
                 capital=200000, test_start=test_start)
    assert result["benchmark"]["symbol"] == "^NSEI", result.get("benchmark")
    assert result["benchmark"]["source"], result["benchmark"]
    assert result["benchmark"]["adjustment_status"] == "ADJUSTED", result["benchmark"]
    assert {"train", "test", "overall"} <= set(result["benchmark"]["returns"]), result
    assert {"train", "test", "overall"} <= set(result["strategy"]), result


def test_04_costs_slippage_and_next_session_execution_are_explicit():
    """No same-session fills; trade accounting exposes both friction terms."""
    bars, benchmark, split = _synthetic_inputs()
    run = getattr(backtest, "run_adjusted_swing_backtest", None)
    assert callable(run), "Phase C must expose run_adjusted_swing_backtest"
    test_start = bars["SYNTH"].iloc[split]["trading_date"]
    result = run(bars, benchmark, {"charges": {"slippage_pct_per_side": 0.10}},
                 capital=200000, test_start=test_start)
    trades = result["trades"]
    if len(trades):
        assert (trades["entry_date"] > trades["signal_date"]).all(), trades
        assert (trades["charges_inr"] > 0).all(), trades
        assert (trades["slippage_inr"] > 0).all(), trades
        assert (trades["net_pnl"] <= trades["gross_pnl"]).all(), trades


def test_05_test_period_changes_cannot_rewrite_train_results():
    """The untouched test tail must not influence training-period metrics."""
    bars_a, benchmark_a, split = _synthetic_inputs(test_tail_multiplier=1.0)
    bars_b, benchmark_b, _ = _synthetic_inputs(test_tail_multiplier=1.8)
    run = getattr(backtest, "run_adjusted_swing_backtest", None)
    assert callable(run), "Phase C must expose run_adjusted_swing_backtest"
    test_start = bars_a["SYNTH"].iloc[split]["trading_date"]
    kwargs = {"capital": 200000, "test_start": test_start}
    profile = {"charges": {"slippage_pct_per_side": 0.05}}
    a = run(bars_a, benchmark_a, profile, **kwargs)
    b = run(bars_b, benchmark_b, profile, **kwargs)
    assert a["strategy"]["train"] == b["strategy"]["train"], (
        a["strategy"]["train"], b["strategy"]["train"])
    assert a["benchmark"]["returns"]["train"] == b["benchmark"]["returns"]["train"]


def test_06_train_test_partition_is_chronological_and_disjoint():
    bars, benchmark, split = _synthetic_inputs()
    run = getattr(backtest, "run_adjusted_swing_backtest", None)
    assert callable(run), "Phase C must expose run_adjusted_swing_backtest"
    test_start = bars["SYNTH"].iloc[split]["trading_date"]
    result = run(bars, benchmark, {"charges": {}},
                 capital=200000, test_start=test_start)
    trades = result["trades"]
    if len(trades):
        train = trades[trades["sample"] == "train"]
        test = trades[trades["sample"] == "test"]
        assert train.empty or (train["signal_date"] < test_start).all(), train
        assert test.empty or (test["signal_date"] >= test_start).all(), test
        assert set(train.index).isdisjoint(set(test.index))

if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("6/6 PASS")
