"""Catalyst model (Phase 3.1): exchange filings first, sentiment last.

Ingestion interface accepts manual/official files only (JSON/CSV the user
downloaded from NSE/BSE or a company filing) — no scraping, no login
automation, no paywall bypass. Classification is positive / negative /
conditional with the matched terms as evidence; conditional wins whenever
approval/pending language or mixed signals appear. Sentiment NEVER
generates a BUY (or any trade label): output action is INFORMATION_ONLY.
"""
from __future__ import annotations

import csv
import dataclasses
import datetime as _dt
import hashlib
import json
import pathlib
import re

SOURCE_PRIORITY = {"exchange_filing": 0, "company_filing": 1,
                   "official_release": 2, "press": 3, "manual_note": 4}

POSITIVE_TERMS = ("order win", "contract awarded", "profit rises",
                  "profit jumps", "revenue growth", "buyback", "dividend",
                  "expansion", "capacity addition", "debt reduction",
                  "upgrade", "record high", "approval received",
                  "licence granted", "license granted")
NEGATIVE_TERMS = ("profit falls", "net loss", "resignation", "fraud",
                  "default", "downgrade", "penalty", "show cause",
                  "pledge increase", "auditor qualified", "recall",
                  "plant shutdown", "guidance cut", "order cancelled")
CONDITIONAL_TERMS = ("subject to", "pending approval", "awaiting approval",
                     "proposed", "plans to", "intends to", "mou",
                     "memorandum of understanding", "if approved",
                     "shareholder approval", "regulatory approval")


@dataclasses.dataclass
class Catalyst:
    company: str
    headline: str
    source: str
    published_at: _dt.datetime
    symbol: str = ""
    isin: str = ""
    source_type: str = "manual_note"   # see SOURCE_PRIORITY
    reference: str = ""                # file name / URL as supplied
    summary: str = ""
    classification: str = ""           # POSITIVE|NEGATIVE|CONDITIONAL|NEUTRAL
    evidence_terms: list = dataclasses.field(default_factory=list)
    action_label: str = "INFORMATION_ONLY"   # sentiment never yields BUY

    @property
    def content_hash(self) -> str:
        norm = re.sub(r"[^a-z0-9]+", " ",
                      f"{self.company} {self.headline}".lower()).strip()
        return hashlib.sha256(norm.encode()).hexdigest()

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["published_at"] = self.published_at.isoformat()
        d["content_hash"] = self.content_hash
        return d


def classify_catalyst(c: Catalyst) -> Catalyst:
    text = f"{c.headline} {c.summary}".lower()
    pos = [t for t in POSITIVE_TERMS if t in text]
    neg = [t for t in NEGATIVE_TERMS if t in text]
    cond = [t for t in CONDITIONAL_TERMS if t in text]
    c.evidence_terms = pos + neg + cond
    if cond or (pos and neg):
        c.classification = "CONDITIONAL"
    elif pos:
        c.classification = "POSITIVE"
    elif neg:
        c.classification = "NEGATIVE"
    else:
        c.classification = "NEUTRAL"
    c.action_label = "INFORMATION_ONLY"
    return c


def dedupe_catalysts(items: list[Catalyst]) -> list[Catalyst]:
    """Dedup by content hash, and by company+timestamp (same event filed
    twice with reworded headline). Filings-first copy is kept."""
    kept: dict[str, Catalyst] = {}
    seen_company_ts: dict[tuple, str] = {}
    for c in rank_filings_first(items):
        key = c.content_hash
        ct_key = ((c.isin or c.symbol or c.company.lower()),
                  c.published_at.replace(second=0, microsecond=0))
        if key in kept or ct_key in seen_company_ts:
            continue
        kept[key] = c
        seen_company_ts[ct_key] = key
    return rank_filings_first(list(kept.values()))


def rank_filings_first(items: list[Catalyst]) -> list[Catalyst]:
    return sorted(items, key=lambda c: (
        SOURCE_PRIORITY.get(c.source_type, 99),
        -c.published_at.timestamp()))


def _parse_dt(v) -> _dt.datetime:
    if isinstance(v, _dt.datetime):
        return v
    return _dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def load_manual_file(path) -> list[Catalyst]:
    """Load a manually downloaded official/manual JSON or CSV file.
    Required fields: company, headline, source, published_at. This is the
    only ingestion path: no network access happens here."""
    p = pathlib.Path(path)
    if p.suffix.lower() == ".json":
        rows = json.loads(p.read_text())
        if isinstance(rows, dict):
            rows = rows.get("catalysts", [])
    elif p.suffix.lower() == ".csv":
        with p.open(newline="") as f:
            rows = list(csv.DictReader(f))
    else:
        raise ValueError("manual catalyst file must be .json or .csv")
    out = []
    for r in rows:
        missing = [k for k in ("company", "headline", "source",
                               "published_at") if not r.get(k)]
        if missing:
            raise ValueError(f"catalyst row missing {missing}: {r}")
        out.append(classify_catalyst(Catalyst(
            company=r["company"], headline=r["headline"], source=r["source"],
            published_at=_parse_dt(r["published_at"]),
            symbol=r.get("symbol", ""), isin=r.get("isin", ""),
            source_type=r.get("source_type", "manual_note"),
            reference=r.get("reference", p.name),
            summary=r.get("summary", ""))))
    return dedupe_catalysts(out)
