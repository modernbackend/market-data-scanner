#!/usr/bin/env python3
"""Machine-verifiable hardcoded-symbol audit (dynamic-universe governance).

Scans production source/config/scripts, scheduler prompt copies, tests and
docs. Reference equity set = current index-constituent universe data file
(data/universe/nifty200.txt) + formerly hardcoded symbols. Every uppercase
token matching the reference set is classified:

  equity_ticker        individual equity symbol (FAIL in production/crons)
  exchange_identifier  NSE / BSE as exchange metadata (BSE is also a listed
                       equity; context here is exchange usage only)
  index_identifier     benchmark index names (NIFTY..., SENSEX, VIX, and
                       constituent-looking words inside index names)
  synthetic_fixture    invented symbols in tests (DUALCO, SYNTHETF, ...)
  historical_document  docs/reports evidence, retained unrewritten
  universe_data        the constituent data file itself (governed data)

Also flags watchlist/permanent-list language in production and crons.
Exit 1 if any equity_ticker or watchlist language in production/crons.
Writes JSON evidence to docs/reports/hardcoded-symbol-audit-evidence.json
(--out to override). Scheduler prompts: ~/workspace/goals/*/crons/**/*.md
(read-only copies; --no-crons to skip, e.g. in staging trees).
"""
from __future__ import annotations
import argparse, datetime as dt, json, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
FORMER = {"GROWW", "KALYANKJIL", "BANKBARODA", "MEESHO", "RELIANCE", "NIFTYBEES"}
EXCHANGE = {"NSE", "BSE"}
INDEX_TOKENS = {"NIFTY", "BANKNIFTY", "SENSEX", "VIX", "MIDCAP", "SMALLCAP"}
INDEX_PHRASES = ["NIFTY OIL & GAS", "NIFTY CONSUMER DURABLES", "NIFTY 200",
                 "NIFTY 50", "BANK NIFTY", "NIFTY MIDCAP", "NIFTY SMALLCAP",
                 "INDIA VIX", "GIFT NIFTY"]
SYNTHETIC = {"DUALCO", "DUALCOIND", "SYNTHETF", "SYNTHCO", "NEWIPO", "SMECO",
             "T2TCO", "SURVCO", "NOISIN", "DUPCO", "AAA", "BBB", "ALPHA",
             "NEWCO", "TESTCO"}
TOKEN_RE = re.compile(r"\b[A-Z][A-Z0-9&.-]{1,19}\b")
WATCH_RE = re.compile(r"permanent[ _-]?(watchlist|list)|watchlist|pinned stock|favourite stock|favorite stock", re.I)


def classify(token: str, line: str, area: str, fname: str = "") -> str:
    if fname == "audit_hardcoded_symbols.py" or "FORMER" in line:
        return "audit_denylist"  # the audit's own search terms, not logic
    if area == "historical":
        return "historical_document"
    if area == "tests" and token in SYNTHETIC:
        return "synthetic_fixture"
    if token in EXCHANGE:
        return "exchange_identifier"
    if token in INDEX_TOKENS or any(p in line.upper() for p in INDEX_PHRASES):
        return "index_identifier"
    return "equity_ticker"


def scan_file(p: pathlib.Path, area: str, reference: set[str], findings: list) -> None:
    try:
        lines = p.read_text(errors="ignore").splitlines()
    except OSError:
        return
    for i, line in enumerate(lines, 1):
        for tok in sorted(set(TOKEN_RE.findall(line)) & reference):
            findings.append({"file": str(p), "line": i, "token": tok,
                             "area": area, "class": classify(tok, line, area, p.name),
                             "text": line.strip()[:160]})
        if area in ("production", "scheduler") and p.name != "audit_hardcoded_symbols.py" and WATCH_RE.search(line):
            # Negated governance statements ("no watchlist") are compliant.
            if re.search(r"\b(no|never|not|remove|removed|without)\b[^.]{0,40}(watchlist|permanent)", line, re.I):
                continue
            findings.append({"file": str(p), "line": i, "token": "WATCHLIST_LANGUAGE",
                             "area": area, "class": "equity_ticker",
                             "text": line.strip()[:160]})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs/reports/hardcoded-symbol-audit-evidence.json"))
    ap.add_argument("--no-crons", action="store_true")
    args = ap.parse_args()
    universe = ROOT / "data/universe/nifty200.txt"
    constituents = {l.strip() for l in universe.read_text().splitlines() if l.strip()} \
        if universe.exists() else set()
    reference = constituents | FORMER | SYNTHETIC | EXCHANGE | INDEX_TOKENS
    findings: list = []
    areas = {"production": [ROOT / "src", ROOT / "config", ROOT / "scripts"],
             "tests": [ROOT / "tests"],
             "historical": [ROOT / "docs", ROOT / "reports"]}
    for area, bases in areas.items():
        for base in bases:
            if not base.exists():
                continue
            for p in sorted(base.rglob("*")):
                if p.is_file() and p.suffix in (".py", ".yaml", ".yml", ".json", ".md", ".txt") \
                        and "__pycache__" not in str(p) \
                        and p.name != "hardcoded-symbol-audit-evidence.json":
                    scan_file(p, area, reference, findings)
    cron_files = []
    if not args.no_crons:
        goals = ROOT.parent / "goals"
        if goals.exists():
            cron_files = sorted(goals.glob("*/crons/**/*.md"))
            for p in cron_files:
                scan_file(p, "scheduler", reference, findings)
    try:
        commit = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                         text=True).strip()
    except Exception:
        commit = "unknown"
    from collections import Counter
    counts = Counter((f["area"], f["class"]) for f in findings)
    failures = [f for f in findings if f["class"] == "equity_ticker"
                and f["area"] in ("production", "scheduler")]
    evidence = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "commit": commit,
        "reference_equity_set_size": len(constituents | FORMER),
        "scheduler_prompt_files_scanned": [str(p) for p in cron_files],
        "counts_by_area_class": {f"{a}/{c}": n for (a, c), n in sorted(counts.items())},
        "production_equity_ticker_failures": failures,
        "verdict": "PASS" if not failures else "FAIL",
        "findings": findings,
    }
    pathlib.Path(args.out).write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"commit {commit}")
    for k, n in sorted(counts.items()):
        print(f"  {k[0]}/{k[1]}: {n}")
    print(f"verdict {evidence['verdict']} ({len(failures)} production/scheduler equity-ticker findings)")
    print(f"evidence: {args.out}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
