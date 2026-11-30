"""Awkward inputs, unusual datasets, and independent checks of the dashboard's numbers."""
import csv
import io
import json
import os
import random
import statistics
import sys

import pandas as pd
import pytest
from fastapi.testclient import TestClient

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from app.ingest import parse_transactions_csv  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DOPPEL_DB", str(tmp_path / "edge.db"))
    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={"email": "edge@example.com", "password": "secret123"})
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


def upload(client, text, replace=True):
    content = text.encode() if isinstance(text, str) else text
    return client.post("/api/transactions/upload", data={"replace": str(replace).lower()},
                       files={"file": ("t.csv", content, "text/csv")})


def dashboard(client):
    r = client.get("/api/dashboard")
    assert r.status_code == 200
    json.dumps(r.json(), allow_nan=False)
    return r.json()


# ---------- amounts, directions, dates ----------
@pytest.mark.parametrize("written,value", [
    ("1,234.50", 1234.5), ("-500", 500), ("₹1,234", 1234), ("Rs. 500", 500), ("Rs.1,000.00", 1000),
    ("INR 500.00", 500), ("(500)", 500), ("500.00 Dr", 500), ("1,00,000", 100000), (" 75 ", 75),
])
def test_amount_formats(written, value):
    df = parse_transactions_csv(f'Date,Description,Amount\n2026-07-01,X,"{written}"\n'.encode())
    assert df.loc[0, "amount"] == value


def test_payment_mode_type_column_does_not_hide_income():
    df = parse_transactions_csv(b"Date,Type,Description,Amount\n2026-07-01,UPI,Shop,-250\n2026-07-02,NEFT,Pay,50000\n")
    assert list(df["kind"]) == ["expense", "income"]


def test_payment_mode_type_column_with_positive_amounts():
    df = parse_transactions_csv(b"Date,Type,Description,Amount\n2026-07-01,UPI,A,250\n2026-07-02,CARD,B,90\n")
    assert list(df["kind"]) == ["expense", "expense"]


@pytest.mark.parametrize("out_word,in_word", [
    ("Expense", "Income"), ("Dr", "Cr"), ("DEBIT", "CREDIT"), ("Withdrawal", "Deposit"), ("Transfer-Out", "Income"),
])
def test_direction_words(out_word, in_word):
    text = f"Date,Type,Amount\n2026-07-01,{out_word},250\n2026-07-02,{in_word},900\n"
    assert list(parse_transactions_csv(text.encode())["kind"]) == ["expense", "income"]


@pytest.mark.parametrize("written", [
    "2026-07-01", "2026/07/01", "01/07/2026", "01-07-2026", "01/07/26", "1 Jul 2026", "01-Jul-26",
    "2026-07-01 10:15:00", "2026-07-01T10:15:00+05:30", "01/07/2026 22:15", "2026-07-01T23:59:00Z",
    "2026-07-01+05:30", "2026-07-01Z",
])
def test_date_formats(written):
    df = parse_transactions_csv(f"Date,Description,Amount\n{written},X,10\n".encode())
    assert df.loc[0, "date"] == "2026-07-01"


@pytest.mark.parametrize("bad", ["", "soon", "32/13/2026", "9999-99-99", "0001-01-01", "9999-01-01"])
def test_impossible_dates_are_skipped_without_crashing(client, bad):
    r = upload(client, f"Date,Description,Amount\n2026-07-01,Good,10\n{bad},Bad,10\n")
    assert r.status_code == 200, r.text
    dashboard(client)


# ---------- bank-like layouts ----------
LAYOUTS = {
    "withdrawal-deposit": "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
                          "01/07/26,UPI-SWIGGY,1,01/07/26,250.00,,1000\n02/07/26,SALARY,2,02/07/26,,50000.00,51000\n",
    "debit-credit": "Txn Date,Value Date,Description,Ref No./Cheque No.,Debit,Credit,Balance\n"
                    '1 Jul 2026,1 Jul 2026,UPI-SWIGGY,1,250.00,,"1,000"\n2 Jul 2026,2 Jul 2026,SALARY,2,,"50,000.00","51,000"\n',
    "currency-in-header": "Transaction Date,Transaction Remarks,Withdrawal Amount (INR),Deposit Amount (INR),Balance (INR)\n"
                          "01/07/2026,UPI-SWIGGY,250.00,0.00,1000\n02/07/2026,SALARY,0.00,50000.00,51000\n",
    "bom-crlf": "﻿Date,Description,Amount\r\n2026-07-01,UPI-SWIGGY,-250\r\n2026-07-02,SALARY,50000\r\n\r\n",
}


