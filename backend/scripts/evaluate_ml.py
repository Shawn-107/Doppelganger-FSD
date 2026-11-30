"""Measures the ML modules against the synthetic ground truth. Run: python scripts/evaluate_ml.py"""
import json
import os
import sys
import tempfile

import numpy as np
import pandas as pd

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
os.environ["DOPPEL_DB"] = os.path.join(tempfile.mkdtemp(), "eval.db")

from app import db, services  # noqa: E402
from app.ingest import parse_transactions_csv  # noqa: E402
from app.ml.forecast import forecast_month  # noqa: E402
from app.security import hash_password  # noqa: E402

SAMPLES = os.path.join(ROOT, "sample_data")


def read(name):
    with open(os.path.join(SAMPLES, name), "rb") as f:
        return f.read()


def accuracy_vs_truth(conn, uid, truth_df):
    df = services.load_df(conn, uid)
    exp = df[df["kind"] == "expense"].reset_index(drop=True)
    exp["truth"] = truth_df[truth_df["kind"] == "expense"]["category"].str.title().reset_index(drop=True)
    return exp


def main():
    db.init_db()
    results = {}
    with db.session() as conn:
        conn.execute("INSERT INTO users (email, password_hash) VALUES ('eval@x.com', ?)", (hash_password("x"),))
        uid = conn.execute("SELECT id FROM users").fetchone()["id"]

        truth = parse_transactions_csv(read("daily_transactions_sample.csv"))
        bank = parse_transactions_csv(read("bank_statement_sample.csv"))
        assert len(truth) == len(bank)
        services.import_dataframe(conn, uid, bank)

        # 1) Categoriser learning curve with a simulated user who fixes mistakes
        curve = {}
        exp = accuracy_vs_truth(conn, uid, truth)
        owned = exp[exp["category_source"] != "user"]
        curve[0] = round(float((owned["category"] == owned["truth"]).mean()), 3)
        by_source = owned.assign(ok=owned["category"] == owned["truth"]).groupby("category_source")["ok"].mean()
        results["categoriser_by_source_at_0_corrections"] = {k: round(float(v), 3) for k, v in by_source.items()}
        corrections = 0
        for target in (5, 10, 20, 40):
            while corrections < target:
                exp = accuracy_vs_truth(conn, uid, truth)
                wrong = exp[(exp["category_source"] == "model") & (exp["category"] != exp["truth"])]
                if wrong.empty:
                    break
                # user fixes the least-confident mistake first
                row = wrong.sort_values("confidence").iloc[0]
                services.correct_category(conn, uid, int(row["id"]), row["truth"])
                corrections += 1
            exp = accuracy_vs_truth(conn, uid, truth)
            owned = exp[exp["category_source"] != "user"]
            curve[corrections] = round(float((owned["category"] == owned["truth"]).mean()), 3)
        results["categoriser_accuracy_vs_corrections"] = curve

        # 2) Forecast backtest on complete months
        df = services.load_df(conn, uid)
        exp_all = df[df["kind"] == "expense"]
        errs = []
        for month in ["2026-08", "2026-09", "2026-10"]:
            actual = exp_all[exp_all["date"].dt.strftime("%Y-%m") == month]["amount"].sum()
            for day in (10, 15, 20):
                as_of = pd.Timestamp(f"{month}-{day:02d}")
                fc = forecast_month(exp_all[exp_all["date"] <= as_of], as_of, None)
                errs.append({"month": month, "as_of_day": day, "forecast": fc["forecast_total"],
                             "actual": round(float(actual), 2),
                             "pct_error": round(abs(fc["forecast_total"] - actual) / actual * 100, 1)})
        results["forecast_backtest"] = errs
        results["forecast_mape_percent"] = round(float(np.mean([e["pct_error"] for e in errs])), 1)
        naive = []
        for month in ["2026-08", "2026-09", "2026-10"]:
            actual = exp_all[exp_all["date"].dt.strftime("%Y-%m") == month]["amount"].sum()
            for day in (10, 15, 20):
                as_of = pd.Timestamp(f"{month}-{day:02d}")
                spent = exp_all[(exp_all["date"] <= as_of) & (exp_all["date"].dt.strftime("%Y-%m") == month)]["amount"].sum()
                naive.append(abs(spent / day * as_of.days_in_month - actual) / actual * 100)
        results["naive_run_rate_mape_percent"] = round(float(np.mean(naive)), 1)

        # 3) Dashboard: anomalies + insights
        dash = services.build_dashboard(conn, uid)
        planted = {"APOLLO HOSPITALS", "IRCTC TRAVEL BOOKING", "AMAZON LAPTOP BAG"}
        found = {p for p in planted for a in dash["anomalies"] if p in a["description"]}
        results["anomalies_flagged"] = [{"date": a["date"], "description": a["description"], "amount": a["amount"],
                                         "reason": a["reason"]} for a in dash["anomalies"]]
        results["planted_anomalies_found"] = f"{len(found)}/{len(planted)}"
        results["insights"] = dash["insights"]
        results["forecast_now"] = {k: v for k, v in dash["forecast"].items() if k != "path"}
        results["recommendation"] = dash["recommendation"]
    print(json.dumps(results, indent=2, default=str))
    with open(os.path.join(ROOT, "evaluation_results.json"), "w") as f:
        json.dump(results, f, indent=2, default=str)


if __name__ == "__main__":
    main()
