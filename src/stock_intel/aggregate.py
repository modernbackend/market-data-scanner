"""Aggregation / dedup across scanners.

Scanner frequency = distinct scanners identifying the stock.
Strategy breadth  = distinct strategy CATEGORIES identifying it.
Breadth is weighted above raw frequency in ranking, because five near-
identical RSI/EMA scanners agreeing is weaker evidence than three
independent methods agreeing (anti-double-counting).

Per-scanner consensus weight (config `weight`, default 1.0) is honoured via
`weighted_scanner_count`: a low-weight methodology-reference scanner (e.g.
SC20, weight 0.25) still shows in the raw count/breadth but contributes only
fractionally to the consensus score. Broken/reserve scanners
(signal_eligible=false, e.g. SC02/SC04) never contribute at all.
"""
from __future__ import annotations
import pandas as pd

def aggregate(results: pd.DataFrame, scanners_by_id: dict[str, dict]) -> pd.DataFrame:
    """One row per symbol with frequency, breadth, scanner/category lists."""
    if results.empty:
        return pd.DataFrame(columns=["symbol", "scanner_count", "weighted_scanner_count",
                                     "category_breadth", "scanners", "categories",
                                     "close", "pct_change", "volume", "detected_at"])
    df = results.copy()
    df["category"] = df["scanner_id"].map(
        lambda s: scanners_by_id.get(s, {}).get("category", "unknown"))
    df["signal_eligible"] = df["scanner_id"].map(
        lambda s: scanners_by_id.get(s, {}).get("signal_eligible", False))
    df["weight"] = df["scanner_id"].map(
        lambda s: float(scanners_by_id.get(s, {}).get("weight", 1.0)))
    # Broken/disabled scanners never contribute to consensus.
    df = df[df["signal_eligible"]]
    if df.empty:
        return pd.DataFrame(columns=["symbol", "scanner_count", "weighted_scanner_count",
                                     "category_breadth", "scanners", "categories",
                                     "close", "pct_change", "volume", "detected_at"])
    rows = []
    for sym, g in df.groupby("symbol"):
        last = g.sort_values("detected_at").iloc[-1]
        rows.append({
            "symbol": sym,
            "scanner_count": g["scanner_id"].nunique(),
            "weighted_scanner_count": round(
                g.drop_duplicates("scanner_id")["weight"].sum(), 2),
            "category_breadth": g["category"].nunique(),
            "scanners": " ".join(sorted(g["scanner_id"].unique())),
            "categories": " ".join(sorted(g["category"].unique())),
            "close": g["close"].dropna().iloc[-1] if g["close"].notna().any() else float("nan"),
            "pct_change": g["pct_change"].dropna().iloc[-1] if g["pct_change"].notna().any() else float("nan"),
            "volume": g["volume"].dropna().iloc[-1] if g["volume"].notna().any() else float("nan"),
            "detected_at": last["detected_at"],
        })
    return (pd.DataFrame(rows)
            .sort_values(["category_breadth", "weighted_scanner_count",
                          "scanner_count", "symbol"],
                         ascending=[False, False, False, True])
            .reset_index(drop=True))

def consensus_score(row, max_scanners: float, max_categories: int) -> float:
    """0–100. Breadth 60% + weighted frequency 40% (independent methods and
    full-weight scanners count more; low-weight scanners count fractionally).
    `max_scanners` is the max weighted_scanner_count in the run."""
    if not max_scanners:
        return 0.0
    freq = row.get("weighted_scanner_count", row["scanner_count"])
    return round(100 * (0.6 * row["category_breadth"] / max(max_categories, 1)
                        + 0.4 * freq / max_scanners), 1)
