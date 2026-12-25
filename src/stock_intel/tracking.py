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

# ---------------------------------------------------------------------------
# Paper-trade log (Phase 3 proof): automatic, idempotent, net of charges.
# ---------------------------------------------------------------------------
import json as _json

PAPER_COLS = ["trade_key", "signal_date", "symbol", "scanner_ids", "regime",
              "classification", "strategy", "entry", "stop_loss", "target1",
              "target2", "quantity", "status", "entry_time", "entry_fill_price",
              "entry_price_source", "time_stop_session", "expiry_session",
              "exits_json", "gross_pnl", "charges", "net_pnl"]

def paper_trade_key(row: dict) -> str:
    return "|".join(str(row.get(k, "")) for k in
                    ("signal_date", "symbol", "strategy", "entry"))

def load_paper_trades(log_path: pathlib.Path) -> pd.DataFrame:
    if not pathlib.Path(log_path).exists():
        return pd.DataFrame(columns=PAPER_COLS)
    df = pd.read_csv(log_path, dtype=str).fillna("")
    for c in PAPER_COLS:
        if c not in df.columns:
            df[c] = ""
    return df[PAPER_COLS]

def _save_paper(log_path, df):
    log_path = pathlib.Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    df[PAPER_COLS].to_csv(log_path, index=False)

def append_paper_trades(log_path: pathlib.Path, rows: list[dict],
                        profile: dict | None = None) -> int:
    """Append conditional setups as pending until a later trigger is confirmed."""
    df = load_paper_trades(log_path)
    seen = set(df["trade_key"]) if len(df) else set()
    new = []
    for r in rows:
        key = r.get("trade_key") or paper_trade_key(r)
        if key in seen:
            continue
        seen.add(key)
        new.append({**{c: r.get(c, "") for c in PAPER_COLS},
                    "trade_key": key, "status": "pending_trigger",
                    "entry_time": "", "entry_fill_price": "",
                    "entry_price_source": "", "time_stop_session": "",
                    "expiry_session": "", "exits_json": "[]",
                    "gross_pnl": 0.0, "charges": 0.0, "net_pnl": 0.0})
    if new:
        df = pd.concat([df, pd.DataFrame(new)], ignore_index=True)
        _save_paper(log_path, df)
    return len(new)


def _session_dates(sessions) -> list[str]:
    dates = [pd.Timestamp(day).date().isoformat() for day in sessions]
    if dates != sorted(set(dates)):
        raise ValueError("sessions must be unique and in ascending order")
    return dates


def _time_stop_after_entry(entry_date: str, trading_sessions: int = 15) -> str:
    # Weekday fallback only: callers supply the observed session calendar for
    # trigger/expiry eligibility; this estimate does not include exchange holidays.
    days = pd.bdate_range(pd.Timestamp(entry_date) + pd.Timedelta(days=1),
                          periods=trading_sessions)
    return days[-1].date().isoformat()


def confirm_paper_trigger(log_path: pathlib.Path, trade_key: str,
                          session: str, entry_time: str, fill_price: float,
                          source: str, sessions) -> bool:
    """Confirm a pending setup on a valid session and persist entry provenance."""
    dates = _session_dates(sessions)
    session_day = pd.Timestamp(session).date().isoformat()
    try:
        observed_at = pd.Timestamp(entry_time)
    except (TypeError, ValueError):
        return False
    if observed_at.tzinfo is None or observed_at.date().isoformat() != session_day:
        return False
    try:
        price = float(fill_price)
    except (TypeError, ValueError):
        return False
    if not np.isfinite(price) or price <= 0 or not isinstance(source, str) or not source.strip():
        return False
    if session_day not in dates:
        return False
    df = load_paper_trades(log_path)
    matches = df.index[df["trade_key"] == trade_key]
    if len(matches) != 1:
        return False
    i = matches[0]
    if df.at[i, "status"] != "pending_trigger":
        return False
    signal_date = pd.Timestamp(df.at[i, "signal_date"]).date().isoformat()
    eligible = [day for day in dates if day > signal_date]
    if session_day not in eligible[:5]:
        return False
    df.at[i, "status"] = "open"
    df.at[i, "entry_time"] = observed_at.isoformat()
    df.at[i, "entry_fill_price"] = price
    df.at[i, "entry_price_source"] = source.strip()
    df.at[i, "time_stop_session"] = _time_stop_after_entry(session_day, 15)
    _save_paper(log_path, df)
    return True


def expire_pending_paper_trades(log_path: pathlib.Path, session: str, sessions) -> int:
    """Expire pending setups once their fifth eligible trading session ends."""
    dates = _session_dates(sessions)
    session_day = pd.Timestamp(session).date().isoformat()
    df = load_paper_trades(log_path)
    expired = 0
    for i in df.index[df["status"] == "pending_trigger"]:
        signal_date = pd.Timestamp(df.at[i, "signal_date"]).date().isoformat()
        eligible = [day for day in dates if day > signal_date]
        if len(eligible) < 5:
            continue
        expiry_day = eligible[4]
        if session_day >= expiry_day:
            df.at[i, "status"] = "expired"
            df.at[i, "expiry_session"] = expiry_day
            expired += 1
    if expired:
        _save_paper(log_path, df)
    return expired


def record_paper_exit(log_path: pathlib.Path, trade_key: str,
                      exit_date: str, exit_price: float, quantity: int,
                      profile: dict | None = None) -> bool:
    """Record an exit only after confirmed entry; recompute net charges."""
    from .backtest import delivery_charges
    df = load_paper_trades(log_path)
    m = df["trade_key"] == trade_key
    if not m.any():
        return False
    i = df.index[m][0]
    if df.at[i, "status"] not in ("open", "partial"):
        return False
    exits = _json.loads(df.at[i, "exits_json"] or "[]")
    exits.append({"date": exit_date, "price": float(exit_price),
                  "quantity": int(quantity)})
    entry_value = df.at[i, "entry_fill_price"] or df.at[i, "entry"]
    entry, qty = float(entry_value), int(float(df.at[i, "quantity"]))
    exited = sum(e["quantity"] for e in exits)
    sell_value = sum(e["quantity"] * e["price"] for e in exits)
    gross = sell_value - exited * entry
    ch = delivery_charges(qty * entry, sell_value, profile,
                          sell_legs=max(1, len({e["date"] for e in exits})))
    df.at[i, "exits_json"] = _json.dumps(exits)
    df.at[i, "gross_pnl"] = round(gross, 2)
    df.at[i, "charges"] = ch["total"]
    df.at[i, "net_pnl"] = round(gross - ch["total"], 2)
    df.at[i, "status"] = "closed" if exited >= qty else "partial"
    _save_paper(log_path, df)
    return True


def paper_performance(log_path: pathlib.Path) -> dict:
    df = load_paper_trades(log_path)
    if df.empty:
        return {"trades": 0, "pending_trigger": 0, "note": "no paper trades yet"}
    closed = df[df["status"] == "closed"].copy()
    out = {"trades": int(len(df)),
           "pending_trigger": int((df["status"] == "pending_trigger").sum()),
           "open": int((df["status"] == "open").sum()),
           "partial": int((df["status"] == "partial").sum()),
           "expired": int((df["status"] == "expired").sum()),
           "closed": int(len(closed))}
    if len(closed):
        net = closed["net_pnl"].astype(float)
        out.update({
            "win_rate_pct": round(100 * float((net > 0).mean()), 1),
            "total_net_pnl_inr": round(float(net.sum()), 2),
            "expectancy_inr": round(float(net.mean()), 2),
            "total_charges_inr": round(float(closed["charges"].astype(float).sum()), 2),
        })
    return out
