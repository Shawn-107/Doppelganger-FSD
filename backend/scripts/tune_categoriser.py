"""Shows what each pair of thresholds costs and gains. Run: python scripts/tune_categoriser.py

Used to choose the categoriser's thresholds. Because they were chosen by looking at these datasets, their scores
at the chosen values are somewhat optimistic.
"""
import json

import evaluate_real_data as real  # sets up a temporary database
from app import db, services
from app.ml import categorizer


# (similarity threshold, probability threshold)
SETTINGS = [(0.0, 0.35), (0.3, 0.35), (0.4, 0.35), (0.5, 0.35), (0.6, 0.35),
            (0.0, 0.6), (0.0, 0.8), (0.0, 0.9), (0.4, 0.6), (0.4, 0.8)]


def sample_learning_curve(uid):
    """Accuracy on the bundled bank sample as a simulated user fixes the least certain mistakes."""
    truth = real.parse_transactions_csv(read("daily_transactions_sample.csv"))
    truth = truth[truth["kind"] == "expense"]["category"].str.title().reset_index(drop=True)
    curve, done = {}, 0
    with db.session() as conn:
        services.import_dataframe(conn, uid, real.parse_transactions_csv(read("bank_statement_sample.csv")), replace=True)
        for target in (0, 5, 10, 14):
            while True:
                df = services.load_df(conn, uid)
                exp = df[df["kind"] == "expense"].reset_index(drop=True)
                wrong = exp[(exp["category_source"] == "model") & (exp["category"] != truth)]
                if done >= target or wrong.empty:
                    break
                row = wrong.sort_values("confidence").iloc[0]
                services.correct_category(conn, uid, int(row["id"]), truth[row.name])
                done += 1
            own = exp["category_source"] != "user"
            curve[done] = round(float((exp["category"][own] == truth[own]).mean() * 100), 1)
    return curve


def read(name):
    with open(real.os.path.join(real.ROOT, "sample_data", name), "rb") as f:
        return f.read()


def main():
    db.init_db()
    with db.session() as conn:
        conn.execute("INSERT INTO users (email, password_hash) VALUES ('tune@example.com', 'x')")
    files = {"household": real.download(real.HOUSEHOLD), "moneydata": real.moneydata_csv(real.download(real.MONEYDATA))}
    for similarity, confidence in SETTINGS:
        categorizer.SIMILARITY_THRESHOLD, categorizer.CONFIDENCE_THRESHOLD = similarity, confidence
        result = {"similarity": similarity, "confidence": confidence,
                  "sample_accuracy_by_corrections": sample_learning_curve(1)}
        for name, raw in files.items():
            parsed = real.parse_transactions_csv(raw)
            later = real.categoriser_on_later_rows(parsed[parsed["kind"] == "expense"])
            none = real.without_labels(raw, parsed, 1)
            result[name] = {
                "later_rows_accuracy": later["accuracy_pct"], "new_description_accuracy": later["accuracy_on_never_seen_pct"],
                "unlabelled_file_shown_other": none["shown_as_other_pct"],
                "model_gave_category": none.get("model_gave_a_category_pct"),
                "model_category_correct": none.get("model_categories_correct_pct")}
        print("RESULT " + json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
