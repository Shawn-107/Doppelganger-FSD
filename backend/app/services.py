"""Glue between the database and the ML modules."""
import sqlite3
from typing import Optional

import pandas as pd

from .ml.anomaly import detect_anomalies
from .ml.categorizer import (CONFIDENCE_THRESHOLD, RULES, SOURCE_WEIGHTS, TRANSFERS, Categorizer, cv_accuracy,
                             normalise_category, rule_category)
from .ml.forecast import forecast_month
from .ml.insights import driver_insights
from .ml.whatif import recommend, remaining_by_category, what_if

COLUMNS = ["id", "date", "description", "amount", "kind", "category", "category_source", "confidence"]


# ---------- data access ----------
def load_df(conn: sqlite3.Connection, user_id: int) -> pd.DataFrame:
    rows = conn.execute(
        "SELECT id, date, description, amount, kind, category, category_source, confidence "
        "FROM transactions WHERE user_id = ? ORDER BY date, id", (user_id,)).fetchall()
    df = pd.DataFrame([dict(r) for r in rows], columns=COLUMNS)
    df["date"] = pd.to_datetime(df["date"])
    return df


def get_budget(conn: sqlite3.Connection, user_id: int) -> Optional[float]:
    row = conn.execute("SELECT monthly_budget FROM settings WHERE user_id = ?", (user_id,)).fetchone()
    return float(row["monthly_budget"]) if row and row["monthly_budget"] is not None else None


def set_budget(conn: sqlite3.Connection, user_id: int, value: Optional[float]) -> None:
    conn.execute("INSERT INTO settings (user_id, monthly_budget) VALUES (?, ?) "
                 "ON CONFLICT(user_id) DO UPDATE SET monthly_budget = excluded.monthly_budget", (user_id, value))


