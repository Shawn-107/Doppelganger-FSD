"""AI-derived behaviour insights.

A gradient-boosting model learns daily spend from calendar features (weekday, and either days since payday
or day of month). Permutation importance on a held-out final stretch of days decides WHICH pattern is
worth reporting; effect sizes are then measured from the data. Nothing here hard-codes "weekends" or
"payday" as the finding: the model ranks the drivers, and the report follows the ranking.
"""
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.model_selection import KFold

FIXED_FOR_INSIGHTS = {"Rent", "Bills", "Subscriptions", "Income"}
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def detect_payday(inc: pd.DataFrame) -> Optional[int]:
    """Day of month on which the largest income usually arrives (needs >= 2 months)."""
    if inc.empty:
        return None
    inc = inc.assign(ym=inc["date"].dt.to_period("M"))
    top = inc.loc[inc.groupby("ym")["amount"].idxmax()]
    if len(top) < 2:
        return None
    days = top["date"].dt.day
    mode = int(days.mode().iloc[0])
    return mode if (days == mode).mean() >= 0.5 else None


def build_daily(exp: pd.DataFrame, payday: Optional[int]) -> pd.DataFrame:
    idx = pd.date_range(exp["date"].min().normalize(), exp["date"].max().normalize(), freq="D")
    spend = exp.groupby(exp["date"].dt.normalize())["amount"].sum().reindex(idx, fill_value=0.0)
    df = pd.DataFrame({"spend": spend})
    df["dow"] = df.index.day_of_week
    df["dom"] = df.index.day
    if payday is not None:
        df["days_since_payday"] = (df["dom"] - payday) % 31
    return df


def _category_lift(exp: pd.DataFrame, daily: pd.DataFrame, mask: pd.Series) -> Optional[Tuple[str, float]]:
    """Category contributing most to the difference in mean daily spend between mask days and other days."""
    e = exp.assign(day=exp["date"].dt.normalize())
    pivot = e.pivot_table(index="day", columns="category", values="amount", aggfunc="sum", fill_value=0.0)
    pivot = pivot.reindex(daily.index, fill_value=0.0)
    if mask.sum() == 0 or (~mask).sum() == 0:
        return None
    diff = pivot[mask.values].mean() - pivot[~mask.values].mean()
    cat = diff.abs().idxmax()
    return str(cat), float(diff[cat])


def _describe(feature: str, daily: pd.DataFrame, exp: pd.DataFrame, payday: Optional[int]) -> Optional[dict]:
    spend = daily["spend"]
    overall = spend.mean()
    if overall <= 0:
        return None

    if feature == "dow":
        weekend = daily["dow"] >= 5
        ratio = spend[weekend].mean() / max(spend[~weekend].mean(), 1e-9)
        if ratio >= 1.25 or ratio <= 0.8:
            mask, label = weekend, "weekends"
            if ratio < 0.05:  # "N times less" is meaningless, or infinite, when there is next to nothing
                title = "Almost none of your spending is dated on weekends"
            elif ratio >= 1:
                title = f"You spend {ratio:.1f}x more on weekends"
            else:
                title = f"You spend {1 / ratio:.1f}x less on weekends"
            detail = (f"Average {spend[weekend].mean():,.0f} per weekend day versus "
                      f"{spend[~weekend].mean():,.0f} on weekdays.")
            if ratio < 0.05:
                detail += " Some banks date weekend payments on the next working day."
        else:
            by_dow = spend.groupby(daily["dow"]).mean()
            best = int(by_dow.idxmax())
            ratio = by_dow[best] / overall
            mask, label = daily["dow"] == best, DAY_NAMES[best]
            title = f"{DAY_NAMES[best]} is your highest-spend day ({ratio:.1f}x your average)"
            detail = f"Average {by_dow[best]:,.0f} on {DAY_NAMES[best]}s versus {overall:,.0f} across all days."
    elif feature == "days_since_payday":
        mask = daily["days_since_payday"] <= 4
        ratio = spend[mask].mean() / max(spend[~mask].mean(), 1e-9)
        label = f"the first 5 days after payday (around day {payday})"
        title = (f"Your spending jumps {ratio:.1f}x right after payday" if ratio >= 1
                 else f"Your spending drops to {ratio:.1f}x right after payday")
        detail = (f"Average {spend[mask].mean():,.0f} per day in {label} versus "
                  f"{spend[~mask].mean():,.0f} for the rest of the month.")
    else:  # dom
        windows = {s: spend[(daily["dom"] >= s) & (daily["dom"] < s + 5)].mean() for s in range(1, 31, 5)}
        start = max(windows, key=windows.get)
        mask = (daily["dom"] >= start) & (daily["dom"] < start + 5)
        ratio = spend[mask].mean() / max(spend[~mask].mean(), 1e-9)
        label = f"days {start}-{start + 4} of the month"
        title = f"Your spending peaks on days {start}-{start + 4} of the month ({ratio:.1f}x)"
        detail = f"Average {spend[mask].mean():,.0f} per day versus {spend[~mask].mean():,.0f} on other days."

    lift = _category_lift(exp, daily, mask)
    top_cat = None
    if lift and lift[1] > 0:
        top_cat = lift[0]
        detail += f" Most of the extra comes from {top_cat}."
    return {"title": title, "detail": detail, "effect_ratio": round(float(ratio), 2),
            "top_category": top_cat, "pattern": label}


