"""Tests the app on two public sets of real transactions. Run: python scripts/evaluate_real_data.py

The files are downloaded when the script runs and checked against known checksums; they are not stored in this
repository.
  - "Daily Household Transactions" (India, 2015-2018), a public Kaggle file mirrored on GitHub.
  - MoneyData (UK bank account, 2015-2022), R. Laramee, University of Nottingham, CC BY 4.0,
    https://doi.org/10.17632/dnxtg6n4rv.1 - converted here from .xlsx to .csv, with its mixed date cells repaired.
Only totals and scores are saved to real_data_results.json, never individual transactions.
"""
import csv
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["DOPPEL_DB"] = os.path.join(tempfile.mkdtemp(), "real.db")

from app import db, services  # noqa: E402
from app.ingest import parse_transactions_csv  # noqa: E402
from app.ml.anomaly import detect_anomalies  # noqa: E402
from app.ml.categorizer import Categorizer, clean_text, rule_category  # noqa: E402
from app.ml.forecast import forecast_month  # noqa: E402
from app.ml.insights import driver_insights  # noqa: E402
from app.ml.whatif import recommend, remaining_by_category  # noqa: E402

HOUSEHOLD = ("https://raw.githubusercontent.com/Rayyan9477/Household-Transactions-Analysis-and-Clustering/HEAD/"
             "Daily%20Household%20Transactions.csv",
             "809f267062e4333d3e05532d9d1b2568fced670a1c2bcba141bdb80344e6cfc1")
MONEYDATA = ("https://data.mendeley.com/public-files/datasets/dnxtg6n4rv/files/"
             "36b3d359-2491-4282-850f-3f03e00fbfe3/file_downloaded",
             "716eaf9ad4a3cf60dc9c9c8a20ed9a917c545a1b5f139f40ed91d2104faa3ff7")
SHEET_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
# Money moved into savings or investments is not consumption. Each set is also scored without it.
TRANSFER_CATEGORIES = {"Savings", "Investment", "Account Transfer"}
# MoneyData's own categories that have a clear equivalent among the app's keyword-rule categories.
RULE_EQUIVALENT = {"Groceries": "Groceries", "Dine Out": "Food", "Bills": "Bills", "Travel": "Transport",
                   "Entertainment": "Entertainment", "Amazon": "Shopping", "Clothes": "Shopping",
                   "Other Shopping": "Shopping", "Fitness": "Health",
                   # the household file's names
                   "Food": "Food", "Transportation": "Transport", "Subscription": "Subscriptions",
                   "Health": "Health", "Apparel": "Shopping"}


def download(source):
    url, checksum = source
    request = urllib.request.Request(url, headers={"User-Agent": "dataset-evaluation"})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read()
    found = hashlib.sha256(data).hexdigest()
    if found != checksum:
        raise SystemExit(f"{url} changed: expected checksum {checksum}, got {found}")
    return data


