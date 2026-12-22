"""Exchange EOD ingestion, normalisation, quality and reconciliation
(V2 Phase 2, broker-independent).

Formats supported:
- UDiFF bhavcopy (NSE + BSE, current): TradDt, ISIN, TckrSymb, SctySrs,
  FinInstrmId (BSE scrip code), OpnPric/HghPric/LwPric/ClsPric,
  TtlTradgVol, TtlTrfVal, delivery columns when present.
- Legacy NSE bhavcopy: SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,TOTTRDQTY,
  TOTTRDVAL,TIMESTAMP,ISIN (+ delivery variants DELIV_QTY/DELIV_PER).
- Legacy BSE bhavcopy: SC_CODE,SC_NAME,SC_GROUP,OPEN,HIGH,LOW,CLOSE,
  NO_OF_SHRS,NET_TURNOV (+ ISIN_CODE in the ISIN variant).
- Generic CSV OHLCV (date,symbol/isin,open,high,low,close,volume).

Identity is ISIN (Phase 1 master). Symbol alone never merges
instruments. Missing-ISIN bars are stored flagged and non-tradable.
Invalid bars are quarantined (counted + quality event), never silently
dropped or repaired. Corporate actions are recorded with an explicit
adjustment status; prices are never silently adjusted.

Fetch policy: official public files only, one polite request, stop the
provider on 403/429 and log the failure. Manual file ingestion is a
first-class path. No undocumented endpoints.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt
import io
import pathlib
import re
import urllib.error
import urllib.request
import zipfile

import pandas as pd

from . import market_store as store
from .instruments import ISIN_RE
from .market_data import (CorporateAction, DataStatus, ExchangeDataProvider,
                          MarketDataProvider, OHLCVBar, ProviderUnavailable,
                          Quote)

NSE_BHAVCOPY_URL = ("https://nsearchives.nseindia.com/content/cm/"
                    "BhavCopy_NSE_CM_0_0_0_{yyyymmdd}_F_0000.csv.zip")
BSE_BHAVCOPY_URL = ("https://www.bseindia.com/download/BhavCopy/Equity/"
                    "BhavCopy_BSE_CM_0_0_0_{yyyymmdd}_F_0000.CSV")
_UA = "Mozilla/5.0 (compatible; Muse stock-intelligence research; personal use)"


def _norm(h: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(h).upper())


def _read_frame(source) -> pd.DataFrame:
    """Path / bytes / text / zip path -> DataFrame with normalised headers."""
    if isinstance(source, pathlib.Path) or (
            isinstance(source, str) and "\n" not in source
            and len(source) < 512 and pathlib.Path(source).exists()):
        p = pathlib.Path(source)
        if p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                names = [n for n in z.namelist() if n.lower().endswith(".csv")]
                if not names:
                    raise ValueError(f"no CSV inside {p.name}")
                raw = z.read(names[0])
            df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False)
        else:
            df = pd.read_csv(p, dtype=str, keep_default_na=False)
    elif isinstance(source, bytes):
        df = pd.read_csv(io.BytesIO(source), dtype=str, keep_default_na=False)
    else:
        df = pd.read_csv(io.StringIO(str(source)), dtype=str,
                         keep_default_na=False)
    df.columns = [_norm(c) for c in df.columns]
    return df


def _col(df, aliases):
    for a in aliases:
        if a in df.columns:
            return df[a]
    return pd.Series([""] * len(df), index=df.index)


def _f(v) -> float | None:
    try:
        s = str(v).strip().replace(",", "")
        return float(s) if s not in ("", "-", "nan") else None
    except (TypeError, ValueError):
        return None


def _date(v) -> _dt.date | None:
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%d/%m/%Y", "%Y%m%d",
                "%d-%m-%Y"):
        try:
            return _dt.datetime.strptime(
                s.title() if "%b" in fmt else s, fmt).date()
        except ValueError:
            continue
    return None


# --- Validation / quality -----------------------------------------------------

def validate_bar(b: OHLCVBar) -> list[str]:
    """Return quarantine reasons; empty list = valid."""
    reasons = []
    for name, v in (("open", b.open), ("high", b.high),
                    ("low", b.low), ("close", b.close)):
        if v is None or v <= 0:
            reasons.append(f"nonpositive_{name}")
    if not reasons:
        if b.high < max(b.open, b.close, b.low):
            reasons.append("invalid_high")
        if b.low > min(b.open, b.close, b.high):
            reasons.append("invalid_low")
        if b.high < b.low:
            reasons.append("high_below_low")
    if b.volume is None or b.volume < 0:
        reasons.append("negative_volume")
    if b.turnover is not None and b.turnover < 0:
        reasons.append("negative_turnover")
    if b.delivery_pct is not None and not (0 <= b.delivery_pct <= 100):
        reasons.append("delivery_pct_out_of_range")
    if b.delivery_qty is not None and b.volume is not None \
            and b.delivery_qty > b.volume:
        reasons.append("delivery_exceeds_volume")
    return reasons


@dataclasses.dataclass
class IngestResult:
    bars: list[OHLCVBar] = dataclasses.field(default_factory=list)
    quarantined: list[tuple[dict, list[str]]] = dataclasses.field(
        default_factory=list)
    rows_seen: int = 0
    format_detected: str = ""

    @property
    def summary(self) -> dict:
        return {"rows_seen": self.rows_seen, "bars": len(self.bars),
                "quarantined": len(self.quarantined),
                "format": self.format_detected,
                "missing_isin": sum(1 for b in self.bars if not b.isin),
                "instruments": len({b.identity_key for b in self.bars})}


def _make_bar(*, exchange, source, retrieved_at, run_id, trading_date,
              isin, symbol, code, series, o, h, l, c, volume, turnover,
              delivery_qty=None, delivery_pct=None,
              status=DataStatus.VERIFIED) -> OHLCVBar:
    isin = (isin or "").strip().upper()
    flags = []
    if not ISIN_RE.match(isin):
        flags.append("missing_isin")
        isin = ""
        if status == DataStatus.VERIFIED:
            status = DataStatus.UNVERIFIED
    return OHLCVBar(
        exchange=exchange, trading_date=trading_date, open=o, high=h, low=l,
        close=c, volume=volume, source=source, retrieved_at=retrieved_at,
        isin=isin, symbol=(symbol or "").strip().upper(),
        security_code=str(code or "").strip(), series=(series or "").strip().upper(),
        turnover=turnover, delivery_qty=delivery_qty,
        delivery_pct=delivery_pct, status=status, run_id=run_id,
        flags=tuple(flags))


def parse_bhavcopy(source, *, exchange: str, source_name: str,
                   retrieved_at: _dt.datetime, run_id: str = "",
                   default_date: _dt.date | None = None) -> IngestResult:
    """Parse UDiFF or legacy bhavcopy (either exchange) into canonical
    bars. Invalid rows are quarantined with reasons, never repaired."""
    df = _read_frame(source)
    cols = set(df.columns)
    result = IngestResult(rows_seen=len(df))
    udiff = {"TRADDT", "ISIN", "OPNPRIC", "CLSPRIC"} <= cols
    legacy_nse = {"SYMBOL", "OPEN", "CLOSE", "TOTTRDQTY"} <= cols
    legacy_bse = {"SCCODE", "OPEN", "CLOSE"} <= cols
    generic = {"OPEN", "HIGH", "LOW", "CLOSE"} <= cols and \
        bool(cols & {"DATE", "TRADINGDATE", "TIMESTAMP"})
    if not (udiff or legacy_nse or legacy_bse or generic):
        raise ValueError(
            f"unrecognised EOD format for {exchange}: columns={sorted(cols)}")
    result.format_detected = ("udiff" if udiff else
                              "legacy_nse" if legacy_nse else
                              "legacy_bse" if legacy_bse else "generic_csv")
    # Fast path (Phase 3 backfill): column-list zip instead of iterrows
    # for the UDiFF format; semantics identical, fixture-tested.
    if udiff:
        cols_data = {c: df[c].tolist() for c in df.columns}
        def _g(name, i):
            col = cols_data.get(name)
            return col[i] if col is not None else None
        for i in range(len(df)):
            tdate = _date(_g("TRADDT", i)) or default_date
            isin, symbol = _g("ISIN", i), _g("TCKRSYMB", i)
            code = _g("FININSTRMID", i) if exchange == "BSE" else ""
            series = _g("SCTYSRS", i)
            o, h, l, c = (_f(_g("OPNPRIC", i)), _f(_g("HGHPRIC", i)),
                          _f(_g("LWPRIC", i)), _f(_g("CLSPRIC", i)))
            vol, turn = _f(_g("TTLTRADGVOL", i)), _f(_g("TTLTRFVAL", i))
            dq = _f(_g("DELIVERYQTY", i)) or _f(_g("DLVRYQTY", i))
            dp = _f(_g("DELIVERYPCT", i)) or _f(_g("DLVRYPCT", i))
            raw = {"symbol": symbol, "isin": isin, "code": code,
                   "trading_date": str(tdate)}
            if tdate is None or None in (o, h, l, c, vol):
                result.quarantined.append((raw, ["missing_required_fields"]))
                continue
            bar = _make_bar(exchange=exchange, source=source_name,
                            retrieved_at=retrieved_at, run_id=run_id,
                            trading_date=tdate, isin=isin, symbol=symbol,
                            code=code, series=series, o=o, h=h, l=l, c=c,
                            volume=vol, turnover=turn, delivery_qty=dq,
                            delivery_pct=dp)
            reasons = validate_bar(bar)
            if reasons:
                result.quarantined.append((raw, reasons))
            else:
                result.bars.append(bar)
        seen, deduped = set(), []
        for b in result.bars:
            key = (b.exchange, b.identity_key, b.trading_date, b.interval)
            if key in seen:
                result.quarantined.append(
                    ({"symbol": b.symbol, "isin": b.isin,
                      "trading_date": str(b.trading_date)}, ["duplicate_bar"]))
            else:
                seen.add(key); deduped.append(b)
        result.bars = deduped
        return result
    for _, r in df.iterrows():
        if udiff:
            tdate = _date(r.get("TRADDT")) or default_date
            isin, symbol = r.get("ISIN"), r.get("TCKRSYMB")
            code = r.get("FININSTRMID") if exchange == "BSE" else ""
            series = r.get("SCTYSRS")
            o, h, l, c = (_f(r.get("OPNPRIC")), _f(r.get("HGHPRIC")),
                          _f(r.get("LWPRIC")), _f(r.get("CLSPRIC")))
            vol, turn = _f(r.get("TTLTRADGVOL")), _f(r.get("TTLTRFVAL"))
            dq = _f(r.get("DELIVERYQTY")) or _f(r.get("DLVRYQTY"))
            dp = _f(r.get("DELIVERYPCT")) or _f(r.get("DLVRYPCT"))
        elif legacy_nse:
            tdate = _date(r.get("TIMESTAMP")) or _date(r.get("DATE")) \
                or default_date
            isin, symbol, code = r.get("ISIN"), r.get("SYMBOL"), ""
            series = r.get("SERIES")
            o, h, l, c = (_f(r.get("OPEN")), _f(r.get("HIGH")),
                          _f(r.get("LOW")), _f(r.get("CLOSE")))
            vol, turn = _f(r.get("TOTTRDQTY")), _f(r.get("TOTTRDVAL"))
            dq, dp = _f(r.get("DELIVQTY")), _f(r.get("DELIVPER"))
        elif legacy_bse:
            tdate = _date(r.get("TRADINGDATE")) or _date(r.get("DATE")) \
                or default_date
            isin = r.get("ISINCODE") or r.get("ISIN")
            symbol, code = r.get("SCNAME"), r.get("SCCODE")
            series = r.get("SCGROUP")
            o, h, l, c = (_f(r.get("OPEN")), _f(r.get("HIGH")),
                          _f(r.get("LOW")), _f(r.get("CLOSE")))
            vol, turn = _f(r.get("NOOFSHRS")), _f(r.get("NETTURNOV"))
            dq = dp = None
        else:  # generic CSV
            tdate = _date(r.get("DATE")) or _date(r.get("TRADINGDATE")) \
                or _date(r.get("TIMESTAMP")) or default_date
            isin = r.get("ISIN")
            symbol = r.get("SYMBOL") or r.get("TICKER")
            code = r.get("SECURITYCODE") or r.get("SCRIPCODE") or ""
            series = r.get("SERIES") or r.get("GROUP") or ""
            o, h, l, c = (_f(r.get("OPEN")), _f(r.get("HIGH")),
                          _f(r.get("LOW")), _f(r.get("CLOSE")))
            vol = _f(r.get("VOLUME")) or _f(r.get("QTY"))
            turn = _f(r.get("TURNOVER")) or _f(r.get("VALUE"))
            dq = _f(r.get("DELIVERYQTY"))
            dp = _f(r.get("DELIVERYPCT"))
        raw = {"symbol": symbol, "isin": isin, "code": code,
               "trading_date": str(tdate)}
        if tdate is None or None in (o, h, l, c, vol):
            result.quarantined.append((raw, ["missing_required_fields"]))
            continue
        bar = _make_bar(exchange=exchange, source=source_name,
                        retrieved_at=retrieved_at, run_id=run_id,
                        trading_date=tdate, isin=isin, symbol=symbol,
                        code=code, series=series, o=o, h=h, l=l, c=c,
                        volume=vol, turnover=turn, delivery_qty=dq,
                        delivery_pct=dp)
        reasons = validate_bar(bar)
        if reasons:
            result.quarantined.append((raw, reasons))
        else:
            result.bars.append(bar)
    # Duplicate bars within one file: keep first, quarantine the rest.
    seen, deduped = set(), []
    for b in result.bars:
        key = (b.exchange, b.identity_key, b.trading_date, b.interval)
        if key in seen:
            result.quarantined.append(
                ({"symbol": b.symbol, "isin": b.isin,
                  "trading_date": str(b.trading_date)}, ["duplicate_bar"]))
        else:
            seen.add(key)
            deduped.append(b)
    result.bars = deduped
    return result


def parse_corporate_actions(source, *, exchange: str, source_name: str,
                            retrieved_at: _dt.datetime,
                            run_id: str = "") -> list[CorporateAction]:
    """Generic corporate-action CSV: symbol/isin, type/purpose, ex_date,
    record_date, ratio/amount. Adjustment is recorded, never applied
    silently to stored bars (adjustment_status stays UNADJUSTED)."""
    df = _read_frame(source)
    out = []
    for _, r in df.iterrows():
        isin = str(_col(df, ["ISIN"]).iloc[0] if False else
                   r.get("ISIN") or r.get("ISINCODE") or "").strip().upper()
        out.append(CorporateAction(
            exchange=exchange,
            action_type=str(r.get("ACTIONTYPE") or r.get("TYPE") or
                            r.get("PURPOSE") or "OTHER").strip().upper(),
            source=source_name, retrieved_at=retrieved_at,
            isin=isin if ISIN_RE.match(isin) else "",
            symbol=str(r.get("SYMBOL") or "").strip().upper(),
            security_code=str(r.get("SCCODE") or r.get("SCRIPCODE") or ""),
            ex_date=_date(r.get("EXDATE")), record_date=_date(
                r.get("RECORDDATE")),
            ratio_or_amount=_f(r.get("RATIO")) or _f(r.get("AMOUNT")) or
            _f(r.get("RATIOORAMOUNT")),
            description=str(r.get("DESCRIPTION") or r.get("PURPOSE") or ""),
            status=DataStatus.VERIFIED if ISIN_RE.match(isin)
            else DataStatus.UNVERIFIED, run_id=run_id))
    return out


# --- Reconciliation / calendar ------------------------------------------------

def reconcile_cross_exchange(bars: list[OHLCVBar], *,
                             tolerance_pct: float = 1.0) -> list[dict]:
    """Same ISIN + date on NSE and BSE: closes should broadly agree.
    Material disagreement -> DISCREPANCY event dicts; such observations
    must not be treated as VERIFIED downstream."""
    by_key: dict[tuple, dict[str, OHLCVBar]] = {}
    for b in bars:
        if b.isin:
            by_key.setdefault((b.isin, b.trading_date), {})[b.exchange] = b
    events = []
    for (isin, tdate), per_ex in sorted(by_key.items()):
        if len(per_ex) < 2:
            continue
        closes = {ex: b.close for ex, b in per_ex.items()}
        vals = list(closes.values())
        spread_pct = (max(vals) - min(vals)) / min(vals) * 100 if min(vals) else 0
        if spread_pct > tolerance_pct:
            events.append({
                "isin": isin, "trading_date": tdate.isoformat(),
                "event_type": "cross_exchange_discrepancy",
                "material": True, "spread_pct": round(spread_pct, 3),
                "closes": closes,
                "detail": f"close spread {spread_pct:.2f}% > "
                          f"{tolerance_pct}% tolerance; status DISCREPANCY, "
                          "not VERIFIED"})
    return events


def trading_days(start: _dt.date, end: _dt.date,
                 holidays: set[_dt.date] | None = None) -> list[_dt.date]:
    holidays = holidays or set()
    days, d = [], start
    while d <= end:
        if d.weekday() < 5 and d not in holidays:
            days.append(d)
        d += _dt.timedelta(days=1)
    return days


def missing_bars(bars: list[OHLCVBar], *, start: _dt.date, end: _dt.date,
                 holidays: set[_dt.date] | None = None) -> dict[str, list[str]]:
    """Per-identity missing trading days in [start,end]. A missing bar
    can be a suspension/no-trade day — reported, never filled."""
    expected = set(trading_days(start, end, holidays))
    have: dict[str, set] = {}
    for b in bars:
        have.setdefault(b.identity_key, set()).add(b.trading_date)
    return {k: sorted(d.isoformat() for d in expected - v)
            for k, v in have.items() if expected - v}


def match_to_master(bars: list[OHLCVBar],
                    master_isins: set[str]) -> dict:
    """Match bars to the Phase 1 instrument master by ISIN only."""
    matched = [b for b in bars if b.isin and b.isin in master_isins]
    unmatched = [b for b in bars if b.isin and b.isin not in master_isins]
    return {"matched_bars": len(matched),
            "matched_instruments": len({b.isin for b in matched}),
            "unmatched_bars": len(unmatched),
            "unmatched_instruments": len({b.isin for b in unmatched}),
            "missing_isin_bars": sum(1 for b in bars if not b.isin),
            "unmatched_sample": sorted({b.isin for b in unmatched})[:10]}


# --- Providers ------------------------------------------------------------------

class _ExchangeEodProvider(ExchangeDataProvider):
    exchange = ""
    url_template = ""

    def __init__(self, con=None, raw_dir: pathlib.Path | None = None):
        self.con = con
        self.raw_dir = raw_dir

    def ingest_eod_file(self, path, *, source_url: str = "",
                        retrieved_at: _dt.datetime | None = None,
                        master_isins: set[str] | None = None) -> dict:
        retrieved_at = retrieved_at or _dt.datetime.now(_dt.timezone.utc)
        path = pathlib.Path(path)
        source_name = f"{self.exchange.lower()}_bhavcopy_file"
        run_id = ""
        if self.con is not None:
            run_id = store.start_run(
                self.con, source=source_name, exchange=self.exchange,
                dataset="equity_eod_bhavcopy", source_url=source_url,
                file_name=path.name)
        try:
            result = parse_bhavcopy(
                path, exchange=self.exchange, source_name=source_name,
                retrieved_at=retrieved_at, run_id=run_id)
        except Exception as exc:
            if self.con is not None:
                store.finish_run(self.con, run_id, status="FAILED",
                                 detail=f"{type(exc).__name__}: {exc}")
                store.log_quality_event(
                    self.con, run_id=run_id, exchange=self.exchange,
                    event_type="ingestion_failed", severity="error",
                    material=True, detail=str(exc))
            raise
        summary = result.summary
        summary.update({"exchange": self.exchange, "run_id": run_id,
                        "source_url": source_url,
                        "retrieved_at": retrieved_at.isoformat()})
        dates = sorted({b.trading_date.isoformat() for b in result.bars})
        summary["trading_dates"] = dates
        if master_isins is not None:
            summary["master_match"] = match_to_master(result.bars,
                                                      master_isins)
        if self.con is not None:
            if self.raw_dir is not None:
                summary["raw_file"] = store.retain_raw_file(
                    self.con, path, raw_dir=self.raw_dir,
                    exchange=self.exchange, dataset="equity_eod_bhavcopy",
                    trading_date=dates[0] if len(dates) == 1 else "",
                    source_url=source_url,
                    retrieved_at=retrieved_at.isoformat(), run_id=run_id)
            summary["storage"] = store.store_bars(self.con, result.bars,
                                                  run_id=run_id)
            for raw, reasons in result.quarantined:
                store.log_quality_event(
                    self.con, run_id=run_id, exchange=self.exchange,
                    isin=str(raw.get("isin") or ""),
                    symbol=str(raw.get("symbol") or ""),
                    trading_date=str(raw.get("trading_date") or ""),
                    event_type="bar_quarantined", severity="warning",
                    material=False, detail=",".join(reasons))
            store.finish_run(
                self.con, run_id,
                status="OK" if not result.quarantined else "PARTIAL",
                rows_seen=result.rows_seen,
                rows_stored=summary["storage"]["inserted"],
                rows_quarantined=len(result.quarantined),
                file_sha256=summary.get("raw_file", {}).get(
                    "file_sha256", ""),
                detail=f"format={result.format_detected}")
        summary["_bars"] = result.bars
        summary["_quarantined"] = result.quarantined
        return summary

    def fetch_eod(self, day: _dt.date, *, raw_dir) -> dict:
        """One polite request to the official public file. 403/429 stops
        this provider: logged, raised, never retried or evaded."""
        url = self.url_template.format(yyyymmdd=day.strftime("%Y%m%d"))
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
        except urllib.error.HTTPError as exc:
            detail = f"HTTP {exc.code} from official {self.exchange} file"
            if self.con is not None:
                store.log_failed_run(
                    self.con, source=f"{self.exchange.lower()}_bhavcopy_fetch",
                    exchange=self.exchange, dataset="equity_eod_bhavcopy",
                    detail=detail + "; provider stopped, manual file "
                    "ingestion required", source_url=url,
                    status="BLOCKED" if exc.code in (403, 429) else "FAILED")
            raise ProviderUnavailable(detail) from exc
        raw_dir = pathlib.Path(raw_dir)
        raw_dir.mkdir(parents=True, exist_ok=True)
        name = url.rsplit("/", 1)[-1]
        tmp = raw_dir / name
        if not tmp.exists():
            tmp.write_bytes(data)
        return self.ingest_eod_file(
            tmp, source_url=url,
            retrieved_at=_dt.datetime.now(_dt.timezone.utc))

    # MarketDataProvider surface: EOD files only in Phase 2.
    def fetch_ohlcv(self, *, exchange, start, end, isin="", symbol="",
                    interval="1d") -> list[OHLCVBar]:
        if self.con is None or interval != "1d":
            raise ProviderUnavailable(
                "exchange EOD provider serves stored daily bars only")
        rows = store.bars_asof(self.con, as_of=end, exchange=exchange)
        out = []
        for r in rows:
            tdate = _dt.date.fromisoformat(r["trading_date"])
            if tdate < start or (isin and r["isin"] != isin) or \
                    (symbol and r["symbol"] != symbol):
                continue
            out.append(OHLCVBar(
                exchange=r["exchange"], trading_date=tdate, open=r["open"],
                high=r["high"], low=r["low"], close=r["close"],
                volume=r["volume"], source=r["source"],
                retrieved_at=_dt.datetime.fromisoformat(r["retrieved_at"]),
                isin=r["isin"] or "", symbol=r["symbol"] or "",
                security_code=r["security_code"] or "",
                series=r["series"] or "", turnover=r["turnover"],
                delivery_qty=r["delivery_qty"],
                delivery_pct=r["delivery_pct"],
                adjusted_close=r["adjusted_close"],
                adjustment_status=r["adjustment_status"],
                status=DataStatus(r["status"]), run_id=r["run_id"] or ""))
        return out

    def fetch_quotes(self, *, exchange, symbols) -> list[Quote]:
        raise ProviderUnavailable(
            "no live quotes from exchange EOD files; broker deferred")

    def fetch_intraday(self, *, exchange, symbol, day,
                       interval="5m") -> list[OHLCVBar]:
        raise ProviderUnavailable(
            "no intraday data from exchange EOD files; broker deferred")

    def fetch_instruments(self, *, exchange) -> list[dict]:
        raise ProviderUnavailable(
            "use Phase 1 instrument master (instruments.py)")


class NseEodProvider(_ExchangeEodProvider):
    name = "nse-eod"
    exchange = "NSE"
    url_template = NSE_BHAVCOPY_URL


class BseEodProvider(_ExchangeEodProvider):
    name = "bse-eod"
    exchange = "BSE"
    url_template = BSE_BHAVCOPY_URL


class CsvMarketDataProvider(MarketDataProvider):
    """Generic CSV OHLCV without any broker credentials. Status is
    SECONDARY unless the caller asserts an official source."""
    name = "csv"
    kind = "csv"

    def __init__(self, path, *, exchange: str, source_name: str = "csv_file",
                 status: DataStatus = DataStatus.SECONDARY):
        self.path, self.exchange = path, exchange
        self.source_name, self.status = source_name, status
        result = parse_bhavcopy(
            path, exchange=exchange, source_name=source_name,
            retrieved_at=_dt.datetime.now(_dt.timezone.utc))
        self._bars = [dataclasses.replace(
            b, status=status if b.isin else DataStatus.UNVERIFIED)
            for b in result.bars]
        self.quarantined = result.quarantined

    def fetch_ohlcv(self, *, exchange, start, end, isin="", symbol="",
                    interval="1d") -> list[OHLCVBar]:
        return [b for b in self._bars if b.exchange == exchange
                and start <= b.trading_date <= end
                and (not isin or b.isin == isin)
                and (not symbol or b.symbol == symbol)]

    def fetch_quotes(self, *, exchange, symbols) -> list[Quote]:
        raise ProviderUnavailable("CSV provider has no live quotes")

    def fetch_intraday(self, *, exchange, symbol, day,
                       interval="5m") -> list[OHLCVBar]:
        return [b for b in self._bars if b.exchange == exchange
                and b.symbol == symbol and b.trading_date == day
                and b.interval == interval]

    def fetch_instruments(self, *, exchange) -> list[dict]:
        return [{"exchange": exchange, "symbol": b.symbol, "isin": b.isin,
                 "security_code": b.security_code}
                for b in {x.identity_key: x for x in self._bars}.values()]

def refresh_bse_eod(con, *, raw_dir, target_date: _dt.date,
                    provider=None) -> dict:
    """Daily BSE EOD refresh: fetch each missing weekday session in
    (last_stored, target_date] from the official bhavcopy, one polite
    request per date. Idempotent (stored dates never refetched; bar
    storage dedupes by PK). Failure stops the refresh, leaves stored
    data untouched, and returns an explicit WARNING — never evades,
    never fabricates. Holidays: a weekday with no file fails the same
    way and is reported; caller/scheduler decides retry next day.
    """
    provider = provider or BseEodProvider(con=con, raw_dir=raw_dir)
    row = con.execute(
        "SELECT MAX(trading_date) FROM ohlcv_bars WHERE exchange='BSE'"
    ).fetchone()
    last = row[0] if row else None
    if last and last >= target_date.isoformat():
        return {"status": "UP_TO_DATE", "last_stored": last,
                "target_date": target_date.isoformat(), "fetched": []}
    start = (_dt.date.fromisoformat(last) + _dt.timedelta(days=1)
            if last else target_date)
    missing, d = [], start
    while d <= target_date:
        if d.weekday() < 5:
            missing.append(d)
        d += _dt.timedelta(days=1)
    fetched = []
    for day in missing:
        try:
            summary = provider.fetch_eod(day, raw_dir=raw_dir)
        except Exception as exc:  # ProviderUnavailable or transport
            return {"status": "FAILED", "last_stored": last,
                    "target_date": target_date.isoformat(),
                    "fetched": fetched,
                    "failed_date": day.isoformat(),
                    "warning": f"WARNING: BSE EOD refresh failed for "
                               f"{day.isoformat()} ({exc}); stored data "
                               f"untouched, bars remain stale at {last}"}
        fetched.append({"date": day.isoformat(),
                        "trading_dates": summary.get("trading_dates", [])})
        last = day.isoformat()
    return {"status": "OK", "last_stored": last,
            "target_date": target_date.isoformat(), "fetched": fetched}
