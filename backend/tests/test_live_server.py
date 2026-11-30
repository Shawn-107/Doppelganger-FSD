"""Against a real server on a real port: requests that follow each other closely, or arrive together."""
import os
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import httpx2
import pytest
import uvicorn

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv("DOPPEL_DB", str(tmp_path_factory.mktemp("live") / "live.db"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started:
        assert time.time() < deadline, "server did not start"
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)
    patch.undo()


@contextmanager
def account(base, email):
    with httpx2.Client(base_url=base, timeout=120) as c:
        r = c.post("/api/auth/register", json={"email": email, "password": "secret123"})
        assert r.status_code == 200, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        yield c


def test_a_new_account_works_immediately(base):
    for i in range(40):
        with account(base, f"quick{i}@example.com") as c:
            r = c.get("/api/me")
            assert r.status_code == 200, r.text


def test_a_change_is_visible_to_the_next_request(base):
    with account(base, "fresh@example.com") as c:
        assert c.post("/api/demo/load").status_code == 200
        assert c.get("/api/transactions").json()["total"] == 347
        for i in range(25):
            assert c.put("/api/budget", json={"monthly_budget": 1000 + i}).status_code == 200
            with httpx2.Client(base_url=base, headers=c.headers, timeout=60) as other:
                assert other.get("/api/dashboard").json()["budget"] == 1000 + i


def test_many_people_importing_at_once(base):
    def run(i):
        with account(base, f"load{i}@example.com") as c:
            codes = [c.post("/api/demo/load").status_code, c.get("/api/dashboard").status_code]
            txn = next(t for t in c.get("/api/transactions").json()["items"] if t["kind"] == "expense")
            codes.append(c.patch(f"/api/transactions/{txn['id']}", json={"category": "Food"}).status_code)
            return codes, c.get("/api/transactions").json()["total"]

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(run, range(20)))
    assert results == [([200, 200, 200], 347)] * 20


def test_server_answers_while_a_large_file_imports(base):
    rows = "".join(f"2026-{i % 9 + 1:02d}-{i % 28 + 1:02d},MERCHANT {i % 300} {'SWIGGY' if i % 3 else 'UBER'},{i % 900 + 10}\n"
                   for i in range(60000))
    with account(base, "big@example.com") as c:
        with ThreadPoolExecutor(max_workers=1) as pool:
            job = pool.submit(c.post, "/api/transactions/upload",
                              files={"file": ("big.csv", ("Date,Description,Amount\n" + rows).encode(), "text/csv")})
            slowest = 0.0
            while not job.done():
                start = time.time()
                assert httpx2.get(f"{base}/api/health", timeout=120).status_code == 200
                slowest = max(slowest, time.time() - start)
                time.sleep(0.1)
            assert job.result().status_code == 200, job.result().text
    assert slowest < 2, f"health check stalled for {slowest:.1f}s"
