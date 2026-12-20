"""Phase 2 acceptance tests (runnable without pytest):
PYTHONPATH=src python3 tests/test_phase2_data.py

Fixtures are SYNTHETIC, clearly labelled; real-data evidence is the
BSE 18 Dec 2026 official file ingested into data/market/ (see Phase 2
report). Covers prompt §13: ingestion, mapping, quality, architecture.
"""
import datetime as dt
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from stock_intel import eod, market_store as store
from stock_intel.market_data import (DataStatus, DisconnectedBrokerProvider,
                                     MockBrokerProvider, OHLCVBar,
                                     ProviderUnavailable, Quote,
                                     freshness_status)

NOW = dt.datetime(2026, 12, 21, 0, 30, tzinfo=dt.timezone.utc)
D = dt.date(2026, 12, 18)  # Friday

UDIFF_BSE = """TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol,TtlTrfVal
2026-12-18,2026-12-18,CM,BSE,STK,500325,INE002A01018,RELIANCE,A,Reliance,1400,1420,1390,1410,100000,141000000
2026-12-18,2026-12-18,CM,BSE,STK,999999,,NOISIN,B,No Isin Co,10,11,9,10.5,1000,10500
2026-12-18,2026-12-18,CM,BSE,STK,500001,INE001A01036,BADOHLC,A,Bad,100,90,95,98,1000,98000
2026-12-18,2026-12-18,CM,BSE,STK,500325,INE002A01018,RELIANCE,A,Reliance dup,1400,1420,1390,1410,100000,141000000
2026-12-18,2026-12-18,CM,BSE,STK,500002,INE117A01022,ZERO,A,Zero,0,10,0,5,100,500
"""
UDIFF_NSE = """TradDt,ISIN,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol,TtlTrfVal
2026-12-18,INE002A01018,RELIANCE,EQ,1401,1435,1391,1430,200000,286000000
2026-12-18,INE028A01039,BANKBARODA,EQ,300,305,298,303.3,500000,151650000
"""
LEGACY_NSE = """SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,ISIN,DELIV_QTY,DELIV_PER
RELIANCE,EQ,1400,1420,1390,1410,100000,141000000,18-Dec-2026,INE002A01018,60000,60.0
"""
LEGACY_BSE = """SC_CODE,SC_NAME,SC_GROUP,OPEN,HIGH,LOW,CLOSE,NO_OF_SHRS,NET_TURNOV,ISIN_CODE
500325,RELIANCE,A,1400,1420,1390,1410,100000,141000000,INE002A01018
"""


def _write(tmp, name, text):
    p = pathlib.Path(tmp) / name
    p.write_text(text)
    return p


def test_udiff_bse_parse_quarantine_missing_isin():
    r = eod.parse_bhavcopy(UDIFF_BSE, exchange="BSE",
                           source_name="fixture", retrieved_at=NOW)
    assert r.format_detected == "udiff" and r.rows_seen == 5
    assert len(r.bars) == 2, r.summary
    reasons = sorted(x for _, rs in r.quarantined for x in rs)
    assert "duplicate_bar" in reasons and "invalid_high" in reasons
    assert any(x.startswith("nonpositive") for x in reasons)
    rel = [b for b in r.bars if b.symbol == "RELIANCE"][0]
    assert rel.isin == "INE002A01018" and rel.security_code == "500325"
    assert rel.status == DataStatus.VERIFIED and rel.tradable_identity
    noisin = [b for b in r.bars if b.symbol == "NOISIN"][0]
    assert not noisin.isin and "missing_isin" in noisin.flags
    assert not noisin.tradable_identity
    assert noisin.status == DataStatus.UNVERIFIED  # never verified w/o ISIN


def test_legacy_formats_and_delivery():
    rn = eod.parse_bhavcopy(LEGACY_NSE, exchange="NSE",
                            source_name="fixture", retrieved_at=NOW)
    assert rn.format_detected == "legacy_nse" and len(rn.bars) == 1
    assert rn.bars[0].delivery_qty == 60000 and rn.bars[0].delivery_pct == 60.0
    rb = eod.parse_bhavcopy(LEGACY_BSE, exchange="BSE",
                            source_name="fixture", retrieved_at=NOW,
                            default_date=D)
    assert rb.format_detected == "legacy_bse" and len(rb.bars) == 1
    assert rb.bars[0].security_code == "500325" and rb.bars[0].trading_date == D


