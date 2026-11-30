"""Anomaly detection: Isolation Forest over amount, amount relative to the category's usual size,
weekday and category. Only unusually large spends are reported."""
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

MIN_RATIO = 3.0  # must also be at least this many times the category's median spend


def detect_anomalies(exp: pd.DataFrame, top: int = 8) -> list:
    """exp columns: id, date (datetime), description, amount, category."""
    if len(exp) < 40:
        return []
    d = exp.copy()
    d["cat"] = d["category"].fillna("Other")
    median = d.groupby("cat")["amount"].transform("median")
    d["ratio"] = d["amount"] / median
    X = np.column_stack([
        np.log1p(d["amount"].to_numpy()),
        np.log(d["ratio"].clip(lower=0.05).to_numpy()),
        d["date"].dt.day_of_week.to_numpy(),
        pd.factorize(d["cat"])[0],
    ])
    iso = IsolationForest(n_estimators=200, contamination=0.03, random_state=42).fit(X)
    score = -iso.score_samples(X)
    flagged = (iso.predict(X) == -1) & (d["ratio"].to_numpy() >= MIN_RATIO)
    d = d.assign(score=score)[flagged].sort_values("score", ascending=False).head(top)
    out = []
    for _, r in d.iterrows():
        typical = float(median.loc[r.name])
        out.append({
            "id": int(r["id"]),
            "date": r["date"].strftime("%Y-%m-%d"),
            "description": r["description"],
            "category": r["cat"],
            "amount": round(float(r["amount"]), 2),
            "typical_amount": round(typical, 2),
            "times_typical": round(float(r["ratio"]), 1),
            "reason": f"{r['ratio']:.1f}x your typical {r['cat']} spend (typical {typical:,.0f})",
            "score": round(float(r["score"]), 3),
        })
    return out
