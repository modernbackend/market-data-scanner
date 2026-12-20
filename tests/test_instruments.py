"""Synthetic fixtures only (DUALCO/SYNTHETF, invented ISINs/codes); no real instrument identifiers, never production defaults.

Instrument-master tests: run directly (no pytest needed) or via pytest.

    PYTHONPATH=src python3 tests/test_instruments.py
"""
import datetime as dt
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from stock_intel import instruments as inst

AS_OF = dt.date(2026, 12, 20)

NSE_CSV = """SYMBOL,NAME OF COMPANY, SERIES, DATE OF LISTING, PAID UP VALUE, MARKET LOT, ISIN NUMBER, FACE VALUE
DUALCO,Dual Listing Industries Limited,EQ,29-NOV-1995,10,1,INE000A01018,10
NEWIPO,New IPO Limited,EQ,01-DEC-2026,10,1,INE999Z01010,10
SMECO,SME Company Limited,SM,10-JAN-2020,10,1,INE111A01011,10
T2TCO,Trade To Trade Limited,BE,10-JAN-2015,10,1,INE222B01012,10
SURVCO,Surveillance Limited,BZ,10-JAN-2015,10,1,INE333C01013,10
SYNTHETF,Synthetic Index ETF,EQ,08-JAN-2002,1,1,INF999A01010,1
NOISIN,No ISIN Limited,EQ,10-JAN-2010,10,1,,10
DUPCO,Duplicate Symbol One Limited,EQ,10-JAN-2010,10,1,INE444D01014,10
"""

# BSE bhavcopy-style headers; DUALCO dual-listed (same ISIN as NSE),
# DUPCO on BSE is a DIFFERENT company/ISIN with the same symbol text on BSE,
# plus BSE-only SME (M), T2T (XT), suspended, and missing-ISIN rows.
BSE_CSV = """SC_CODE,SC_NAME,SC_GROUP,ISIN_CODE,STATUS
599001,DUALCO INDUSTRIES,A,INE000A01018,Active
500001,DUPCO BSE DIFFERENT CO,A,INE555E01015,Active
540001,BSE SME LIMITED,M,INE666F01016,Active
540002,BSE T2T LIMITED,XT,INE777G01017,Active
540003,BSE SUSPENDED LIMITED,Z,INE888H01018,Suspended
540004,BSE NO ISIN LIMITED,A,,Active
"""


def _master(**kw):
    listings = inst.parse_nse_equity(NSE_CSV) + inst.parse_bse_securities(BSE_CSV)
    return inst.build_master(listings, as_of=AS_OF, **kw)


def test_nse_parse():
    rows = inst.parse_nse_equity(NSE_CSV)
    assert len(rows) == 8
    rel = next(r for r in rows if r["symbol"] == "DUALCO")
    assert rel["isin"] == "INE000A01018" and rel["series"] == "EQ"
    assert rel["listing_date"] == dt.date(1995, 11, 29)
    assert next(r for r in rows if r["symbol"] == "NOISIN")["isin"] == ""


def test_bse_parse_aliases():
    rows = inst.parse_bse_securities(BSE_CSV)
    assert len(rows) == 6
    rel = next(r for r in rows if r["code"] == "599001")
    assert rel["exchange"] == "BSE" and rel["isin"] == "INE000A01018"
    # Alternate header spellings also parse.
    alt = inst.parse_bse_securities(
        "Scrip Code,Scrip Name,Group,ISIN\n599001,DUALCO,A,INE000A01018\n")
    assert alt[0]["code"] == "599001" and alt[0]["isin"] == "INE000A01018"


def test_isin_merge_dual_listing():
    df = _master()
    rel = df[df["isin"] == "INE000A01018"]
    assert len(rel) == 1  # one instrument, not two
    r = rel.iloc[0]
    assert r["nse_symbol"] == "DUALCO" and r["bse_code"] == "599001"
    assert bool(r["in_tradable_universe"]) and bool(r["in_discovery_universe"])
    s = inst.master_summary(df)
    assert s["dual_listed"] == 1 and s["instruments"] == 13


def test_missing_isin_flagged_not_invented():
    df = _master()
    missing = df[df["missing_isin"]]
    assert len(missing) == 2  # one NSE + one BSE, never merged together
    assert (missing["isin"] == "").all()
    assert not missing["in_tradable_universe"].any()
    assert missing["in_discovery_universe"].all()
    assert missing["exclusion_reasons"].str.contains("missing_isin").all()


