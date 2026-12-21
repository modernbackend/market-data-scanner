#!/usr/bin/env python3
"""Refresh data/universe/nifty200.txt from the approved official source.

Approved source: NSE Indices constituent list
  https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv

Governance (21 Dec 2026):
- No manual ticker additions. This script is the only writer of the file.
- On fetch/parse/validation failure the existing file is left untouched,
  the metadata sidecar records status MANUAL_REQUIRED with the failure,
  and the script exits non-zero. No silent substitution, no evasion of
  403/429 (stop, report, manual import path).
- On success: atomic write, metadata sidecar updated with source,
  retrieved_at (UTC), row count and SHA-256.

Manual import: place the official CSV at data/universe/ind_nifty200list.csv
and run with --from-file. Same validation applies.
"""
from __future__ import annotations
import argparse, csv, datetime as dt, hashlib, io, json, pathlib, sys
import urllib.request, urllib.error

ROOT = pathlib.Path(__file__).resolve().parents[1]
UNIVERSE = ROOT / "data/universe/nifty200.txt"
META = ROOT / "data/universe/nifty200.meta.json"
SOURCE_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv"
EXPECTED = (190, 210)  # constituent count sanity band


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _write_meta(**kw) -> None:
    meta = {}
    if META.exists():
        try:
            meta = json.loads(META.read_text())
        except json.JSONDecodeError:
            meta = {}
    meta.update(kw)
    META.write_text(json.dumps(meta, indent=2) + "\n")


def parse_constituents(text: str) -> list[str]:
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise ValueError("empty constituent CSV")
    key = next((k for k in rows[0] if k and k.strip().lower() == "symbol"), None)
    if key is None:
        raise ValueError(f"no Symbol column in {list(rows[0])}")
    syms = sorted({(r[key] or "").strip().upper() for r in rows if (r[key] or "").strip()})
    if not (EXPECTED[0] <= len(syms) <= EXPECTED[1]):
        raise ValueError(f"constituent count {len(syms)} outside {EXPECTED}")
    return syms


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-file", help="manual import of official CSV")
    args = ap.parse_args()
    try:
        if args.from_file:
            text = pathlib.Path(args.from_file).read_text()
            source = f"manual import of official CSV: {args.from_file}"
        else:
            req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "stock-intelligence/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                text = resp.read().decode("utf-8-sig")
            source = SOURCE_URL
        syms = parse_constituents(text)
    except (urllib.error.URLError, OSError, ValueError) as e:
        _write_meta(status="MANUAL_REQUIRED", last_attempt_at=_now(),
                    last_failure=f"{type(e).__name__}: {e}", approved_source=SOURCE_URL)
        print(f"REFRESH FAILED ({e}); existing universe file untouched. "
              f"Manual import: download official CSV, rerun --from-file.", file=sys.stderr)
        return 1
    body = "\n".join(syms) + "\n"
    tmp = UNIVERSE.with_suffix(".txt.tmp")
    tmp.write_text(body)
    tmp.replace(UNIVERSE)
    _write_meta(status="OK", source=source, approved_source=SOURCE_URL,
                last_successful_refresh=_now(), constituent_count=len(syms),
                sha256=hashlib.sha256(body.encode()).hexdigest(),
                manual_additions="none — script is sole writer")
    print(f"OK: {len(syms)} constituents from {source}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