def driver_insights(exp: pd.DataFrame, inc: pd.DataFrame, max_items: int = 2) -> dict:
    """exp/inc: rows with date (datetime), amount, category."""
    if exp.empty:
        return {"insights": [], "note": "No expenses yet."}
    # Behaviour lives in discretionary spend; rent, bills and subscriptions are fixed by contract.
    discretionary = exp[~exp["category"].isin(FIXED_FOR_INSIGHTS)]
    exp = discretionary if len(discretionary) >= 20 else exp
    payday = detect_payday(inc)
    daily = build_daily(exp, payday)
    if len(daily) < 60:
        return {"insights": [], "note": f"Needs at least 60 days of history (have {len(daily)})."}

    feats = ["dow", "days_since_payday" if payday is not None else "dom"]
    X, y = daily[feats], np.log1p(daily["spend"])

    # 5-fold cross-validation over days. Features are calendar-only (no lags), so shuffled folds do not leak.
    # Permutation importance is measured on each held-out fold and averaged, so a pattern must hold
    # up on days the model never saw.
    folds = 5
    fold_importance, fold_r2 = [], []
    for train_idx, test_idx in KFold(folds, shuffle=True, random_state=0).split(X):
        # Heavily regularised: daily spend is noisy and a deeper model overfits (CV R2 went negative).
        model = GradientBoostingRegressor(n_estimators=100, max_depth=2, learning_rate=0.03,
                                          min_samples_leaf=12, subsample=0.8, random_state=0)
        model.fit(X.iloc[train_idx], y.iloc[train_idx])
        fold_r2.append(model.score(X.iloc[test_idx], y.iloc[test_idx]))
        pi = permutation_importance(model, X.iloc[test_idx], y.iloc[test_idx], n_repeats=10, random_state=0)
        fold_importance.append(pi.importances_mean)
    imp = np.array(fold_importance)
    means, sems = imp.mean(axis=0), imp.std(axis=0, ddof=1) / np.sqrt(folds)
    r2 = float(np.mean(fold_r2))

    ranked: List[Tuple[str, float, float]] = sorted(zip(feats, means, sems), key=lambda t: t[1], reverse=True)
    insights = []
    for feat, mean, sem in ranked:
        if mean > 0.01 and mean > 2 * sem and len(insights) < max_items:
            item = _describe(feat, daily, exp, payday)
            if item:
                item.update({"driver": feat, "importance": round(float(mean), 3)})
                insights.append(item)
    note = None
    if not insights:
        note = "No stable pattern found yet. More history will sharpen this."
    return {"insights": insights, "cv_r2": round(r2, 3), "days_analysed": len(daily),
            "payday_detected": payday, "note": note}
