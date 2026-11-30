"""CSV parsing. Accepts the 'Daily Transactions' layout and generic bank/UPI exports.

Recognised columns (case-insensitive):
  date         : Date, Transaction Date, Txn Date, Value Date, Posted Date
  description  : Description, Note, Narration, Details, Particulars, Remarks, Merchant
  amount       : Amount, Amt, Transaction Amount
  debit/credit : Debit / Withdrawal  and  Credit / Deposit (instead of a single amount)
  kind         : Income/Expense, Type, Transaction Type, Dr/Cr
  category     : Category (used as a training label when present)
  subcategory  : Subcategory (used as description when no note exists)

Sign rule when there is only an amount column and no kind column:
  - if any amounts are negative: negative = expense, positive = income
  - if all amounts are positive: every row is an expense
"""
import io
import re

import pandas as pd

ALIASES = {
    "date": ["date", "transaction date", "txn date", "value date", "posted date", "tran date"],
    "description": ["description", "note", "narration", "details", "particulars", "remarks",
                    "merchant", "transaction details", "transaction remarks"],
    "amount": ["amount", "amt", "transaction amount"],
    "debit": ["debit", "withdrawal", "withdrawals", "withdrawal amt.", "debit amount", "dr"],
    "credit": ["credit", "deposit", "deposits", "deposit amt.", "credit amount", "cr"],
    "kind": ["income/expense", "type", "transaction type", "dr/cr"],
    "category": ["category"],
    "subcategory": ["subcategory", "sub category"],
}


def _find(columns, key):
    lookup = {str(c).strip().lower(): c for c in columns}
    for alias in ALIASES[key]:
        if alias in lookup:
            return lookup[alias]
    return None


def _to_number(series: pd.Series) -> pd.Series:
    cleaned = series.astype(str).str.replace(r"[^\d.\-]", "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce")


def _parse_dates(series: pd.Series) -> pd.Series:
    """Year-first dates (2026-09-06) are read as Y-M-D; everything else as day-first (06/09/2026 = 6 Sep)."""
    s = series.astype(str).str.strip()
    year_first = s.str.match(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}")
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    if year_first.any():
        out[year_first] = pd.to_datetime(s[year_first], yearfirst=True, dayfirst=False,
                                         errors="coerce", format="mixed")
    if (~year_first).any():
        out[~year_first] = pd.to_datetime(s[~year_first], dayfirst=True, errors="coerce", format="mixed")
    return out


def _is_income(value: str) -> bool:
    v = str(value).strip().lower()
    return v.startswith("inc") or v in {"cr", "credit", "deposit", "income"}


def parse_transactions_csv(data: bytes) -> pd.DataFrame:
    """Returns DataFrame[date(YYYY-MM-DD str), description, amount(>0), kind, category|None]."""
    raw = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding_errors="replace")
    if raw.empty:
        raise ValueError("The CSV file has no rows.")

    c_date = _find(raw.columns, "date")
    c_desc = _find(raw.columns, "description")
    c_amount = _find(raw.columns, "amount")
    c_debit = _find(raw.columns, "debit")
    c_credit = _find(raw.columns, "credit")
    c_kind = _find(raw.columns, "kind")
    c_cat = _find(raw.columns, "category")
    c_sub = _find(raw.columns, "subcategory")

    if c_date is None:
        raise ValueError("No date column found. Expected a column named Date.")
    if c_amount is None and not (c_debit or c_credit):
        raise ValueError("No amount column found. Expected Amount, or Debit and Credit columns.")

    out = pd.DataFrame()
    out["date"] = _parse_dates(raw[c_date])

    desc = raw[c_desc].str.strip() if c_desc else pd.Series([""] * len(raw))
    if c_sub:
        sub = raw[c_sub].str.strip()
        desc = desc.where(desc != "", sub)
    if c_cat:
        desc = desc.where(desc != "", raw[c_cat].str.strip())
    out["description"] = desc.where(desc != "", "Unknown")

    if c_amount is not None and not (c_debit and c_credit):
        amt = _to_number(raw[c_amount])
        if c_kind:
            kind = raw[c_kind].map(lambda v: "income" if _is_income(v) else "expense")
        elif (amt < 0).any():
            kind = amt.map(lambda v: "income" if v > 0 else "expense")
        else:
            kind = pd.Series(["expense"] * len(raw))
        out["amount"] = amt.abs()
        out["kind"] = kind
    else:
        debit = _to_number(raw[c_debit]).fillna(0) if c_debit else pd.Series([0.0] * len(raw))
        credit = _to_number(raw[c_credit]).fillna(0) if c_credit else pd.Series([0.0] * len(raw))
        out["amount"] = debit.where(debit > 0, credit)
        out["kind"] = ["expense" if d > 0 else "income" for d in debit]

    if c_cat:
        cat = raw[c_cat].str.strip()
        out["category"] = cat.where(cat != "", None)
    else:
        out["category"] = None

    before = len(out)
    out = out.dropna(subset=["date", "amount"])
    out = out[out["amount"] > 0]
    if out.empty:
        raise ValueError("No valid rows found. Check the date and amount formats.")
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    out = out.sort_values("date", kind="stable").reset_index(drop=True)
    out.attrs["skipped"] = before - len(out)
    return out
