"""Month-end spend forecast and budget-crossing prediction.

The model learns the user's own spending curve: how much they typically still spend after day d of the
month, using every complete previous month. Two estimates (additive and multiplicative) are averaged.
With no history it falls back to a plain run-rate.
"""
from typing import Optional

import numpy as np
import pandas as pd


def _cum_curve(sub: pd.DataFrame) -> np.ndarray:
    """Cumulative spend by day of month, length 31 (index 0 = day 1)."""
    daily = sub.groupby(sub["date"].dt.day)["amount"].sum().reindex(range(1, 32), fill_value=0.0)
    return daily.cumsum().to_numpy(dtype=float)


def _is_complete(month: pd.DataFrame) -> bool:
    """A month with spending near both its start and its end."""
    return month["date"].dt.day.min() <= 7 and month["date"].dt.day.max() >= 24


def complete_months(exp: pd.DataFrame, before: pd.Period) -> list:
    earlier = exp[exp["date"].dt.to_period("M") < before]
    return [period for period, g in earlier.groupby(earlier["date"].dt.to_period("M")) if _is_complete(g)]


def _complete_prior_months(exp: pd.DataFrame, current: pd.Period):
    curves = []
    for period, g in exp[exp["date"].dt.to_period("M") < current].groupby(exp["date"].dt.to_period("M")):
        if _is_complete(g):
            curves.append(_cum_curve(g))
    return curves


def forecast_month(exp: pd.DataFrame, as_of: pd.Timestamp, budget: Optional[float] = None) -> dict:
    """exp: expense rows with columns date (datetime) and amount. Only rows <= as_of are used."""
    exp = exp[exp["date"] <= as_of]
    dim = as_of.days_in_month
    d0 = as_of.day
    current = as_of.to_period("M")

    cur_cum = _cum_curve(exp[exp["date"].dt.to_period("M") == current])
    spent = float(cur_cum[d0 - 1])
    prior = _complete_prior_months(exp, current)

    low = high = None
    if d0 >= dim:
        forecast, method = spent, "month complete"
    elif prior:
        mult = [c[-1] / c[d0 - 1] for c in prior if c[d0 - 1] > 0]
        add = [c[-1] - c[d0 - 1] for c in prior]
        est_add = spent + float(np.median(add))
        est_mult = spent * float(np.median(mult)) if mult else est_add
        forecast = 0.5 * (est_add + est_mult)
        per_month = []
        for c in prior:
            e_add = spent + (c[-1] - c[d0 - 1])
            e_mul = spent * (c[-1] / c[d0 - 1]) if c[d0 - 1] > 0 else e_add
            per_month.append(0.5 * (e_add + e_mul))
        if len(prior) >= 3:
            low, high = float(np.percentile(per_month, 10)), float(np.percentile(per_month, 90))
        else:
            low, high = forecast * 0.88, forecast * 1.12
        method = f"learned spending curve from {len(prior)} previous month(s)"
    else:
        forecast = spent / d0 * dim
        low, high = forecast * 0.8, forecast * 1.2
        method = "run-rate (no complete previous month yet)"

    if low is None:
        low = high = forecast
    low, high = min(low, forecast), max(high, forecast)

    # Day-by-day path for the chart: actual up to as_of, projected after.
    path = []
    proj = np.zeros(dim)
    if d0 < dim and prior:
        med_add_by_day = np.median([c[:dim] - c[d0 - 1] for c in prior], axis=0)
        total_med = med_add_by_day[dim - 1]
        scale = (forecast - spent) / total_med if total_med > 0 else 1.0
        proj = spent + np.maximum.accumulate(np.maximum(med_add_by_day * scale, 0))
    elif d0 < dim:
        proj = spent + (forecast - spent) * (np.arange(1, dim + 1) - d0) / (dim - d0)
    for day in range(1, dim + 1):
        if day <= d0:
            path.append({"day": day, "actual": round(float(cur_cum[day - 1]), 2), "projected": None})
        else:
            path.append({"day": day, "actual": None, "projected": round(float(proj[day - 1]), 2)})

    cross_day, status = None, "no budget set"
    daily_limit = None
    if budget:
        if spent >= budget:
            hit = next((d for d in range(1, d0 + 1) if cur_cum[d - 1] >= budget), d0)
            cross_day, status = hit, "already exceeded"
        else:
            hit = next((p["day"] for p in path if p["projected"] is not None and p["projected"] >= budget), None)
            if hit:
                cross_day, status = hit, "will exceed"
            else:
                status = "on track"
        if d0 < dim:
            daily_limit = max(budget - spent, 0.0) / (dim - d0)

    return {
        "as_of": as_of.strftime("%Y-%m-%d"),
        "month": as_of.strftime("%Y-%m"),
        "day_of_month": d0,
        "days_in_month": dim,
        "spent_so_far": round(spent, 2),
        "forecast_total": round(float(forecast), 2),
        "forecast_low": round(float(low), 2),
        "forecast_high": round(float(high), 2),
        "budget": budget,
        "budget_status": status,
        "budget_cross_day": cross_day,
        "suggested_daily_limit": None if daily_limit is None else round(daily_limit, 2),
        "method": method,
        "months_used": len(prior),
        "path": path,
    }
