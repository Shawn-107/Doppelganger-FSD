"""FastAPI application. Run: uvicorn app.main:app --reload --port 8000"""
import os
import sqlite3
from contextlib import asynccontextmanager
from typing import Dict, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import db, services
from .ingest import parse_transactions_csv
from .security import create_token, decode_token, hash_password, verify_password

SAMPLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sample_data")
SAMPLES = {"labelled": "daily_transactions_sample.csv", "bank": "bank_statement_sample.csv"}
DEV_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"

@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Spending Doppelganger API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("DOPPEL_CORS", DEV_ORIGINS).split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)
bearer = HTTPBearer(auto_error=False)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, exc: RequestValidationError):
    # Leave out the submitted values: they may be passwords, or numbers JSON cannot represent.
    detail = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


def get_conn():
    conn = db.connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def current_user(creds: Optional[HTTPAuthorizationCredentials] = Depends(bearer),
                 conn: sqlite3.Connection = Depends(get_conn)) -> int:
    if creds is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        user_id = decode_token(creds.credentials)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is None:
        raise HTTPException(status_code=401, detail="User no longer exists")
    return user_id


# ---------- schemas ----------
class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=6, max_length=200)


class CategoryUpdate(BaseModel):
    category: str = Field(min_length=1, max_length=40)

    @field_validator("category")
    @classmethod
    def expense_category(cls, value: str) -> str:
        value = value.strip()
        if not value or value.lower() == "income":
            raise ValueError("Choose an expense category")
        return value


class BudgetUpdate(BaseModel):
    monthly_budget: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)


class WhatIfRequest(BaseModel):
    cuts: Dict[str, float] = Field(default_factory=dict, description="category -> percent to cut (0-100)")


# ---------- auth ----------
@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.post("/api/auth/register")
def register(body: Credentials, conn: sqlite3.Connection = Depends(get_conn)):
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    try:
        cur = conn.execute("INSERT INTO users (email, password_hash) VALUES (?, ?)",
                           (email, hash_password(body.password)))
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    conn.commit()  # writes are committed before replying, so the client's next request sees them
    return {"token": create_token(cur.lastrowid), "email": email}


@app.post("/api/auth/login")
def login(body: Credentials, conn: sqlite3.Connection = Depends(get_conn)):
    email = body.email.strip().lower()
    row = conn.execute("SELECT id, password_hash FROM users WHERE email = ?", (email,)).fetchone()
    if row is None or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Wrong email or password")
    return {"token": create_token(row["id"]), "email": email}


@app.get("/api/me")
def me(user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    row = conn.execute("SELECT id, email, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row)


# ---------- data ----------
@app.post("/api/transactions/upload")
def upload(file: UploadFile = File(...), replace: bool = Form(False),
                 user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    data = file.file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large (max 5 MB)")
    try:
        df = parse_transactions_csv(data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    result = services.import_dataframe(conn, user_id, df, replace=replace)
    conn.commit()
    return result


@app.post("/api/demo/load")
def load_demo(variant: str = Query("bank", pattern="^(bank|labelled)$"),
              user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    """Loads the bundled synthetic sample so the app can be tried without a bank export."""
    path = os.path.join(SAMPLE_DIR, SAMPLES[variant])
    with open(path, "rb") as f:
        df = parse_transactions_csv(f.read())
    result = services.import_dataframe(conn, user_id, df, replace=True)
    conn.commit()
    return result


@app.get("/api/transactions")
def transactions(month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"), category: Optional[str] = None,
                 q: Optional[str] = None, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                 user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    return services.list_transactions(conn, user_id, month, category, q, limit, offset)


@app.patch("/api/transactions/{txn_id}")
def correct(txn_id: int, body: CategoryUpdate, user_id: int = Depends(current_user),
            conn: sqlite3.Connection = Depends(get_conn)):
    result = services.correct_category(conn, user_id, txn_id, body.category)
    if result is None:
        raise HTTPException(status_code=404, detail="Expense transaction not found")
    conn.commit()
    return result


@app.delete("/api/transactions")
def reset(user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    services.clear_transactions(conn, user_id)
    conn.commit()
    return {"deleted": True}


@app.get("/api/categories")
def categories(user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    return {"categories": services.list_categories(conn, user_id)}


# ---------- intelligence ----------
@app.get("/api/dashboard")
def dashboard(user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    return services.build_dashboard(conn, user_id)


@app.get("/api/ml/status")
def ml_status(user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    return services.ml_status(conn, user_id)


@app.put("/api/budget")
def budget(body: BudgetUpdate, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    services.set_budget(conn, user_id, body.monthly_budget)
    conn.commit()
    return {"monthly_budget": body.monthly_budget}


@app.post("/api/whatif")
def whatif(body: WhatIfRequest, user_id: int = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    result = services.run_what_if(conn, user_id, body.cuts)
    if result is None:
        raise HTTPException(status_code=404, detail="Upload transactions first")
    return result


# ---------- frontend ----------
# In production the built frontend is served from here too. Mounted last so the API routes win.
STATIC_DIR = os.environ.get("DOPPEL_STATIC", os.path.join(os.path.dirname(SAMPLE_DIR), "..", "frontend", "dist"))
if os.path.isdir(STATIC_DIR):
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="frontend")