def test_ingest_idempotent_raw_retained_failed_logged():
    with tempfile.TemporaryDirectory() as tmp:
        con = store.connect_market(pathlib.Path(tmp) / "m.db")
        raw = pathlib.Path(tmp) / "raw"
        f = _write(tmp, "bse_fixture.csv", UDIFF_BSE)
        prov = eod.BseEodProvider(con=con, raw_dir=raw)
        s1 = prov.ingest_eod_file(f, source_url="fixture://bse",
                                  retrieved_at=NOW)
        assert s1["storage"]["inserted"] == 2
        stored = pathlib.Path(s1["raw_file"]["stored_path"])
        assert stored.exists() and stored.read_text() == UDIFF_BSE
        s2 = prov.ingest_eod_file(f, source_url="fixture://bse",
                                  retrieved_at=NOW)
        assert s2["storage"] == {"inserted": 0, "duplicates": 2,
                                 "conflicts": 0}
        assert s2["raw_file"]["already_retained"] is True
        # same name, different content: never overwrites retained raw
        f.write_text(UDIFF_BSE.replace("1410", "1411"))
        s3 = prov.ingest_eod_file(f, source_url="fixture://bse2",
                                  retrieved_at=NOW)
        assert s3["storage"]["conflicts"] == 1  # original bar retained
        assert stored.read_text() == UDIFF_BSE
        assert pathlib.Path(s3["raw_file"]["stored_path"]) != stored
        # failed ingestion logged
        bad = _write(tmp, "bad.csv", "foo,bar\n1,2\n")
        try:
            prov.ingest_eod_file(bad, retrieved_at=NOW)
            raise AssertionError("should have raised")
        except ValueError:
            pass
        statuses = [r[0] for r in con.execute(
            "SELECT status FROM data_ingestion_runs")]
        assert "FAILED" in statuses and "PARTIAL" in statuses
        run_id = store.log_failed_run(
            con, source="nse_bhavcopy_fetch", exchange="NSE",
            dataset="equity_eod_bhavcopy", detail="HTTP 403 (fixture)",
            status="BLOCKED")
        assert run_id
        assert con.execute("SELECT COUNT(*) FROM data_quality_events "
                           "WHERE event_type='ingestion_failed'"
                           ).fetchone()[0] >= 2


def test_dual_listing_reconciliation_discrepancy():
    rn = eod.parse_bhavcopy(UDIFF_NSE, exchange="NSE",
                            source_name="fixture", retrieved_at=NOW)
    rb = eod.parse_bhavcopy(UDIFF_BSE, exchange="BSE",
                            source_name="fixture", retrieved_at=NOW)
    # RELIANCE same ISIN both exchanges: 1430 vs 1410 = 1.42% > 1% tol
    events = eod.reconcile_cross_exchange(rn.bars + rb.bars)
    assert len(events) == 1 and events[0]["material"] is True
    assert events[0]["isin"] == "INE002A01018"
    assert eod.reconcile_cross_exchange(rn.bars + rb.bars,
                                        tolerance_pct=2.0) == []
    # symbol-only never merges: same symbol, different ISIN = 2 identities
    m = eod.match_to_master(rn.bars, {"INE002A01018"})
    assert m["matched_instruments"] == 1 and m["unmatched_instruments"] == 1


def test_missing_bars_calendar_and_staleness():
    bars = eod.parse_bhavcopy(UDIFF_NSE, exchange="NSE",
                              source_name="fixture", retrieved_at=NOW).bars
    missing = eod.missing_bars(bars, start=dt.date(2026, 12, 16),
                               end=dt.date(2026, 12, 21),
                               holidays={dt.date(2026, 12, 17)})
    # trading days 16,18,21 (17 holiday, 19-20 weekend); bars only on 18
    assert missing["ISIN:INE002A01018"] == ["2026-12-16", "2026-12-21"]
    old = NOW - dt.timedelta(days=3)
    assert freshness_status(old, NOW, dt.timedelta(days=1)) == DataStatus.STALE
    assert freshness_status(old, NOW, dt.timedelta(days=1),
                            DataStatus.DISCREPANCY) == DataStatus.DISCREPANCY
    assert freshness_status(NOW, NOW, dt.timedelta(days=1)) == \
        DataStatus.VERIFIED


def test_corporate_actions_no_silent_adjustment():
    with tempfile.TemporaryDirectory() as tmp:
        con = store.connect_market(pathlib.Path(tmp) / "m.db")
        text = ("SYMBOL,ISIN,ACTION_TYPE,EX_DATE,RECORD_DATE,RATIO,"
                "DESCRIPTION\nRELIANCE,INE002A01018,SPLIT,2026-12-22,"
                "2026-12-23,2,fixture split 1:2\n")
        actions = eod.parse_corporate_actions(
            text, exchange="NSE", source_name="fixture", retrieved_at=NOW)
        assert len(actions) == 1 and actions[0].action_type == "SPLIT"
        assert store.store_corporate_actions(con, actions) == 1
        assert store.store_corporate_actions(con, actions) == 0  # idempotent
        bar = eod.parse_bhavcopy(LEGACY_NSE, exchange="NSE",
                                 source_name="fixture",
                                 retrieved_at=NOW).bars[0]
        assert bar.adjustment_status == "UNADJUSTED"
        assert bar.adjusted_close is None  # recorded, never silently applied


