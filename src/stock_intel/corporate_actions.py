"""Corporate-action adjustment framework (Phase 3.1).

Raw bars are never mutated and adjustment is never silent: an adjusted
series exists only when a caller explicitly calls adjust_series() with
adjustment records, and the output carries full provenance (source,
ex-date, type, factor, as-of). Point-in-time: with as_of set, only
actions with ex-date <= as_of are applied, so a historical replay cannot
see adjustments that were not yet effective. market_data.CorporateAction
remains the stored record type; AdjustmentRecord here is the priced
factor derived from such a record/filing.

Factor convention: pre-ex-date prices are multiplied by `factor`
(e.g. 2-for-1 split or 1:1 bonus -> 0.5); volume is divided by factor
for split/bonus. Rights/merger factors depend on terms, so they must be
supplied explicitly — no formula is invented for them.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt

from .india import Bar, coerce_bars

ACTION_TYPES = {"SPLIT", "BONUS", "RIGHTS", "MERGER", "DIVIDEND", "OTHER"}
_VOLUME_ADJUSTING = {"SPLIT", "BONUS"}


@dataclasses.dataclass(frozen=True)
class AdjustmentRecord:
    ex_date: _dt.date
    action_type: str
    factor: float                 # price multiplier for pre-ex bars
    source: str                   # filing/exchange reference, required
    symbol: str = ""
    isin: str = ""
    description: str = ""

    def __post_init__(self):
        if self.action_type not in ACTION_TYPES:
            raise ValueError(f"unknown action_type {self.action_type!r}")
        if self.factor <= 0:
            raise ValueError("adjustment factor must be positive")
        if not self.source:
            raise ValueError("adjustment record requires a source "
                             "(no silent adjustment)")


def split_factor(new_shares: float, old_shares: float) -> float:
    """2-for-1 split: split_factor(2, 1) = 0.5."""
    if new_shares <= 0 or old_shares <= 0:
        raise ValueError("share counts must be positive")
    return old_shares / new_shares


def bonus_factor(bonus_shares: float, held_shares: float) -> float:
    """1:1 bonus: bonus_factor(1, 1) = 0.5; 1:2 bonus -> 2/3."""
    if bonus_shares < 0 or held_shares <= 0:
        raise ValueError("held_shares > 0, bonus_shares >= 0")
    return held_shares / (held_shares + bonus_shares)


def record_from_terms(*, ex_date, action_type, source, symbol="", isin="",
                      description="", split_new=None, split_old=None,
                      bonus_new=None, bonus_held=None,
                      supplied_factor=None) -> AdjustmentRecord:
    """Build a record from stated terms. RIGHTS/MERGER/DIVIDEND/OTHER
    require supplied_factor from the filing terms."""
    if action_type == "SPLIT" and split_new and split_old:
        factor = split_factor(split_new, split_old)
    elif action_type == "BONUS" and bonus_new is not None and bonus_held:
        factor = bonus_factor(bonus_new, bonus_held)
    elif supplied_factor:
        factor = supplied_factor
    else:
        raise ValueError(
            f"{action_type} adjustment needs explicit terms/factor from "
            "the filing; none is invented")
    return AdjustmentRecord(ex_date=ex_date, action_type=action_type,
                            factor=factor, source=source, symbol=symbol,
                            isin=isin, description=description)


@dataclasses.dataclass
class AdjustedSeries:
    raw_bars: list[Bar]
    adjusted_bars: list[Bar]
    applied_records: list[dict]
    as_of: str | None
    adjustment_status: str = "ADJUSTED_EXPLICIT"

    def to_dict(self) -> dict:
        return {"adjustment_status": self.adjustment_status,
                "as_of": self.as_of,
                "applied_records": self.applied_records,
                "raw_bars": [dataclasses.asdict(b) for b in self.raw_bars],
                "adjusted_bars": [dataclasses.asdict(b)
                                  for b in self.adjusted_bars]}


def adjust_series(raw_bars, records: list[AdjustmentRecord], *,
                  as_of: _dt.date | None = None) -> AdjustedSeries:
    """Explicitly adjust pre-ex-date bars. Cumulative: a bar before two
    ex-dates gets both factors. Raw input is preserved untouched."""
    raw = coerce_bars(raw_bars)
    applicable = [r for r in records
                  if as_of is None or r.ex_date <= as_of]
    adjusted = []
    for b in raw:
        price_factor, volume_factor = 1.0, 1.0
        for r in applicable:
            if b.day < r.ex_date:
                price_factor *= r.factor
                if r.action_type in _VOLUME_ADJUSTING:
                    volume_factor *= r.factor
        adjusted.append(Bar(
            ts=b.ts, open=b.open * price_factor, high=b.high * price_factor,
            low=b.low * price_factor, close=b.close * price_factor,
            volume=b.volume / volume_factor if volume_factor else b.volume,
            symbol=b.symbol, completed=b.completed))
    return AdjustedSeries(
        raw_bars=raw, adjusted_bars=adjusted,
        applied_records=[{**dataclasses.asdict(r),
                          "ex_date": r.ex_date.isoformat()}
                         for r in applicable],
        as_of=as_of.isoformat() if as_of else None)


def detect_discontinuities(raw_bars, *, threshold_pct: float = 20.0,
                           records: list[AdjustmentRecord] | None = None
                           ) -> list[dict]:
    """Flag overnight moves beyond threshold that no adjustment record
    explains: suspect corporate action or data error. Explained jumps
    (record ex-date = that session) are reported as explained, not hidden.
    A flag is a question, not a conclusion: genuine circuit moves exist."""
    bars = coerce_bars(raw_bars)
    explained_dates = {r.ex_date for r in (records or [])}
    flags = []
    for prev, cur in zip(bars, bars[1:]):
        if prev.close <= 0:
            continue
        move = (cur.open / prev.close - 1) * 100
        if abs(move) >= threshold_pct:
            explained = cur.day in explained_dates
            flags.append({
                "date": str(cur.day), "prev_close": prev.close,
                "open": cur.open, "gap_pct": round(move, 2),
                "status": "EXPLAINED_BY_RECORD" if explained
                          else "SUSPECT_UNEXPLAINED",
                "note": ("adjustment record exists for this ex-date"
                         if explained else
                         "possible unrecorded corporate action or data "
                         "error; verify against exchange filing before "
                         "using this series for returns/RS")})
    return flags