def test_eligibility_gates():
    df = _master().set_index("nse_symbol")
    assert bool(df.loc["DUALCO", "in_tradable_universe"])
    assert not df.loc["SMECO", "in_tradable_universe"] and df.loc["SMECO", "is_sme"]
    assert not df.loc["T2TCO", "in_tradable_universe"] and df.loc["T2TCO", "is_t2t"]
    assert not df.loc["SURVCO", "in_tradable_universe"]  # BZ surveillance
    assert not df.loc["SYNTHETF", "in_tradable_universe"] and df.loc["SYNTHETF", "is_etf"]
    # Listed 19 days before as_of: below 252-day default history gate.
    assert not df.loc["NEWIPO", "in_tradable_universe"]
    assert "history_" in df.loc["NEWIPO", "exclusion_reasons"]
    # Everything stays in the broad discovery universe.
    assert df["in_discovery_universe"].all()
    # Gates are configurable: relaxing them admits SME/T2T/ETF/new listings.
    relaxed = _master(config=inst.EligibilityConfig(
        min_history_days=0, include_sme_in_tradable=True,
        include_t2t_in_tradable=True, include_etf_in_tradable=True))
    assert relaxed.set_index("nse_symbol").loc["SMECO", "in_tradable_universe"]


def test_etf_name_false_positive():
    # Real-data regression: Brainbees Solutions (FIRSTCRY) is not an ETF.
    flags = inst.classify([{"exchange": "NSE", "series": "EQ", "status": "",
                            "name": "Brainbees Solutions Limited"}])
    assert not flags["is_etf"]


def test_bse_group_and_suspended_gates():
    df = _master()
    bse_only = df[df["nse_symbol"] == ""].set_index("bse_code")
    assert bse_only.loc["540001", "is_sme"]       # BSE SME group M
    assert bse_only.loc["540002", "is_t2t"]       # BSE XT
    assert bse_only.loc["540003", "is_suspended"]  # status + Z group
    assert not bse_only.loc["540003", "in_tradable_universe"]


def test_symbol_collision_same_symbol_diff_isin():
    # Same NSE symbol, two different ISINs -> separate rows, both flagged,
    # neither tradable (identity ambiguity must not reach signals).
    csv = NSE_CSV + "DUPCO,Duplicate Symbol Two Limited,EQ,10-JAN-2012,10,1,INE999Y01019,10\n"
    df = inst.build_master(inst.parse_nse_equity(csv), as_of=AS_OF)
    dups = df[df["nse_symbol"] == "DUPCO"]
    assert len(dups) == 2 and dups["symbol_collision"].all()
    assert not dups["in_tradable_universe"].any()


def test_diff_symbol_change_and_delisting():
    prev = inst.parse_nse_equity(NSE_CSV)
    cur_csv = (NSE_CSV
               .replace("DUALCO,Dual", "DUALCOIND,Dual")  # symbol change, same ISIN
               .replace("T2TCO,Trade To Trade Limited,BE,10-JAN-2015,10,1,INE222B01012,10\n", "")  # delisted
               + "FRESHCO,Fresh Listing Limited,EQ,15-DEC-2026,10,1,INE121J01020,10\n")
    cur = inst.parse_nse_equity(cur_csv)
    d = inst.diff_snapshot(prev, cur)
    assert [c["new_symbol"] for c in d["symbol_changes"]] == ["DUALCOIND"]
    assert [r["symbol"] for r in d["removed"]] == ["T2TCO"]
    assert [r["symbol"] for r in d["new"]] == ["FRESHCO"]


def test_sqlite_effective_date_history():
    with tempfile.TemporaryDirectory() as td:
        con = inst.connect_instruments(pathlib.Path(td) / "master.db")
        first = inst.parse_nse_equity(NSE_CSV)
        r1 = inst.apply_snapshot(con, first, dt.date(2026, 12, 19), "NSE")
        assert r1["opened"] == 7 and r1["closed"] == 0  # missing-ISIN not historised
        # Re-applying the identical snapshot is a no-op (idempotent).
        r2 = inst.apply_snapshot(con, first, dt.date(2026, 12, 20), "NSE")
        assert r2["opened"] == 0 and r2["closed"] == 0
        # Symbol change + delisting close old rows with valid_to set.
        cur_csv = (NSE_CSV
                   .replace("DUALCO,Dual", "DUALCOIND,Dual")
                   .replace("T2TCO,Trade To Trade Limited,BE,10-JAN-2015,10,1,INE222B01012,10\n", ""))
        r3 = inst.apply_snapshot(con, inst.parse_nse_equity(cur_csv),
                                 dt.date(2026, 12, 21), "NSE")
        assert r3["opened"] == 1 and r3["closed"] == 2
        rows = con.execute(
            "SELECT symbol, valid_from, valid_to FROM instrument_listings"
            " WHERE isin='INE000A01018' ORDER BY valid_from").fetchall()
        assert rows == [("DUALCO", "2026-12-19", "2026-12-21"),
                        ("DUALCOIND", "2026-12-21", None)]
        # An NSE-only snapshot must never close BSE listings.
        inst.apply_snapshot(con, inst.parse_bse_securities(BSE_CSV),
                            dt.date(2026, 12, 21), "BSE")
        inst.apply_snapshot(con, inst.parse_nse_equity(cur_csv),
                            dt.date(2026, 12, 22), "NSE")
        open_bse = con.execute(
            "SELECT COUNT(*) FROM instrument_listings WHERE exchange='BSE'"
            " AND valid_to IS NULL").fetchone()[0]
        assert open_bse == 5  # 6 BSE rows minus missing-ISIN


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print(f"PASS {name}")
