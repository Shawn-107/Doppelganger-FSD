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
                    "merchant", "transaction details", "transaction remarks", "transaction description"],
    "amount": ["amount", "amt", "transaction amount"],
    "debit": ["debit", "withdrawal", "withdrawals", "withdrawal amt.", "withdrawal amount", "debit amount", "dr"],
    "credit": ["credit", "deposit", "deposits", "deposit amt.", "deposit amount", "credit amount", "cr"],
    "kind": ["income/expense", "type", "transaction type", "dr/cr"],
    "category": ["category"],
    "subcategory": ["subcategory", "sub category"],
}


INCOME_WORDS = {"cr", "credit", "deposit", "income", "transfer-in"}
EXPENSE_WORDS = {"dr", "debit", "withdrawal", "expense", "transfer-out"}
MAX_AMOUNT = 1e15
YEARS = (1970, 2100)


def _header(name) -> str:
    """Lower-case with any bracketed unit removed: 'Withdrawal Amount (INR )' -> 'withdrawal amount'."""
    return " ".join(re.sub(r"\([^)]*\)", " ", str(name)).lower().split())


def _find_all(columns, key) -> list:
    lookup = {_header(c): c for c in columns}
    return [lookup[alias] for alias in ALIASES[key] if alias in lookup]


def _find(columns, key):
    found = _find_all(columns, key)
    return found[0] if found else None


def _to_number(series: pd.Series) -> pd.Series:
    cleaned = series.astype(str).str.replace(r"(?i)rs\.?|inr|/-", "", regex=True)
    cleaned = cleaned.str.replace(r"[^\d.\-]", "", regex=True).str.rstrip(".-")
    # Plain numbers first: stripping letters would break scientific notation such as 7E-2.
    plain = pd.to_numeric(series.astype(str).str.strip(), errors="coerce")
    numbers = plain.fillna(pd.to_numeric(cleaned, errors="coerce"))
    return numbers.where(numbers.abs() < MAX_AMOUNT)


def _parse_dates(series: pd.Series) -> pd.Series:
    """Year-first dates (2026-09-06) are read as Y-M-D; everything else as day-first (06/09/2026 = 6 Sep)."""
    # Only the calendar date matters, so drop any time and time zone.
    s = series.astype(str).str.replace(r"(?:T|\s+)\d{1,2}:\d{2}.*$", "", regex=True)
    s = s.str.replace(r"\s*(?:Z|[+-]\d{2}:\d{2})\s*$", "", regex=True).str.strip()
    year_first = s.str.match(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}")
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    for mask, order in ((year_first, {"yearfirst": True, "dayfirst": False}), (~year_first, {"dayfirst": True})):
        if mask.any():
            # utc=True keeps odd leftovers that look like time zones from changing the column's type.
            parsed = pd.to_datetime(s[mask], errors="coerce", format="mixed", utc=True, **order).dt.tz_localize(None)
            # Implausible years are bad data, and some do not fit the column's date type.
            parsed = parsed.where(parsed.dt.year.between(*YEARS))
            out[mask] = parsed.astype("datetime64[ns]")
    return out


def _direction(value: str) -> str:
    return str(value).strip().lower().rstrip(".")


def _is_income(value: str) -> bool:
    v = _direction(value)
    return v.startswith("inc") or v in INCOME_WORDS


def _says_direction(value: str) -> bool:
    v = _direction(value)
    return _is_income(v) or v.startswith("exp") or v in EXPENSE_WORDS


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
    # A "Type" column often holds the payment method (UPI, NEFT). Use it only if it says which way money moved.
    c_kind = next((c for c in _find_all(raw.columns, "kind") if raw[c].map(_says_direction).any()), None)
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

    if c_kind:
        # A row the file itself calls a transfer stays one, whatever its category says.
        moved = raw[c_kind].map(lambda v: _direction(v).startswith("transfer")).to_numpy()
        out.loc[moved, "category"] = "Transfers"

    before = len(out)
    out = out.dropna(subset=["date", "amount"])
    out = out[out["amount"] > 0]
    if out.empty:
        raise ValueError("No valid rows found. Check the date and amount formats.")
    out["date"] = out["date"].dt.strftime("%Y-%m-%d")
    out = out.sort_values("date", kind="stable").reset_index(drop=True)
    out.attrs["skipped"] = before - len(out)
    return out