def read_first_sheet(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        shared = ["".join(t.text or "" for t in si.iter(SHEET_NS + "t"))
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(SHEET_NS + "si")]
        rows = []
        for row in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(SHEET_NS + "row"):
            cells = {}
            for c in row.findall(SHEET_NS + "c"):
                column = 0
                for letter in re.match(r"[A-Z]+", c.get("r")).group():
                    column = column * 26 + ord(letter) - 64
                v = c.find(SHEET_NS + "v")
                if v is None:
                    cells[column - 1] = ""
                else:
                    cells[column - 1] = shared[int(v.text)] if c.get("t") == "s" else v.text
            rows.append([cells.get(i, "") for i in range(10)])
    return rows


def moneydata_csv(data):
    """Excel stored dates whose day is 12 or less as numbers, with day and month the wrong way round."""
    rows = read_first_sheet(data)
    header, body = rows[0], [r for r in rows[1:] if r[1]]
    dates = []
    for r in body:
        if "/" in r[1]:
            date = dt.datetime.strptime(r[1], "%d/%m/%Y").date()
        else:
            wrong = dt.date(1899, 12, 30) + dt.timedelta(days=int(float(r[1])))
            date = dt.date(wrong.year, wrong.day, wrong.month)
        dates.append(date)
        r[1] = date.strftime("%d/%m/%Y")
    assert all(a >= b for a, b in zip(dates, dates[1:])), "statement is newest-first once dates are repaired"
    out = io.StringIO()
    csv.writer(out).writerows([header] + body)
    return out.getvalue().encode()


def reference_totals(raw, name):
    """Expense count and sum worked out without the app's CSV reader."""
    amounts = []
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if name == "household":
            value = float(r["Amount"]) if r["Income/Expense"] != "Income" else 0
        else:
            value = float(r["Debit Amount"] or 0)
        if value > 0:
            amounts.append(value)
    return {"expense_rows": len(amounts), "expense_total": round(sum(amounts), 2)}


def score(errors):
    e = np.asarray(errors) * 100
    return {"median_error_pct": round(float(np.median(e)), 1), "mean_error_pct": round(float(e.mean()), 1)}


def backtest(exp):
    """Stand at day 10, 15 and 20 of each past month, forecast the month using only earlier rows, then compare."""
    periods = exp["date"].dt.to_period("M")
    days = exp.groupby(periods)["date"].agg(["min", "max"])
    complete = [p for p, row in days.iterrows() if row["min"].day <= 7 and row["max"].day >= 24]
    totals = exp.groupby(periods)["amount"].sum()
    errors = {"twin": [], "run_rate": [], "typical_month": []}
    inside, wins, samples = 0, 0, []
    for month in complete:
        earlier = [p for p in complete if p < month]
        if len(earlier) < 3:
            continue
        actual = float(totals[month])
        typical = float(np.median([totals[p] for p in earlier[-6:]]))
        for day in (10, 15, 20):
            as_of = pd.Timestamp(month.year, month.month, day)
            fc = forecast_month(exp[exp["date"] < as_of + pd.Timedelta(days=1)], as_of)
            guesses = {"twin": fc["forecast_total"], "run_rate": fc["spent_so_far"] / day * as_of.days_in_month,
                       "typical_month": max(fc["spent_so_far"], typical)}
            for key, guess in guesses.items():
                errors[key].append(abs(guess - actual) / actual)
            inside += fc["forecast_low"] <= actual <= fc["forecast_high"]
            wins += errors["twin"][-1] < errors["typical_month"][-1]
            if day == 15:
                samples.append({"month": str(month), "twin_predicted": round(fc["forecast_total"]),
                                "you_spent": round(actual)})
    n = len(errors["twin"])
    return {"months_tested": n // 3, "forecasts": n, **{k: score(v) for k, v in errors.items()},
            "actual_inside_forecast_range_pct": round(100 * inside / n, 1),
            "twin_beats_typical_month_pct": round(100 * wins / n, 1), "last_12_months_at_day_15": samples[-12:]}


def categoriser_on_later_rows(exp):
    """Learn from the first 70% of labelled rows, in date order, and label the remaining 30%."""
    exp = exp[exp["category"].notna()].sort_values("date", kind="stable")
    cut = int(len(exp) * 0.7)
    train, test = exp.iloc[:cut], exp.iloc[cut:]
    model = Categorizer()
    model.fit(train["description"].tolist(), train["category"].tolist())
    guesses = np.array([p[0] for p in model.predict(test["description"].tolist())])
    labels = np.array([p[0] for p in model.decide(test["description"].tolist())])
    confident = labels == guesses  # rows where the model kept its guess instead of saying "Other"
    correct = labels == test["category"].to_numpy()
    seen = set(train["description"].map(clean_text))
    new = ~test["description"].map(clean_text).isin(seen).to_numpy()
    shown = correct
    pct = lambda mask: round(100 * float(mask.mean()), 1) if len(mask) else None
    return {"train_rows": int(len(train)), "test_rows": int(len(test)), "categories": int(train["category"].nunique()),
            "accuracy_pct": pct(shown), "accuracy_when_confident_pct": pct(correct[confident]),
            "confident_share_pct": pct(confident), "never_seen_descriptions_pct": pct(new),
            "accuracy_on_never_seen_pct": pct(shown[new]),
            "always_guess_commonest_category_pct": pct(test["category"].to_numpy() == train["category"].mode()[0])}


def without_labels(raw, truth, uid):
    """Import as a plain bank statement: no category column, so only keyword rules can provide labels."""
    frame = parse_transactions_csv(raw)
    frame["category"] = None
    with db.session() as conn:
        services.import_dataframe(conn, uid, frame, replace=True)
        got = services.load_df(conn, uid)
    got = got[got["kind"] == "expense"]
    share = got["category_source"].value_counts(normalize=True) * 100
    result = {"labelled_by_rules_pct": round(float(share.get("rule", 0)), 1),
              "shown_as_other_pct": round(float((got["category"] == "Other").mean() * 100), 1)}
    expected = truth["category"].str.strip().str.title().map(RULE_EQUIVALENT)
    # Rows come back in the order they were imported, so they line up with the file's own labels.
    wanted = expected[truth["kind"] == "expense"].to_numpy()
    known = pd.notna(wanted)
    if known.any():
        assert list(got["description"]) == list(truth[truth["kind"] == "expense"]["description"])
        by_model = known & (got["category_source"] == "model").to_numpy()
        result["final_label_correct_on_comparable_pct"] = round(
            float((got["category"].to_numpy()[known] == wanted[known]).mean() * 100), 1)
        guessed = by_model & (got["category"] != "Other").to_numpy()
        result["comparable_rows_left_to_model"] = int(by_model.sum())
        result["model_gave_a_category_pct"] = round(float(guessed.sum() / max(by_model.sum(), 1) * 100), 1)
        result["model_categories_correct_pct"] = round(
            float((got["category"].to_numpy()[guessed] == wanted[guessed]).mean() * 100), 1) if guessed.any() else None
    matched = frame.assign(expected=expected.to_numpy())
    matched = matched[(matched["kind"] == "expense") & matched["expected"].notna()]
    ruled = matched["description"].map(rule_category)
    if len(matched):
        result["comparable_rows"] = int(len(matched))
        result["rules_cover_comparable_pct"] = round(float(ruled.notna().mean() * 100), 1)
        hit = ruled[ruled.notna()] == matched["expected"][ruled.notna()]
        result["rules_correct_when_they_fire_pct"] = round(float(hit.mean() * 100), 1) if len(hit) else None
    return result


def insight_summary(exp, inc):
    found = driver_insights(exp, inc)
    return {"findings": [i["title"] for i in found["insights"]], "daily_model_cv_r2": found.get("cv_r2"),
            "days": found.get("days_analysed"), "note": found.get("note")}


def every_month_end(exp, inc):
    """The whole analysis must work, and produce valid numbers, as of any month in the history."""
    checked = 0
    for month in sorted(exp["date"].dt.to_period("M").unique()):
        as_of = exp[exp["date"].dt.to_period("M") == month]["date"].max().normalize()
        past = exp[exp["date"] < as_of + pd.Timedelta(days=1)]
        fc = forecast_month(past, as_of, 1000.0)
        remaining = remaining_by_category(past, as_of, fc["forecast_total"], fc["spent_so_far"])
        json.dumps([fc, remaining, recommend(remaining, fc["forecast_total"], 1000.0), detect_anomalies(past),
                    driver_insights(past, inc[inc["date"] <= as_of])], allow_nan=False)
        checked += 1
    return checked


def evaluate(name, raw, uid):
    parsed = parse_transactions_csv(raw)
    expenses = parsed[parsed["kind"] == "expense"]
    result = {"rows": int(len(parsed)), "skipped_rows": int(parsed.attrs["skipped"]),
              "from": parsed["date"].min(), "to": parsed["date"].max(),
              "app_totals": {"expense_rows": int(len(expenses)),
                             "expense_total": round(float(expenses["amount"].sum()), 2)},
              "independent_totals": reference_totals(raw, name),
              "distinct_descriptions": int(parsed["description"].nunique()),
              "description_is_just_the_category_pct": round(float(
                  (parsed["description"] == parsed["category"]).mean() * 100), 1)}
    start = time.time()
    with db.session() as conn:
        services.import_dataframe(conn, uid, parsed, replace=True)
        result["import_seconds"] = round(time.time() - start, 1)
        df = services.load_df(conn, uid)
        start = time.time()
        dashboard = services.build_dashboard(conn, uid)
        json.dumps(dashboard, allow_nan=False)
        result["dashboard_seconds"] = round(time.time() - start, 1)
        result["app_shown_categoriser_accuracy"] = services.ml_status(conn, uid)["cv_accuracy"]
    exp, inc = df[df["kind"] == "expense"], df[df["kind"] == "income"]
    spending = exp[~exp["category"].str.strip().str.title().isin(TRANSFER_CATEGORIES)]
    if name == "household":
        moved = parse_transactions_csv(raw.replace(b",Transfer-Out,", b",Income,"))
        keys = set(map(tuple, moved[moved["kind"] == "expense"][["date", "description", "amount"]].values))
        spending = spending[[(d.strftime("%Y-%m-%d"), s, a) in keys for d, s, a in
                             zip(spending["date"], spending["description"], spending["amount"])]]
    result["transfers_share_of_expense_pct"] = round(
        100 * (1 - float(spending["amount"].sum() / exp["amount"].sum())), 1)
    result["forecast_as_imported"] = backtest(exp)
    result["forecast_without_transfers"] = backtest(spending)
    result["categoriser_on_later_rows"] = categoriser_on_later_rows(expenses)
    result["without_category_column"] = without_labels(raw, parsed, uid)
    middle = spending["date"].min() + (spending["date"].max() - spending["date"].min()) / 2
    result["insights"] = {
        "all_history": insight_summary(spending, inc),
        "first_half": insight_summary(spending[spending["date"] <= middle], inc[inc["date"] <= middle]),
        "second_half": insight_summary(spending[spending["date"] > middle], inc[inc["date"] > middle]),
    }
    anomalies = detect_anomalies(spending)
    result["unusual_spends"] = [{"category": a["category"], "times_typical": a["times_typical"]} for a in anomalies]
    result["month_ends_checked"] = every_month_end(exp, inc)
    return result


def main():
    db.init_db()
    with db.session() as conn:
        for i in (1, 2):
            conn.execute("INSERT INTO users (email, password_hash) VALUES (?, 'x')", (f"real{i}@example.com",))
    results = {"household": evaluate("household", download(HOUSEHOLD), 1),
               "moneydata": evaluate("moneydata", moneydata_csv(download(MONEYDATA)), 2)}
    with open(os.path.join(ROOT, "real_data_results.json"), "w") as f:
        json.dump(results, f, indent=2)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
