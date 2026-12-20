"""Dynamic monitoring universe — generated, never configured by symbol.

Governance (21 Dec 2026, supersedes monitoring coverage): there is NO
permanent/favourite/pinned symbol list anywhere in production logic or
configuration. Candidates come only from dynamic sources (scanner
consensus, instrument master, approved providers). The monitoring
universe is generated each run from:
  1. top-ranked eligible candidates (rank order, transparent limit),
  2. open paper positions (monitored separately),
  3. explicitly authorised operational events (e.g. a fresh alert).
Config (config/monitoring.yaml, config/intraday.yaml) holds limits and
rules only — never symbols. Legacy symbol-list keys in any config are
ignored, never used as a fallback.
"""
from __future__ import annotations
import pathlib
import yaml
from .config import ROOT

DEFAULT_PATH = ROOT / "config" / "monitoring.yaml"

def _clean(symbols) -> list[str]:
    out = []
    for s in symbols or []:
        sym = str(s).strip().upper()
        if sym and sym not in out:
            out.append(sym)
    return out

def load_monitoring_rules(path=None, intraday: dict | None = None) -> dict:
    """Limits/rules only. Any symbol list found in config is ignored."""
    rules = {"max_tracked_candidate_symbols": 25, "max_position_symbols": 25,
             "max_event_symbols": 25, "selection": "rank_order",
             "remove_on_eligibility_failure": True}
    p = pathlib.Path(path) if path else DEFAULT_PATH
    if p.exists():
        data = yaml.safe_load(p.read_text()) or {}
        block = data.get("monitoring", data) or {}
        for k in rules:
            if k in block:
                rules[k] = block[k]
    if intraday:
        tracking = intraday.get("tracking") or {}
        for k in rules:
            if k in tracking:
                rules[k] = tracking[k]
    return rules

def dynamic_monitoring_universe(candidate_symbols, position_symbols=None,
                                event_symbols=None, rules: dict | None = None) -> dict:
    """Monitoring set from current candidates + positions + events.

    Candidates fill their limit in rank order; positions and events are
    tracked separately under their own limits and never displace ranked
    candidates. A symbol in several groups appears once, in the first.
    """
    rules = rules or load_monitoring_rules()
    candidates = _clean(candidate_symbols)[:int(rules["max_tracked_candidate_symbols"])]
    positions = [s for s in _clean(position_symbols) if s not in candidates]
    positions = positions[:int(rules["max_position_symbols"])]
    events = [s for s in _clean(event_symbols)
              if s not in candidates and s not in positions]
    events = events[:int(rules["max_event_symbols"])]
    return {"candidates": candidates, "positions": positions, "events": events,
            "combined": candidates + positions + events,
            "selection_rule": "rank_order candidates; positions/events separate limits"}

def select_tracked_symbols(candidate_symbols, position_symbols=None,
                           event_symbols=None, max_candidate_symbols: int = 25,
                           max_position_symbols: int = 25,
                           max_event_symbols: int = 25) -> dict:
    rules = {"max_tracked_candidate_symbols": max_candidate_symbols,
             "max_position_symbols": max_position_symbols,
             "max_event_symbols": max_event_symbols}
    return dynamic_monitoring_universe(candidate_symbols, position_symbols,
                                       event_symbols, rules)

def refresh_tracking(previous, candidate_symbols, position_symbols=None,
                     event_symbols=None, rules: dict | None = None) -> dict:
    """Recompute tracking from fresh discovery: new entrants are added,
    symbols no longer returned by any dynamic source (and not open
    positions) are removed — nothing is reintroduced by a fallback list."""
    current = dynamic_monitoring_universe(candidate_symbols, position_symbols,
                                          event_symbols, rules)
    prev = set(_clean((previous or {}).get("combined", [])))
    cur = set(current["combined"])
    current["added"] = [s for s in current["combined"] if s not in prev]
    current["removed"] = sorted(prev - cur)
    return current
