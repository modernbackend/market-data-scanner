"""SQLite persistence for the Phase 2 data foundation.

Tables: source_observations, ohlcv_bars, corporate_actions,
data_ingestion_runs, data_quality_events, exchange_files,
provider_capabilities. SQLite only (no PostgreSQL/Redis in Phase 2;
Parquet not justified at current volume — one EOD file/day/exchange).

Idempotency: bars are keyed by (exchange, identity, trading_date,
interval, source); re-ingesting the same file inserts nothing new and
never overwrites a differing historical bar silently — a changed bar
from the same source is recorded as a quality event and the original
is retained. Raw exchange files are copied once, hashed, and never
overwritten: if a file with the same name but different content
arrives, it is stored under a hash-suffixed name.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt
import hashlib
import json
import pathlib
import shutil
import sqlite3
import uuid

from .market_data import CorporateAction, DataStatus, OHLCVBar, ProviderCapability

SCHEMA = """
CREATE TABLE IF NOT EXISTS data_ingestion_runs(
  run_id TEXT PRIMARY KEY, source TEXT, exchange TEXT, dataset TEXT,
  started_at TEXT, finished_at TEXT, status TEXT,  -- OK|PARTIAL|FAILED|BLOCKED
  source_url TEXT, file_name TEXT, file_sha256 TEXT,
  rows_seen INTEGER DEFAULT 0, rows_stored INTEGER DEFAULT 0,
  rows_quarantined INTEGER DEFAULT 0, detail TEXT);
CREATE TABLE IF NOT EXISTS exchange_files(
  file_sha256 TEXT PRIMARY KEY, exchange TEXT, dataset TEXT,
  trading_date TEXT, source_url TEXT, original_name TEXT,
  stored_path TEXT, byte_size INTEGER, retrieved_at TEXT, run_id TEXT);
CREATE TABLE IF NOT EXISTS source_observations(
  observation_id TEXT PRIMARY KEY, source TEXT, exchange TEXT,
  entity_type TEXT, entity_key TEXT, isin TEXT, symbol TEXT,
  trading_date TEXT, observed_at TEXT, retrieved_at TEXT,
  status TEXT, run_id TEXT, content_hash TEXT UNIQUE, payload TEXT);
CREATE TABLE IF NOT EXISTS ohlcv_bars(
  exchange TEXT, identity_key TEXT, isin TEXT, symbol TEXT,
  security_code TEXT, series TEXT, trading_date TEXT, interval TEXT,
  open REAL, high REAL, low REAL, close REAL, adjusted_close REAL,
  adjustment_status TEXT, volume REAL, turnover REAL,
  delivery_qty REAL, delivery_pct REAL,
  source TEXT, status TEXT, flags TEXT, retrieved_at TEXT, run_id TEXT,
  content_hash TEXT,
  PRIMARY KEY(exchange, identity_key, trading_date, interval, source));
CREATE TABLE IF NOT EXISTS corporate_actions(
  exchange TEXT, identity_key TEXT, isin TEXT, symbol TEXT,
  security_code TEXT, action_type TEXT, ex_date TEXT, record_date TEXT,
  ratio_or_amount REAL, description TEXT, source TEXT, status TEXT,
  retrieved_at TEXT, run_id TEXT,
  PRIMARY KEY(exchange, identity_key, action_type, ex_date, source));