def clear_transactions(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("DELETE FROM transactions WHERE user_id = ?", (user_id,))


# ---------- import + categorisation ----------
def import_dataframe(conn: sqlite3.Connection, user_id: int, df: pd.DataFrame, replace: bool = False) -> dict:
    if replace:
        clear_transactions(conn, user_id)
    records = []
    for r in df.itertuples(index=False):
        given = normalise_category(r.category) if isinstance(r.category, str) and r.category.strip() else None
        if r.kind == "income":
            # Money arriving from your own savings is a transfer, not income.
            moved = TRANSFERS in (given, rule_category(r.description))
            cat, src = TRANSFERS if moved else "Income", "rule"
        elif given:
            cat, src = given, "imported"
        else:
            rc = rule_category(r.description)
            cat, src = (rc, "rule") if rc else (None, None)
        records.append((user_id, r.date, r.description, float(r.amount), r.kind, cat, src))
    conn.executemany(
        "INSERT INTO transactions (user_id, date, description, amount, kind, category, category_source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)", records)
    stats = recategorize(conn, user_id)
    stats["imported"] = len(records)
    stats["skipped_rows"] = int(df.attrs.get("skipped", 0))
    return stats


def recategorize(conn: sqlite3.Connection, user_id: int) -> dict:
    """Train on every labelled expense, then (re)label rows the model owns. Returns how many labels changed."""
    df = load_df(conn, user_id)
    exp = df[df["kind"] == "expense"]
    labeled = exp[exp["category_source"].isin(list(SOURCE_WEIGHTS))]
    todo = exp[exp["category_source"].isna() | (exp["category_source"] == "model")]

    model = Categorizer()
    model.fit(labeled["description"].tolist(), labeled["category"].tolist(),
              labeled["category_source"].map(SOURCE_WEIGHTS).tolist())

    changed = 0
    updates = []
    if len(todo):
        for (_, row), (label, conf) in zip(todo.iterrows(), model.predict(todo["description"].tolist())):
            new_cat = label if conf >= CONFIDENCE_THRESHOLD else "Other"
            if new_cat != row["category"]:
                changed += 1
            updates.append((new_cat, conf, int(row["id"])))
        conn.executemany("UPDATE transactions SET category = ?, category_source = 'model', confidence = ? "
                         "WHERE id = ?", updates)
    return {"labelled_examples": int(len(labeled)), "model_labelled": int(len(todo)), "labels_changed": changed}


def correct_category(conn: sqlite3.Connection, user_id: int, txn_id: int, category: str) -> Optional[dict]:
    category = normalise_category(category)
    cur = conn.execute("UPDATE transactions SET category = ?, category_source = 'user', confidence = 1.0 "
                       "WHERE id = ? AND user_id = ? AND kind = 'expense'", (category, txn_id, user_id))
    if cur.rowcount == 0:
        return None
    stats = recategorize(conn, user_id)
    return {"retrained": True, "other_rows_relabelled": stats["labels_changed"], **stats}


def ml_status(conn: sqlite3.Connection, user_id: int) -> dict:
    df = load_df(conn, user_id)
    exp = df[df["kind"] == "expense"]
    counts = exp["category_source"].fillna("unlabelled").value_counts().to_dict()
    sure = exp[exp["category_source"].isin(list(SOURCE_WEIGHTS))]
    return {"expense_rows": int(len(exp)), "by_source": {k: int(v) for k, v in counts.items()},
            "user_corrections": int(counts.get("user", 0)),
            "cv_accuracy": cv_accuracy(sure["description"].tolist(), sure["category"].tolist())}


# ---------- dashboard ----------
def _spending(df: pd.DataFrame) -> pd.DataFrame:
    """Money actually spent: expense rows other than transfers."""
    return df[(df["kind"] == "expense") & (df["category"] != TRANSFERS)].copy()


def _transfers_in_month(df: pd.DataFrame, month: str) -> float:
    moved = df[(df["kind"] == "expense") & (df["category"] == TRANSFERS)]
    return round(float(moved[moved["date"].dt.strftime("%Y-%m") == month]["amount"].sum()), 2)


def _month_totals(exp: pd.DataFrame) -> list:
    g = exp.groupby(exp["date"].dt.strftime("%Y-%m"))["amount"].sum()
    return [{"month": m, "spent": round(float(v), 2)} for m, v in g.items()]


def _income_totals(inc: pd.DataFrame) -> dict:
    g = inc.groupby(inc["date"].dt.strftime("%Y-%m"))["amount"].sum()
    return {m: round(float(v), 2) for m, v in g.items()}


def _category_breakdown(exp: pd.DataFrame, month: str) -> list:
    sub = exp[exp["date"].dt.strftime("%Y-%m") == month]
    g = sub.groupby(sub["category"].fillna("Other"))["amount"].sum().sort_values(ascending=False)
    total = g.sum() or 1.0
    return [{"category": c, "amount": round(float(v), 2), "share": round(float(v / total), 3)} for c, v in g.items()]


def _default_budget(exp: pd.DataFrame, as_of: pd.Timestamp) -> Optional[float]:
    current = as_of.to_period("M")
    prior = exp[exp["date"].dt.to_period("M") < current]
    totals = prior.groupby(prior["date"].dt.to_period("M"))["amount"].sum()
    if len(totals) == 0:
        return None
    return float(round(totals.median() / 500.0) * 500.0)


def build_dashboard(conn: sqlite3.Connection, user_id: int) -> dict:
    df = load_df(conn, user_id)
    if df.empty:
        return {"empty": True}
    if not (df["kind"] == "expense").any():
        return {"empty": True}
    exp = _spending(df)
    inc = df[(df["kind"] == "income") & (df["category"] != TRANSFERS)].copy()

    as_of = df["date"].max()
    saved_budget = get_budget(conn, user_id)
    budget = saved_budget if saved_budget is not None else _default_budget(exp, as_of)

    fc = forecast_month(exp, as_of, budget)
    remaining = remaining_by_category(exp, as_of, fc["forecast_total"], fc["spent_so_far"])
    month = fc["month"]
    prev_month = (as_of.to_period("M") - 1).strftime("%Y-%m")

    return {
        "empty": False,
        "as_of": fc["as_of"],
        "month": month,
        "budget": budget,
        "budget_is_default": saved_budget is None,
        "forecast": fc,
        "monthly_totals": _month_totals(exp),
        "monthly_income": _income_totals(inc),
        "transfers_this_month": _transfers_in_month(df, month),
        "category_this_month": _category_breakdown(exp, month),
        "category_prev_month": _category_breakdown(exp, prev_month),
        "expected_remaining_by_category": {k: round(v, 2) for k, v in remaining.items()},
        "anomalies": detect_anomalies(exp),
        "insights": driver_insights(exp, inc),
        "recommendation": recommend(remaining, fc["forecast_total"], budget),
        "counts": {"transactions": int(len(df)), "expenses": int(len(exp)), "income": int(len(inc))},
    }


def run_what_if(conn: sqlite3.Connection, user_id: int, cuts: dict) -> Optional[dict]:
    df = load_df(conn, user_id)
    if not (df["kind"] == "expense").any():
        return None
    exp = _spending(df)
    as_of = df["date"].max()
    budget = get_budget(conn, user_id) or _default_budget(exp, as_of)
    fc = forecast_month(exp, as_of, budget)
    remaining = remaining_by_category(exp, as_of, fc["forecast_total"], fc["spent_so_far"])
    result = what_if(remaining, fc["forecast_total"], cuts, budget)
    result["baseline_forecast"] = fc["forecast_total"]
    result["expected_remaining_by_category"] = {k: round(v, 2) for k, v in remaining.items()}
    return result


def list_transactions(conn: sqlite3.Connection, user_id: int, month: Optional[str] = None,
                      category: Optional[str] = None, q: Optional[str] = None,
                      limit: int = 50, offset: int = 0) -> dict:
    where, params = ["user_id = ?"], [user_id]
    if month:
        where.append("substr(date, 1, 7) = ?")
        params.append(month)
    if category:
        where.append("category = ?")
        params.append(category)
    if q:
        where.append("description LIKE ?")
        params.append(f"%{q}%")
    clause = " AND ".join(where)
    total = conn.execute(f"SELECT COUNT(*) AS n FROM transactions WHERE {clause}", params).fetchone()["n"]
    rows = conn.execute(
        f"SELECT id, date, description, amount, kind, category, category_source, confidence "
        f"FROM transactions WHERE {clause} ORDER BY date DESC, id DESC LIMIT ? OFFSET ?",
        params + [limit, offset]).fetchall()
    return {"total": total, "items": [dict(r) for r in rows]}


def list_categories(conn: sqlite3.Connection, user_id: int) -> list:
    """The built-in expense categories plus any others found in the user's data."""
    rows = conn.execute("SELECT DISTINCT category FROM transactions WHERE user_id = ? AND kind = 'expense' "
                        "AND category IS NOT NULL ORDER BY category", (user_id,)).fetchall()
    return sorted(set(RULES) | {"Other"} | {r["category"] for r in rows})