@pytest.mark.parametrize("name", LAYOUTS)
def test_bank_layouts(name):
    df = parse_transactions_csv(LAYOUTS[name].encode())
    assert list(df["kind"]) == ["expense", "income"]
    assert list(df["amount"]) == [250, 50000]
    assert list(df["date"]) == ["2026-07-01", "2026-07-02"]
    assert "SWIGGY" in df.loc[0, "description"]


# ---------- hostile files ----------
@pytest.mark.parametrize("content", [
    b"Date;Description;Amount\n2026-07-01;X;10\n", b"\x89PNG\r\n\x1a\n\x00\x00", b'Date,Amount\n"unterminated,10\n',
    b"Date,Amount\n", b"\n\n\n", b"Date,Amount\n1,2,3,4,5\n",
])
def test_unreadable_files_are_rejected_politely(client, content):
    assert upload(client, content).status_code in (200, 422)


def test_random_bytes_never_crash_the_parser():
    rng = random.Random(7)
    pieces = [b"Date", b"Amount", b"Type", b",", b",", b"\n", b'"', b"2026-07-01", b"-", b"9" * 30, b"\x00", b"\xff", b"Rs.", b" "]
    for _ in range(1500):
        content = b"".join(rng.choice(pieces) for _ in range(rng.randint(0, 40)))
        for data in (content, b"Date,Amount,Type\n" + content):
            try:
                parse_transactions_csv(data)
            except ValueError:
                pass


def test_absurdly_long_amounts_are_skipped():
    rows = ["Date,Amount", "2026-07-01," + "9" * 400, "2026-07-02," + "9" * 30, "2026-07-03,5"]
    df = parse_transactions_csv("\n".join(rows).encode())
    assert list(df["amount"]) == [5]


def test_transaction_description_column_is_read():
    df = parse_transactions_csv(b"Transaction Date,Transaction Description,Debit Amount,Credit Amount,Category\n"
                                b"01/07/2026,LIDL GB,15.02,,Groceries\n")
    assert df.loc[0, "description"] == "LIDL GB"


def test_amounts_in_scientific_notation():
    df = parse_transactions_csv(b"Date,Amount\n2026-07-01,7.0000000000000007E-2\n2026-07-02,1.5e3\n")
    assert list(df["amount"]) == pytest.approx([0.07, 1500])


def test_weekdays_only_spending_is_described_sensibly(client):
    days = pd.bdate_range("2026-01-01", "2026-07-31")
    rows = [f"{d:%Y-%m-%d},SHOP,{100 + d.day}" for d in days]
    upload(client, "\n".join(["Date,Description,Amount"] + rows))
    titles = [i["title"] for i in dashboard(client)["insights"]["insights"]]
    assert "Almost none of your spending is dated on weekends" in titles


def test_validation_errors_do_not_echo_passwords(client):
    r = client.post("/api/auth/register", json={"email": "p@example.com", "password": "tiny1"})
    assert r.status_code == 422 and "tiny1" not in r.text


# ---------- unusual datasets ----------
DATASETS = {
    "one-expense": "2026-07-15,SWIGGY,250,",
    "first-of-month": "2026-07-01,SWIGGY,250,",
    "last-of-month": "2026-07-31,SWIGGY,250,",
    "leap-day": "2028-02-29,SWIGGY,250,",
    "huge-amount": "2026-07-15,SWIGGY,999999999999,",
    "numbers-only-descriptions": "2026-07-01,1111,250,Food\n2026-07-02,2222,90,Travel",
    "symbols-only-descriptions": "2026-07-01,###,250,Food\n2026-07-02,@@@,90,Travel",
    "one-category": "\n".join(f"2026-07-{d:02d},SHOP {d},100,Food" for d in range(1, 29)),
    "identical-rows": "\n".join("2026-07-01,SAME,100," for _ in range(60)),
    "years-apart": "2001-01-01,OLD,10,\n2026-07-01,NEW,20,",
    "long-text": f"2026-07-01,{'VERY LONG ' * 500},10,",
}


