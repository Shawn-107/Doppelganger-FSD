"""HTTP-level tests for the API routes."""
import os
import sys

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from app.main import app  # noqa: E402
from app.security import get_secret  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DOPPEL_DB", str(tmp_path / "api.db"))
    monkeypatch.delenv("DOPPEL_SECRET", raising=False)
    with TestClient(app) as c:
        yield c


def register(client, email="a@example.com"):
    r = client.post("/api/auth/register", json={"email": email, "password": "secret123"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def upload(client, headers, content):
    return client.post("/api/transactions/upload", headers=headers,
                       files={"file": ("t.csv", content, "text/csv")})


def first_expense(client, headers):
    items = client.get("/api/transactions?limit=500", headers=headers).json()["items"]
    return next(t for t in items if t["kind"] == "expense")


def test_register_login_and_me(client):
    headers = register(client)
    assert client.get("/api/me", headers=headers).json()["email"] == "a@example.com"
    login = {"email": "A@example.com", "password": "secret123"}
    assert client.post("/api/auth/login", json=login).status_code == 200
    assert client.post("/api/auth/login", json={**login, "password": "wrong-one"}).status_code == 401
    assert client.post("/api/auth/register", json=login).status_code == 409


@pytest.mark.parametrize("path", ["/api/me", "/api/dashboard", "/api/transactions", "/api/categories"])
def test_routes_need_a_valid_token(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_secret_is_generated_and_stable(client):
    first = get_secret()
    assert len(first) == 64
    assert get_secret() == first


def test_configured_secret_wins(client, monkeypatch):
    monkeypatch.setenv("DOPPEL_SECRET", "x" * 40)
    assert get_secret() == "x" * 40


def test_new_account_is_empty_but_offers_every_category(client):
    headers = register(client)
    assert client.get("/api/dashboard", headers=headers).json() == {"empty": True}
    categories = client.get("/api/categories", headers=headers).json()["categories"]
    assert {"Food", "Health", "Education", "Subscriptions", "Other"} <= set(categories)
    assert "Income" not in categories


def test_upload_correct_budget_and_whatif(client):
    headers = register(client)
    r = upload(client, headers, b"Date,Description,Amount\n2026-07-01,SWIGGY,-250\n2026-07-02,SALARY,50000\n")
    assert r.status_code == 200 and r.json()["imported"] == 2

    txn = first_expense(client, headers)
    r = client.patch(f"/api/transactions/{txn['id']}", headers=headers, json={"category": "education"})
    assert r.status_code == 200
    assert first_expense(client, headers)["category"] == "Education"

    assert client.put("/api/budget", headers=headers, json={"monthly_budget": 1000}).status_code == 200
    assert client.get("/api/dashboard", headers=headers).json()["budget"] == 1000
    assert client.post("/api/whatif", headers=headers, json={"cuts": {"Education": 10}}).status_code == 200

    assert client.delete("/api/transactions", headers=headers).status_code == 200
    assert client.get("/api/dashboard", headers=headers).json() == {"empty": True}


@pytest.mark.parametrize("category", ["Income", "  income ", "   ", ""])
def test_invalid_correction_is_rejected(client, category):
    headers = register(client)
    client.post("/api/demo/load", headers=headers)
    txn = first_expense(client, headers)
    r = client.patch(f"/api/transactions/{txn['id']}", headers=headers, json={"category": category})
    assert r.status_code == 422


def test_users_cannot_see_or_edit_each_other(client):
    owner = register(client)
    other = register(client, "b@example.com")
    client.post("/api/demo/load", headers=owner)
    txn = first_expense(client, owner)
    assert client.get("/api/transactions", headers=other).json()["total"] == 0
    r = client.patch(f"/api/transactions/{txn['id']}", headers=other, json={"category": "Food"})
    assert r.status_code == 404


@pytest.mark.parametrize("content,status", [
    (b"Foo,Bar\n1,2\n", 422),
    (b"", 422),
    (b"x" * (5 * 1024 * 1024 + 1), 413),
], ids=["wrong-columns", "empty", "too-large"])
def test_bad_uploads(client, content, status):
    assert upload(client, register(client), content).status_code == status


def test_transactions_paginate(client):
    headers = register(client)
    rows = "".join(f"2026-07-{i % 28 + 1:02d},SHOP {i},100\n" for i in range(620))
    upload(client, headers, ("Date,Description,Amount\n" + rows).encode())
    first = client.get("/api/transactions?limit=500", headers=headers).json()
    rest = client.get("/api/transactions?limit=500&offset=500", headers=headers).json()
    assert first["total"] == 620
    assert len({t["id"] for t in first["items"] + rest["items"]}) == 620
