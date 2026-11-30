"""Tests for the data + ML layer (no web framework needed). Run: pytest -q"""
import os
import sys
import tempfile

import pandas as pd
import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["DOPPEL_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

from app import db, services  # noqa: E402
from app.ingest import parse_transactions_csv  # noqa: E402
from app.ml.categorizer import rule_category  # noqa: E402
from app.ml.whatif import what_if  # noqa: E402
from app.security import create_token, decode_token, hash_password, verify_password  # noqa: E402


def sample(name):
    with open(os.path.join(ROOT, "sample_data", name), "rb") as f:
        return f.read()


@pytest.fixture()
def conn():
    os.environ["DOPPEL_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
    db.init_db()
    c = db.connect()
    c.execute("INSERT INTO users (email, password_hash) VALUES ('a@b.com', 'x')")
    c.commit()
    yield c
    c.close()


# ---- security ----
def test_password_hash_roundtrip():
    h = hash_password("secret123")
    assert verify_password("secret123", h)
    assert not verify_password("wrong", h)


def test_token_roundtrip_and_rejection():
    assert decode_token(create_token(42)) == 42
    with pytest.raises(ValueError):
        decode_token("not-a-token")


# ---- ingest ----
def test_iso_dates_not_swapped():
    df = parse_transactions_csv(b"Date,Description,Amount\n2026-09-06,Test,-100\n")
    assert df.loc[0, "date"] == "2026-09-06"


def test_day_first_dates():
    df = parse_transactions_csv(b"Date,Note,Amount,Income/Expense\n06/09/2026,Test,100,Expense\n")
    assert df.loc[0, "date"] == "2026-09-06"


def test_debit_credit_columns():
    csv = b"Date,Narration,Debit,Credit\n01/07/2026,Coffee,120,\n02/07/2026,Salary,,50000\n"
    df = parse_transactions_csv(csv)
    assert list(df["kind"]) == ["expense", "income"]
    assert list(df["amount"]) == [120, 50000]


def test_all_positive_amounts_are_expenses():
    df = parse_transactions_csv(b"Date,Description,Amount\n2026-07-01,A,100\n2026-07-02,B,50\n")
    assert set(df["kind"]) == {"expense"}


def test_missing_columns_raise():
    with pytest.raises(ValueError):
        parse_transactions_csv(b"Foo,Bar\n1,2\n")


def test_daily_transactions_layout_keeps_category():
    df = parse_transactions_csv(sample("daily_transactions_sample.csv"))
    assert df["category"].notna().sum() > 300
    assert set(df["kind"]) == {"expense", "income"}


# ---- categoriser ----
def test_rules():
    assert rule_category("UPI/SWIGGY/123456") == "Food"
    assert rule_category("NETFLIX SUBSCRIPTION") == "Subscriptions"
    assert rule_category("Pizza cola") == "Food"
    assert rule_category("random shop") is None


def test_import_and_correction_adapts(conn):
    df = parse_transactions_csv(sample("bank_statement_sample.csv"))
    stats = services.import_dataframe(conn, 1, df)
    assert stats["imported"] == len(df)
    before = services.load_df(conn, 1)
    unknown = before[(before["category"] == "Other") & (before["kind"] == "expense")]
    assert len(unknown) > 0
    # Correct one unknown merchant; the same merchant elsewhere should be relabelled.
    target = unknown.iloc[0]
    merchant = target["description"].split("/")[1]
    result = services.correct_category(conn, 1, int(target["id"]), "Food")
    assert result["retrained"]
    after = services.load_df(conn, 1)
    same = after[after["description"].str.contains(merchant, regex=False)]
    assert (same["category"] == "Food").all()


def test_cannot_correct_other_users_row(conn):
    conn.execute("INSERT INTO users (email, password_hash) VALUES ('c@d.com', 'x')")
    conn.commit()
    df = parse_transactions_csv(sample("bank_statement_sample.csv"))
    services.import_dataframe(conn, 1, df)
    row = conn.execute("SELECT id FROM transactions WHERE kind='expense' LIMIT 1").fetchone()
    assert services.correct_category(conn, 2, row["id"], "Food") is None


# ---- dashboard / ML ----
@pytest.fixture()
def loaded(conn):
    services.import_dataframe(conn, 1, parse_transactions_csv(sample("bank_statement_sample.csv")))
    return conn


def test_dashboard_structure(loaded):
    d = services.build_dashboard(loaded, 1)
    assert d["empty"] is False
    assert d["as_of"] == "2026-11-14"
    fc = d["forecast"]
    assert fc["spent_so_far"] < fc["forecast_total"]
    assert fc["forecast_low"] <= fc["forecast_total"] <= fc["forecast_high"]
    assert len(fc["path"]) == 30
    assert d["counts"]["transactions"] == 347


def test_planted_anomalies_found_without_bills(loaded):
    anomalies = services.build_dashboard(loaded, 1)["anomalies"]
    text = " ".join(a["description"] for a in anomalies)
    for planted in ("APOLLO HOSPITALS", "IRCTC TRAVEL BOOKING", "AMAZON LAPTOP BAG"):
        assert planted in text
    assert "ELECTRICITY" not in text


def test_insights_find_weekend_food_and_payday(loaded):
    ins = services.build_dashboard(loaded, 1)["insights"]
    drivers = {i["driver"]: i for i in ins["insights"]}
    assert "dow" in drivers and drivers["dow"]["top_category"] == "Food"
    assert drivers["dow"]["effect_ratio"] > 1.3
    assert ins["payday_detected"] == 1
    for i in ins["insights"]:
        assert i["top_category"] not in {"Rent", "Bills", "Subscriptions"}


def test_forecast_backtest_beats_run_rate(loaded):
    from app.ml.forecast import forecast_month
    df = services.load_df(loaded, 1)
    exp = df[df["kind"] == "expense"]
    model_err, naive_err = [], []
    for month in ("2026-08", "2026-09", "2026-10"):
        actual = exp[exp["date"].dt.strftime("%Y-%m") == month]["amount"].sum()
        for day in (10, 15, 20):
            as_of = pd.Timestamp(f"{month}-{day:02d}")
            fc = forecast_month(exp[exp["date"] <= as_of], as_of)
            spent = fc["spent_so_far"]
            model_err.append(abs(fc["forecast_total"] - actual) / actual)
            naive_err.append(abs(spent / day * as_of.days_in_month - actual) / actual)
    assert sum(model_err) / 9 < 0.15
    assert sum(model_err) < sum(naive_err)


def test_what_if_math():
    remaining = {"Food": 1000.0, "Shopping": 500.0}
    r = what_if(remaining, 10000.0, {"Food": 20, "Shopping": 100, "Unknown": 50}, 9500.0)
    assert r["total_saved"] == 700.0
    assert r["new_forecast_total"] == 9300.0
    assert r["within_budget"] is True


def test_what_if_end_to_end_and_budget_override(loaded):
    services.set_budget(loaded, 1, 40000)
    r = services.run_what_if(loaded, 1, {"Food": 50})
    assert r["total_saved"] > 0
    assert r["new_forecast_total"] < r["baseline_forecast"]
    d = services.build_dashboard(loaded, 1)
    assert d["budget"] == 40000 and d["budget_is_default"] is False
    assert d["forecast"]["budget_status"] == "will exceed"


def test_empty_user_dashboard(conn):
    assert services.build_dashboard(conn, 1) == {"empty": True}


def test_labelled_import_uses_imported_labels(conn):
    services.import_dataframe(conn, 1, parse_transactions_csv(sample("daily_transactions_sample.csv")))
    df = services.load_df(conn, 1)
    exp = df[df["kind"] == "expense"]
    assert (exp["category_source"] == "imported").all()
    status = services.ml_status(conn, 1)
    assert status["cv_accuracy"] is not None and status["cv_accuracy"] > 0.8
