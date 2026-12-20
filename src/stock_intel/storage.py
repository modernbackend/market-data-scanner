"""Local storage: CSV + SQLite (stdlib). No credentials required.

Upgrade paths (documented in README, not wired by default):
- Google Sheets via gspread + a service account YOU create and own.
- PostgreSQL via psycopg; same table shapes as the SQLite schema below.
"""
from __future__ import annotations
import pathlib, sqlite3
import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS scanner_results(
  symbol TEXT, scanner_id TEXT, detected_at TEXT, close REAL,
  pct_change REAL, volume REAL, source TEXT,
  PRIMARY KEY(symbol, scanner_id, detected_at));
CREATE TABLE IF NOT EXISTS daily_ranking(
  run_date TEXT, rank INTEGER, symbol TEXT, scanner_count INTEGER,
  category_breadth INTEGER, total_score REAL, score_coverage_pct INTEGER,
  PRIMARY KEY(run_date, symbol));
CREATE TABLE IF NOT EXISTS signals(
  run_date TEXT, symbol TEXT, classification TEXT, direction TEXT, setup TEXT,
  entry REAL, stop_loss REAL, target1 REAL, target2 REAL, risk_reward REAL,
  confidence REAL, setup_score REAL, regime TEXT, scanner_ids TEXT, strategy TEXT,
  PRIMARY KEY(run_date, symbol, setup));
CREATE TABLE IF NOT EXISTS outcomes(
  run_date TEXT, symbol TEXT, exit_date TEXT, exit_price REAL,
  pnl_per_share REAL, result TEXT, PRIMARY KEY(run_date, symbol));
"""

def connect(db_path: pathlib.Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    return con

def save_frame(con: sqlite3.Connection, table: str, df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    cols = [c for c in df.columns]
    sql = (f"INSERT OR REPLACE INTO {table}({','.join(cols)}) "
           f"VALUES({','.join('?' * len(cols))})")
    con.executemany(sql, df[cols].itertuples(index=False, name=None))
    con.commit()
    return len(df)
