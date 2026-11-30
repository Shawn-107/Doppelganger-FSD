"""Transfers, savings and investments are tracked but never counted as spending."""
import os
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from app.ingest import parse_transactions_csv  # noqa: E402
from app.main import app  # noqa: E402
from app.ml.categorizer import normalise_category, rule_category  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DOPPEL_DB", str(tmp_path / "t.db"))
    with TestClient(app) as c:
        r = c.post("/api/auth/register", json={"email": "t@example.com", "password": "secret123"})
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


def upload(client, rows, header="Date,Description,Amount,Category,Type"):
    content = "\n".join([header] + rows).encode()
    r = client.post("/api/transactions/upload", data={"replace": "true"},
                    files={"file": ("t.csv", content, "text/csv")})
    assert r.status_code == 200, r.text


def dashboard(client):
    r = client.get("/api/dashboard")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("name", ["Savings", "investment", " Transfer-Out ", "Account transfer", "TRANSFERS"])
def test_transfer_names_share_one_category(name):
    assert normalise_category(name) == "Transfers"


@pytest.mark.parametrize("text", ["SIP HDFC MUTUAL FUND", "SAVE THE CHANGE", "UPI/ZERODHA/12", "SELF TRANSFER"])
def test_transfer_descriptions_are_recognised(text):
    assert rule_category(text) == "Transfers"


def test_rent_paid_by_transfer_is_still_rent():
    assert rule_category("HOUSE RENT TRANSFER") == "Rent"


def test_a_transfer_row_type_wins_over_its_category():
    df = parse_transactions_csv(b"Date,Amount,Category,Income/Expense\n2026-07-01,900,Family,Transfer-Out\n")
    assert df.loc[0, "category"] == "Transfers"


def test_transfers_are_left_out_of_every_spending_figure(client):
    upload(client, [
        "2026-07-02,SWIGGY,300,Food,Expense",
        "2026-07-03,TO SAVINGS,20000,Savings,Expense",
        "2026-07-04,MUTUAL FUND,5000,,Transfer-Out",
        "2026-07-05,SALARY,60000,,Income",
        "2026-07-06,FROM SAVINGS,90000,Savings,Income",
    ])
    d = dashboard(client)
    assert d["forecast"]["spent_so_far"] == 300
    assert d["transfers_this_month"] == 25000
    assert [c["category"] for c in d["category_this_month"]] == ["Food"]
    assert d["monthly_totals"] == [{"month": "2026-07", "spent": 300}]
    assert d["monthly_income"] == {"2026-07": 60000}
    assert "Transfers" not in d["expected_remaining_by_category"]
    assert client.get("/api/transactions").json()["total"] == 5


def test_correcting_a_row_moves_it_in_and_out_of_spending(client):
    upload(client, ["2026-07-02,SWIGGY,300,Food,Expense", "2026-07-03,PAYMENT TO RAVI,700,Other,Expense"])
    row = next(t for t in client.get("/api/transactions").json()["items"] if t["amount"] == 700)
    client.patch(f"/api/transactions/{row['id']}", json={"category": "savings"})
    assert dashboard(client)["forecast"]["spent_so_far"] == 300
    client.patch(f"/api/transactions/{row['id']}", json={"category": "Other"})
    assert dashboard(client)["forecast"]["spent_so_far"] == 1000


def test_an_account_with_only_transfers_still_opens(client):
    upload(client, ["2026-07-03,TO SAVINGS,20000,Savings,Expense"])
    d = dashboard(client)
    assert d["empty"] is False and d["forecast"]["spent_so_far"] == 0
    assert d["transfers_this_month"] == 20000
    assert client.post("/api/whatif", json={"cuts": {}}).status_code == 200


def test_categories_offer_transfers(client):
    assert "Transfers" in client.get("/api/categories").json()["categories"]
