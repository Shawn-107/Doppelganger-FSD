"""The twin's past predictions must be honest: made only from what was known at the time."""
import os
import sys

import pandas as pd
import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from app.ml.forecast import forecast_month  # noqa: E402
from app.ml.twin import twin_history  # noqa: E402


def spending(start="2026-01-01", end="2026-07-14", daily=100.0):
    days = pd.date_range(start, end)
    return pd.DataFrame({"date": days, "amount": [daily] * len(days)})


def check(rows):
    return twin_history(rows, rows["date"].max())


def test_steady_spending_is_predicted_closely():
    result = check(spending())
    assert [m["month"] for m in result["months"]] == ["2026-03", "2026-04", "2026-05", "2026-06"]
    assert result["twin_miss_pct"] < 5
    assert result["note"] is None


def test_the_unfinished_month_is_not_checked_but_a_finished_one_is():
    assert check(spending(end="2026-06-29"))["months"][-1]["month"] == "2026-05"
    assert check(spending(end="2026-06-30"))["months"][-1]["month"] == "2026-06"


def test_later_spending_changes_the_actual_but_never_the_prediction():
    rows = spending()
    before = check(rows)["months"]
    surprise = pd.DataFrame({"date": [pd.Timestamp("2026-04-16")], "amount": [50000.0]})
    after = check(pd.concat([rows, surprise], ignore_index=True))["months"]
    april = lambda months: next(m for m in months if m["month"] == "2026-04")
    assert april(after)["predicted"] == april(before)["predicted"]
    assert april(after)["actual"] == april(before)["actual"] + 50000
    assert april(after)["error_pct"] < -80


def test_each_prediction_matches_the_forecast_made_on_that_day():
    rows = spending()
    rows.loc[rows.index % 9 == 0, "amount"] = 900.0
    for month in check(rows)["months"]:
        stand = pd.Timestamp(month["month"] + "-15")
        expected = forecast_month(rows[rows["date"] <= stand], stand)
        assert month["predicted"] == expected["forecast_total"]
        assert month["actual"] == pytest.approx(rows[rows["date"].dt.strftime("%Y-%m") == month["month"]]["amount"].sum())


def test_only_the_last_twelve_months_are_shown():
    assert len(check(spending("2023-01-01", "2026-07-14"))["months"]) == 12


@pytest.mark.parametrize("rows", [spending("2026-06-01"), spending("2026-07-01"), spending().iloc[0:0]],
                         ids=["two-months", "one-month", "nothing"])
def test_short_histories_explain_themselves(rows):
    result = twin_history(rows, pd.Timestamp("2026-07-14"))
    assert result["months"] == [] and result["twin_miss_pct"] is None
    assert "three complete months" in result["note"]