def test_no_lookahead_point_in_time():
    with tempfile.TemporaryDirectory() as tmp:
        con = store.connect_market(pathlib.Path(tmp) / "m.db")
        f = _write(tmp, "nse_fixture.csv", UDIFF_NSE)
        eod.NseEodProvider(con=con, raw_dir=pathlib.Path(tmp) / "raw") \
            .ingest_eod_file(f, retrieved_at=NOW)  # retrieved 21 Dec
        assert store.bars_asof(con, as_of=dt.date(2026, 12, 18)) == []
        assert len(store.bars_asof(con, as_of=dt.date(2026, 12, 21))) == 2


def test_provider_interfaces_csv_without_broker():
    with tempfile.TemporaryDirectory() as tmp:
        f = _write(tmp, "generic.csv",
                   "date,symbol,isin,open,high,low,close,volume\n"
                   "2026-12-18,RELIANCE,INE002A01018,1400,1420,1390,1410,"
                   "100000\n")
        csv_prov = eod.CsvMarketDataProvider(f, exchange="NSE")
        bars = csv_prov.fetch_ohlcv(exchange="NSE", start=D, end=D)
        assert len(bars) == 1 and bars[0].status == DataStatus.SECONDARY
        assert csv_prov.fetch_instruments(exchange="NSE")[0]["isin"] == \
            "INE002A01018"
        try:
            csv_prov.fetch_quotes(exchange="NSE", symbols=["RELIANCE"])
            raise AssertionError("csv quotes must be unavailable")
        except ProviderUnavailable:
            pass


def test_broker_disconnected_and_mock_contract():
    broker = DisconnectedBrokerProvider()
    assert broker.connected is False
    for call in (lambda: broker.authenticate("vault-ref"),
                 lambda: broker.fetch_quotes(exchange="NSE", symbols=["X"]),
                 lambda: broker.fetch_ohlcv(exchange="NSE", start=D, end=D),
                 lambda: broker.fetch_intraday(exchange="NSE", symbol="X",
                                               day=D),
                 lambda: broker.fetch_instruments(exchange="NSE")):
        try:
            call()
            raise AssertionError("disconnected broker must raise")
        except ProviderUnavailable:
            pass
    assert broker.capabilities()[0].supported is False
    bar = OHLCVBar(exchange="NSE", trading_date=D, open=1, high=2, low=1,
                   close=2, volume=10, source="mock-synthetic",
                   retrieved_at=NOW, isin="INE002A01018", symbol="RELIANCE",
                   interval="5m")
    quote = Quote(exchange="NSE", symbol="RELIANCE", last_price=2,
                  observed_at=NOW, source="mock-synthetic",
                  retrieved_at=NOW, isin="INE002A01018")
    mock = MockBrokerProvider(bars=[bar], quotes=[quote])
    mock.authenticate("vault-ref-label-only")
    assert mock.connected is False  # a mock is not a connection
    assert mock.fetch_intraday(exchange="NSE", symbol="RELIANCE",
                               day=D)[0].source == "mock-synthetic"
    assert list(mock.stream_quotes(exchange="NSE",
                                   symbols=["RELIANCE"])) == [quote]
    mock.disconnect()
    assert mock.authenticated_ref is None


def test_sqlite_provenance_and_coverage():
    with tempfile.TemporaryDirectory() as tmp:
        con = store.connect_market(pathlib.Path(tmp) / "m.db")
        assert store.coverage(con) == []  # nothing invented
        f = _write(tmp, "bse_fixture.csv", UDIFF_BSE)
        eod.BseEodProvider(con=con, raw_dir=pathlib.Path(tmp) / "raw") \
            .ingest_eod_file(f, source_url="fixture://bse", retrieved_at=NOW)
        cov = store.coverage(con)
        assert cov[0]["exchange"] == "BSE" and cov[0]["bars"] == 2
        assert cov[0]["first_date"] == cov[0]["last_date"] == "2026-12-18"
        obs = con.execute("SELECT source,status,run_id FROM "
                          "source_observations").fetchall()
        assert obs and all(r[0] and r[2] for r in obs)
        tables = {r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"source_observations", "ohlcv_bars", "corporate_actions",
                "data_ingestion_runs", "data_quality_events",
                "exchange_files", "provider_capabilities"} <= tables


def test_suspended_excluded_flags_preserved():
    # Series/group flags ride along on bars; eligibility stays Phase 1.
    text = UDIFF_NSE.replace(",EQ,", ",BE,")
    bars = eod.parse_bhavcopy(text, exchange="NSE", source_name="fixture",
                              retrieved_at=NOW).bars
    assert all(b.series == "BE" for b in bars)  # T2T visible, not hidden


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} PASS")
    sys.exit(1 if failed else 0)
