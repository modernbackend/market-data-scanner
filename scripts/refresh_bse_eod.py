#!/usr/bin/env python3
"""Daily BSE EOD refresh (Phase 3 proof).

Fetches each missing weekday session's official BSE UDiFF bhavcopy
into data/market/market_data.db via eod.refresh_bse_eod. Idempotent;
failure leaves stored data untouched and exits non-zero with a
WARNING. One polite request per date; 403/429 stops the provider,
never evaded. No secrets required or stored.

Scheduling (parent/owner adds the job; not changed by this script):
  id: repo-bse-eod-refresh, Mon-Fri 19:30 Asia/Kolkata (after bhavcopy
  publication), command:
    cd ~/workspace/stock-intelligence && python3 scripts/refresh_bse_eod.py
  Deliver summary to the same WhatsApp chat; alert on non-zero exit.

Usage: python3 scripts/refresh_bse_eod.py [--target YYYY-MM-DD]
Default target: today if >=19:00 IST else previous weekday.
"""
from __future__ import annotations
import argparse, datetime as dt, json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from stock_intel import eod, market_store  # noqa: E402

def default_target(now: dt.datetime | None = None) -> dt.date:
    now = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    d = now.date() if now.hour >= 19 else now.date() - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--target")
    p.add_argument("--db", default=str(ROOT / "data/market/market_data.db"))
    p.add_argument("--raw-dir", default=str(ROOT / "data/raw"))
    args = p.parse_args()
    target = dt.date.fromisoformat(args.target) if args.target else default_target()
    con = market_store.connect_market(pathlib.Path(args.db))
    summary = eod.refresh_bse_eod(con, raw_dir=pathlib.Path(args.raw_dir),
                                  target_date=target)
    print(json.dumps(summary, indent=2, default=str))
    return 0 if summary["status"] in ("OK", "UP_TO_DATE") else 1

if __name__ == "__main__":
    sys.exit(main())
