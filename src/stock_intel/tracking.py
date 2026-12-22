"""Prediction-vs-actual log + performance scoring.

Every signal the report emits gets logged BEFORE the outcome is known;
outcomes are appended later. Reviews at 30/60/90 trading days identify
which scanners/strategies/regimes actually worked — evidence, not vibes.
"""
from __future__ import annotations
import csv, pathlib
import numpy as np
import pandas as pd

LOG_COLS = ["run_date", "symbol", "classification", "direction", "setup",
            "entry", "stop_loss", "target1", "target2", "risk_reward",
            "confidence", "setup_score", "regime", "scanner_ids", "strategy",
            "exit_date", "exit_price", "pnl_per_share", "result"]


LEGACY_COLS = ["date","stock","signal","entry","sl","t1","t2","confidence",
               "scanner_count","breadth","regime","status"]

def load_predictions(log_path: pathlib.Path):
    """Robust loader: file historically mixes legacy 12-col schema and
    current 19-col LOG_COLS rows under one header, plus malformed rows.
    Legacy rows are mapped, malformed rows quarantined WITH COUNT —
    never silently dropped, never crash scoring."""
    rows, legacy, quarantined = [], 0, 0
    if not pathlib.Path(log_path).exists():
        return pd.DataFrame(columns=LOG_COLS), {"legacy_rows": 0, "quarantined_rows": 0}
    with open(log_path, newline="") as f:
        for raw in csv.reader(f):
            if not raw or raw[0] in ("run_date", "date"):
                continue
            if len(raw) == len(LOG_COLS):
                rows.append(dict(zip(LOG_COLS, raw)))
            elif len(raw) == len(LEGACY_COLS):
                d = dict(zip(LEGACY_COLS, raw)); legacy += 1
                rows.append({"run_date": d["date"], "symbol": d["stock"],
                             "classification": d["signal"], "direction": "Bullish",
                             "setup": "Swing", "entry": d["entry"],
                             "stop_loss": d["sl"], "target1": d["t1"],
                             "target2": d["t2"], "confidence": d["confidence"],
                             "regime": d["regime"], "result": ""})
            else:
                quarantined += 1
    df = pd.DataFrame(rows)
    for c in LOG_COLS:
        if c not in df.columns:
            df[c] = ""
    return df[LOG_COLS] if len(df) else pd.DataFrame(columns=LOG_COLS), \
        {"legacy_rows": legacy, "quarantined_rows": quarantined}

def append_predictions(log_path: pathlib.Path, rows: list[dict]) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    for c in LOG_COLS:
        if c not in df.columns:
            df[c] = ""
    df = df[LOG_COLS]
    df.to_csv(log_path, mode="a", header=not log_path.exists(), index=False)
    return len(df)

def record_outcome(log_path: pathlib.Path, run_date: str, symbol: str,
                   exit_date: str, exit_price: float) -> bool:
    df, _ = load_predictions(log_path)
    m = (df["run_date"] == run_date) & (df["symbol"] == symbol)
    if not m.any():
        return False
    entry = float(df.loc[m, "entry"].iloc[0])
    direction = str(df.loc[m, "direction"].iloc[0])
    pnl = (exit_price - entry) if direction == "Bullish" else (entry - exit_price)
    df.loc[m, ["exit_date", "exit_price", "pnl_per_share", "result"]] = [
        exit_date, exit_price, round(pnl, 2), "win" if pnl > 0 else "loss"]
    df.to_csv(log_path, index=False)
    return True

def _metrics(df: pd.DataFrame) -> dict:
    closed = df[df["result"].isin(["win", "loss"])].copy()
    closed["pnl_per_share"] = pd.to_numeric(closed["pnl_per_share"], errors="coerce")
    closed = closed.dropna(subset=["pnl_per_share"])  # result w/o pnl != closed trade
    if closed.empty:
        return {"trades": 0}
    pnl = closed["pnl_per_share"].astype(float)
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    equity = pnl.cumsum()
    dd = float((equity - equity.cummax()).min()) if len(equity) else 0.0
    return {
        "trades": len(closed),
        "win_rate_pct": round(100 * len(wins) / len(closed), 1),
        "avg_profit": round(float(wins.mean()), 2) if len(wins) else 0.0,
        "avg_loss": round(float(losses.mean()), 2) if len(losses) else 0.0,
        "profit_factor": round(float(wins.sum() / abs(losses.sum())), 2) if len(losses) and losses.sum() else None,
        "expectancy_per_share": round(float(pnl.mean()), 2),
        "max_drawdown_per_share": round(dd, 2),
        "total_pnl_per_share": round(float(pnl.sum()), 2),
    }

def performance_report(log_path: pathlib.Path) -> dict:
    if not log_path.exists():
        return {"overall": {"trades": 0}, "note": "no log yet"}
    df, load_info = load_predictions(log_path)
    out = {"overall": _metrics(df), **load_info}
    for key in ("strategy", "regime", "setup"):
        if key in df.columns:
            out[f"by_{key}"] = {str(k): _metrics(g) for k, g in df.groupby(key)}
    # Scanner attribution: a signal may carry several scanner ids.
    if "scanner_ids" in df.columns:
        exploded = df.assign(scanner=df["scanner_ids"].astype(str).str.split()).explode("scanner")
        out["by_scanner"] = {str(k): _metrics(g) for k, g in exploded.groupby("scanner")}
    closed_days = df[df["result"].isin(["win", "loss"])]["run_date"].nunique()
    out["closed_trading_days"] = int(closed_days)
    out["review_due"] = [d for d in (30, 60, 90) if closed_days >= d]
    return out