@pytest.mark.parametrize("name", DATASETS)
def test_unusual_datasets(client, name):
    assert upload(client, "Date,Description,Amount,Category\n" + DATASETS[name] + "\n").status_code == 200
    d = dashboard(client)
    assert d["empty"] is False
    assert d["forecast"]["forecast_total"] >= d["forecast"]["spent_so_far"] - 0.01
    assert client.get("/api/ml/status").status_code == 200
    assert client.post("/api/whatif", json={"cuts": {"Food": 50}}).status_code == 200
    txn = client.get("/api/transactions").json()["items"][0]
    assert client.patch(f"/api/transactions/{txn['id']}", json={"category": "Health"}).status_code == 200
    dashboard(client)


def test_income_only_upload(client):
    assert upload(client, "Date,Description,Amount,Type\n2026-07-01,Pay,100,Income\n").status_code == 200
    assert dashboard(client) == {"empty": True}


@pytest.mark.parametrize("raw", ['{"monthly_budget": 1e999}', '{"monthly_budget": -1}', '{"monthly_budget": "lots"}'])
def test_impossible_budgets_are_rejected(client, raw):
    r = client.put("/api/budget", content=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == 422


def test_replace_and_append(client):
    text = "Date,Description,Amount\n2026-07-01,A,10\n2026-07-02,B,20\n"
    upload(client, text)
    upload(client, text, replace=False)
    assert client.get("/api/transactions").json()["total"] == 4
    upload(client, text, replace=True)
    assert client.get("/api/transactions").json()["total"] == 2


# ---------- numbers, recomputed independently of the app ----------
@pytest.mark.parametrize("variant,filename", [
    ("bank", "bank_statement_sample.csv"), ("labelled", "daily_transactions_sample.csv"),
])
def test_dashboard_numbers_match_the_file(client, variant, filename):
    with open(os.path.join(ROOT, "sample_data", filename), "rb") as f:
        raw = f.read()
    parsed = parse_transactions_csv(raw)
    assert len(parsed) == len(list(csv.reader(io.StringIO(raw.decode())))) - 1
    expenses = [r for r in parsed.to_dict("records") if r["kind"] == "expense"]

    assert client.post(f"/api/demo/load?variant={variant}").status_code == 200
    d = dashboard(client)
    as_of = max(parsed["date"])
    month = as_of[:7]
    totals = {}
    for r in expenses:
        totals[r["date"][:7]] = totals.get(r["date"][:7], 0) + r["amount"]
    spent = totals[month]
    f = d["forecast"]

    assert d["as_of"] == as_of
    assert f["spent_so_far"] == pytest.approx(spent, abs=0.01)
    assert {m["month"]: m["spent"] for m in d["monthly_totals"]} == pytest.approx(totals, abs=0.01)
    assert sum(c["amount"] for c in d["category_this_month"]) == pytest.approx(spent, abs=0.1)
    assert sum(c["share"] for c in d["category_this_month"]) == pytest.approx(1, abs=0.01)
    assert sum(d["expected_remaining_by_category"].values()) == pytest.approx(f["forecast_total"] - spent, abs=0.1)

    earlier = [v for m, v in totals.items() if m < month]
    assert d["budget"] == round(statistics.median(earlier) / 500) * 500
    days_left = f["days_in_month"] - f["day_of_month"]
    assert f["suggested_daily_limit"] == pytest.approx(max(d["budget"] - spent, 0) / days_left, abs=0.01)

    path = f["path"]
    values = [p["actual"] if p["actual"] is not None else p["projected"] for p in path]
    assert values == sorted(values)
    assert values[f["day_of_month"] - 1] == pytest.approx(spent, abs=0.01)
    assert values[-1] == pytest.approx(f["forecast_total"], abs=1)

    amounts = {(r["date"], r["description"], r["amount"]) for r in expenses}
    for a in d["anomalies"]:
        assert (a["date"], a["description"], a["amount"]) in amounts
        assert a["times_typical"] >= 3

    # A budget just above what is already spent must be crossed, on the first day the path reaches it.
    budget = spent + (f["forecast_total"] - spent) / 2
    client.put("/api/budget", json={"monthly_budget": budget})
    f2 = dashboard(client)["forecast"]
    assert f2["budget_status"] == "will exceed"
    assert f2["budget_cross_day"] == next(i + 1 for i, v in enumerate(values) if v >= budget)

    cuts = {c: 25 for c in d["expected_remaining_by_category"]}
    w = client.post("/api/whatif", json={"cuts": cuts}).json()
    assert w["total_saved"] == pytest.approx(0.25 * (f["forecast_total"] - spent), abs=0.1)
    assert w["new_forecast_total"] == pytest.approx(f["forecast_total"] - w["total_saved"], abs=0.01)