CREATE TABLE IF NOT EXISTS data_quality_events(
  event_id TEXT PRIMARY KEY, run_id TEXT, exchange TEXT, isin TEXT,
  symbol TEXT, trading_date TEXT, event_type TEXT, severity TEXT,
  material INTEGER DEFAULT 0, detail TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS provider_capabilities(
  provider TEXT, capability TEXT, supported INTEGER, detail TEXT,
  verified_on TEXT, source TEXT,
  PRIMARY KEY(provider, capability));
CREATE INDEX IF NOT EXISTS idx_bars_isin_date
  ON ohlcv_bars(isin, trading_date);
CREATE INDEX IF NOT EXISTS idx_bars_date ON ohlcv_bars(trading_date);
"""


def connect_market(db_path: pathlib.Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA cache_size=-200000")
    con.execute("PRAGMA temp_store=MEMORY")
    con.execute("PRAGMA wal_autocheckpoint=10000")
    con.executescript(SCHEMA)
    return con


def new_run_id() -> str:
    return uuid.uuid4().hex[:16]


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def start_run(con, *, source, exchange, dataset, source_url="",
              file_name="") -> str:
    run_id = new_run_id()
    con.execute(
        "INSERT INTO data_ingestion_runs(run_id,source,exchange,dataset,"
        "started_at,status,source_url,file_name) VALUES(?,?,?,?,?,'RUNNING',?,?)",
        (run_id, source, exchange, dataset, _now_iso(), source_url, file_name))
    con.commit()
    return run_id


def finish_run(con, run_id, *, status, rows_seen=0, rows_stored=0,
               rows_quarantined=0, file_sha256="", detail="") -> None:
    con.execute(
        "UPDATE data_ingestion_runs SET finished_at=?,status=?,rows_seen=?,"
        "rows_stored=?,rows_quarantined=?,file_sha256=?,detail=? WHERE run_id=?",
        (_now_iso(), status, rows_seen, rows_stored, rows_quarantined,
         file_sha256, detail, run_id))
    con.commit()


def log_failed_run(con, *, source, exchange, dataset, detail,
                   source_url="", status="FAILED") -> str:
    """Record a failed/blocked ingestion (e.g. HTTP 403). The failure is
    evidence; the dataset is UNAVAILABLE, never backfilled by invention."""
    run_id = start_run(con, source=source, exchange=exchange, dataset=dataset,
                       source_url=source_url)
    finish_run(con, run_id, status=status, detail=detail)
    log_quality_event(con, run_id=run_id, exchange=exchange,
                      event_type="ingestion_failed", severity="error",
                      material=True, detail=detail)
    return run_id


def retain_raw_file(con, src_path: pathlib.Path, *, raw_dir: pathlib.Path,
                    exchange: str, dataset: str, trading_date: str = "",
                    source_url: str = "", retrieved_at: str = "",
                    run_id: str = "") -> dict:
    """Copy an official source file into raw storage exactly once.
    Never overwrites: identical content dedupes by hash; same name with
    different content is stored hash-suffixed. Returns file record."""
    src_path = pathlib.Path(src_path)
    data = src_path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    existing = con.execute(
        "SELECT * FROM exchange_files WHERE file_sha256=?", (sha,)).fetchone()
    if existing:
        return dict(existing) | {"already_retained": True}
    dest_dir = pathlib.Path(raw_dir) / exchange.lower()
    if trading_date:
        dest_dir = dest_dir / trading_date
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src_path.name
    if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() != sha:
        dest = dest_dir / f"{src_path.stem}.{sha[:8]}{src_path.suffix}"
    if not dest.exists():
        shutil.copyfile(src_path, dest)
    con.execute(
        "INSERT INTO exchange_files VALUES(?,?,?,?,?,?,?,?,?,?)",
        (sha, exchange, dataset, trading_date, source_url, src_path.name,
         str(dest), len(data), retrieved_at or _now_iso(), run_id))
    con.commit()
    return {"file_sha256": sha, "stored_path": str(dest),
            "byte_size": len(data), "already_retained": False}


def log_quality_event(con, *, run_id="", exchange="", isin="", symbol="",
                      trading_date="", event_type, severity="warning",
                      material=False, detail="") -> str:
    event_id = uuid.uuid4().hex[:16]
    con.execute(
        "INSERT INTO data_quality_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (event_id, run_id, exchange, isin, symbol, trading_date, event_type,
         severity, int(bool(material)), detail, _now_iso()))
    con.commit()
    return event_id


def store_bars(con, bars: list[OHLCVBar], *, run_id: str = "") -> dict:
    """Idempotent bar storage. Returns inserted/duplicate/conflict counts.
    A same-key bar with different content is a conflict: original kept,
    quality event logged, incoming kept only as a source observation.
    Batched (Phase 3 backfill): existing keys for the batch's
    exchange/source/dates are prefetched once; semantics unchanged."""
    inserted = duplicates = conflicts = 0
    if not bars:
        return {"inserted": 0, "duplicates": 0, "conflicts": 0}
    dates = sorted({b.trading_date.isoformat() for b in bars})
    existing = {}
    for ex, src in {(b.exchange, b.source) for b in bars}:
        q = ("SELECT identity_key,trading_date,interval,content_hash "
             "FROM ohlcv_bars WHERE exchange=? AND source=? AND "
             f"trading_date IN ({','.join('?' * len(dates))})")
        for r in con.execute(q, (ex, src, *dates)):
            existing[(ex, r["identity_key"], r["trading_date"],
                      r["interval"], src)] = r["content_hash"]
    bar_rows, obs_rows = [], []
    for b in bars:
        chash = b.content_hash()
        key = (b.exchange, b.identity_key, b.trading_date.isoformat(),
               b.interval, b.source)
        prior = existing.get(key)
        if prior is None:
            bar_rows.append(
                (b.exchange, b.identity_key, b.isin, b.symbol,
                 b.security_code, b.series, b.trading_date.isoformat(),
                 b.interval, b.open, b.high, b.low, b.close,
                 b.adjusted_close, b.adjustment_status, b.volume,
                 b.turnover, b.delivery_qty, b.delivery_pct, b.source,
                 b.status.value, ",".join(b.flags),
                 b.retrieved_at.isoformat(), run_id or b.run_id, chash))
            existing[key] = chash
            inserted += 1
        elif prior == chash:
            duplicates += 1
        else:
            conflicts += 1
            log_quality_event(
                con, run_id=run_id or b.run_id, exchange=b.exchange,
                isin=b.isin, symbol=b.symbol,
                trading_date=b.trading_date.isoformat(),
                event_type="bar_content_conflict", severity="error",
                material=True,
                detail="same source/key, different OHLCV; original retained, "
                       "incoming preserved as source observation only")
        # Every bar is also a provenance observation (deduped by hash).
        # Compact payload (Phase 3): full bar lives in ohlcv_bars; the
        # observation keeps identity + content hash for traceability
        # without duplicating every field per bar.
        payload = {"identity_key": b.identity_key, "isin": b.isin,
                   "symbol": b.symbol, "series": b.series,
                   "trading_date": b.trading_date.isoformat(),
                   "close": b.close, "content_hash": chash,
                   "status": b.status.value}
        obs_rows.append(
            (uuid.uuid4().hex[:16], b.source, b.exchange, "ohlcv_bar",
             b.identity_key, b.isin, b.symbol, b.trading_date.isoformat(),
             b.trading_date.isoformat(), b.retrieved_at.isoformat(),
             b.status.value, run_id or b.run_id, chash,
             json.dumps(payload, default=str)))
    con.executemany(
        "INSERT INTO ohlcv_bars VALUES(" + ",".join("?" * 24) + ")", bar_rows)
    con.executemany(
        "INSERT OR IGNORE INTO source_observations VALUES(?,?,?,?,?,"
        "?,?,?,?,?,?,?,?,?)", obs_rows)
    con.commit()
    return {"inserted": inserted, "duplicates": duplicates,
            "conflicts": conflicts}


def store_corporate_actions(con, actions: list[CorporateAction],
                            *, run_id: str = "") -> int:
    n = 0
    for a in actions:
        identity = f"ISIN:{a.isin}" if a.isin else \
            f"{a.exchange}:{a.security_code or a.symbol}"
        cur = con.execute(
            "INSERT OR IGNORE INTO corporate_actions VALUES(?,?,?,?,?,"
            "?,?,?,?,?,?,?,?,?)",
            (a.exchange, identity, a.isin, a.symbol, a.security_code,
             a.action_type, a.ex_date.isoformat() if a.ex_date else "",
             a.record_date.isoformat() if a.record_date else "",
             a.ratio_or_amount, a.description, a.source, a.status.value,
             a.retrieved_at.isoformat(), run_id or a.run_id))
        n += cur.rowcount
    con.commit()
    return n


def store_capabilities(con, caps: list[ProviderCapability]) -> int:
    for c in caps:
        con.execute(
            "INSERT OR REPLACE INTO provider_capabilities VALUES(?,?,?,?,?,?)",
            (c.provider, c.capability,
             None if c.supported is None else int(c.supported), c.detail,
             c.verified_on.isoformat() if c.verified_on else "", c.source))
    con.commit()
    return len(caps)


def coverage(con) -> list[dict]:
    """Verified coverage from actually stored bars only. No invented
    start dates: a dataset with no bars reports UNAVAILABLE."""
    rows = con.execute(
        "SELECT exchange, source, MIN(trading_date) AS first_date, "
        "MAX(trading_date) AS last_date, COUNT(*) AS bars, "
        "COUNT(DISTINCT identity_key) AS instruments, "
        "COUNT(DISTINCT trading_date) AS trading_days "
        "FROM ohlcv_bars GROUP BY exchange, source ORDER BY exchange"
    ).fetchall()
    return [dict(r) for r in rows]


def bars_asof(con, *, as_of: _dt.date, exchange: str = "") -> list[dict]:
    """Point-in-time read: only bars with trading_date <= as_of AND
    retrieved_at <= end of as_of day (UTC) — no look-ahead."""
    sql = ("SELECT * FROM ohlcv_bars WHERE trading_date<=? "
           "AND substr(retrieved_at,1,10)<=?")
    args: list = [as_of.isoformat(), as_of.isoformat()]
    if exchange:
        sql += " AND exchange=?"
        args.append(exchange)
    return [dict(r) for r in con.execute(sql, args).fetchall()]
