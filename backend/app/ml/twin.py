"""Twin vs you: what the forecast would have said part-way through past months, beside what was then spent."""
import numpy as np
import pandas as pd

from .forecast import complete_months, forecast_month

STAND_DAY = 15      # the twin predicts each month as it looked at the end of this day
MIN_EARLIER = 2     # complete months the twin must have learned from first
SHOWN = 12


def twin_history(spending: pd.DataFrame, as_of: pd.Timestamp) -> dict:
    """spending: expense rows with columns date and amount. Each prediction uses only rows up to its own day."""
    current = as_of.to_period("M")
    if as_of.day == as_of.days_in_month:
        current += 1  # the latest month is over, so it can be checked too
    complete = complete_months(spending, current)
    totals = spending.groupby(spending["date"].dt.to_period("M"))["amount"].sum()
    months = []
    for i, month in enumerate(complete):
        if i < MIN_EARLIER:
            continue
        stand = pd.Timestamp(month.year, month.month, STAND_DAY)
        known = spending[spending["date"] < stand + pd.Timedelta(days=1)]
        forecast = forecast_month(known, stand)
        actual = float(totals[month])
        # The simple alternative to beat: assume this month will be like the usual recent one.
        usual = max(forecast["spent_so_far"], float(np.median([totals[m] for m in complete[:i][-6:]])))
        months.append({"month": str(month), "predicted": forecast["forecast_total"], "actual": round(actual, 2),
                       "low": forecast["forecast_low"], "high": forecast["forecast_high"],
                       "error_pct": round((forecast["forecast_total"] - actual) / actual * 100, 1),
                       "usual_error_pct": round((usual - actual) / actual * 100, 1)})
    months = months[-SHOWN:]
    typical = lambda key: round(float(np.median([abs(m[key]) for m in months])), 1) if months else None
    return {"day": STAND_DAY, "months": months, "twin_miss_pct": typical("error_pct"),
            "usual_miss_pct": typical("usual_error_pct"),
            "note": None if months else "Your twin can be checked once you have three complete months of history."}
