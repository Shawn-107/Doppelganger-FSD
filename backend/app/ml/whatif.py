"""What-if scenarios and recommendations on top of the forecast."""
import math
from typing import Dict, Optional

import pandas as pd

FIXED_CATEGORIES = {"Rent", "Bills", "Income"}


def remaining_by_category(exp: pd.DataFrame, as_of: pd.Timestamp, forecast_total: float, spent: float) -> Dict[str, float]:
    """Expected spend still to come this month, split by category using the user's historical mix after day d0."""
    if exp.empty:
        return {}
    d0 = as_of.day
    current = as_of.to_period("M")
    periods = exp["date"].dt.to_period("M")
    prior = exp[(periods < current) & (exp["date"].dt.day > d0)]
    base = prior if len(prior) > 0 else exp[exp["date"] >= as_of - pd.Timedelta(days=90)]
    # Trim one-off spikes so a single big purchase doesn't dominate the expected mix.
    cat_median = exp.groupby(exp["category"].fillna("Other"))["amount"].transform("median")
    base = base[base["amount"] <= 3.0 * cat_median.loc[base.index]]
    totals = base.groupby(base["category"].fillna("Other"))["amount"].sum()
    if totals.sum() <= 0:
        return {}
    share = totals / totals.sum()
    remaining_total = max(forecast_total - spent, 0.0)
    return {str(c): float(s * remaining_total) for c, s in share.items()}


def what_if(remaining: Dict[str, float], forecast_total: float, cuts: Dict[str, float],
            budget: Optional[float]) -> dict:
    """cuts: {category: percent to cut (0-100)} applied to the spend still expected this month."""
    savings = {}
    for cat, pct in cuts.items():
        pct = max(0.0, min(float(pct), 100.0))
        if pct > 0 and cat in remaining:
            savings[cat] = round(remaining[cat] * pct / 100.0, 2)
    total_saved = round(sum(savings.values()), 2)
    new_total = round(forecast_total - total_saved, 2)
    return {
        "savings_by_category": savings,
        "total_saved": total_saved,
        "new_forecast_total": new_total,
        "budget": budget,
        "within_budget": None if not budget else new_total <= budget,
    }


def recommend(remaining: Dict[str, float], forecast_total: float, budget: Optional[float]) -> dict:
    """Which flexible categories to trim, and by how much, to land within budget."""
    flexible = {c: v for c, v in remaining.items() if c not in FIXED_CATEGORIES and v > 0}
    top = sorted(flexible.items(), key=lambda kv: kv[1], reverse=True)[:3]
    if not top:
        return {"status": "no data", "suggestions": []}
    top_total = sum(v for _, v in top)

    if not budget or forecast_total <= budget:
        status, pct = ("on track" if budget else "no budget set"), 10.0
        goal = None
    else:
        needed = forecast_total - budget
        # Whole percentages, rounded up, so applying the suggestion really does land within budget.
        pct = float(min(math.ceil(needed / top_total * 100.0), 60))
        status = "over budget"
        goal = round(needed, 2)

    suggestions = [{"category": c, "expected_remaining": round(v, 2), "suggested_cut_percent": round(pct, 1),
                    "saves": round(v * pct / 100.0, 2)} for c, v in top]
    total_saves = round(sum(s["saves"] for s in suggestions), 2)
    return {"status": status, "amount_over_budget": goal, "total_saves": total_saves,
            "achievable": None if goal is None else total_saves >= goal - 0.5,
            "suggestions": suggestions}
