"""Tests for the weekly insight: this ISO week compared with last week.

The reference date stands in for today. 14 Jan 2026 is a Wednesday, so
its week is Monday 12 Jan to Sunday 18 Jan, and last week is 5 to 11 Jan.
"""

from datetime import date, datetime

import pytest

from analytics_functions import activity_facts, insight_messages
from models import Completion, Habit, User
from tracker import HabitTracker

WEDNESDAY = date(2026, 1, 14)
OLD = "2025-12-01T08:00:00"


def _habit(name="Cooking", periodicity="daily", created=OLD, habit_id=1):
    return Habit(name=name, periodicity=periodicity, created_at=created, id=habit_id)


def _log(minutes, stamp, habit_id=1):
    return Completion(habit_id, minutes, stamp)


def _facts(**overrides):
    base = {
        "periodicity": "daily",
        "this_week": 0,
        "last_week": 0,
        "missed_this_week": 0,
        "missed_last_week": 0,
        "best_day": None,
    }
    return {**base, **overrides}


# --- facts: minutes -------------------------------------------------------


def test_minutes_are_split_at_the_week_boundary() -> None:
    logs = [
        _log(20, "2026-01-11T23:59:00"),  # Sunday, last week
        _log(30, "2026-01-12T00:00:00"),  # Monday, this week
        _log(45, "2026-01-13T18:00:00"),
    ]
    facts = activity_facts(_habit(), logs, WEDNESDAY)
    assert (facts["this_week"], facts["last_week"]) == (75, 20)


def test_entries_of_other_habits_are_ignored() -> None:
    logs = [_log(30, "2026-01-12T10:00:00"), _log(99, "2026-01-12T11:00:00", habit_id=2)]
    assert activity_facts(_habit(), logs, WEDNESDAY)["this_week"] == 30


# --- facts: missed days and weeks ----------------------------------------


def test_daily_missed_days_stop_before_today() -> None:
    logs = [_log(30, "2026-01-12T10:00:00")]
    facts = activity_facts(_habit(), logs, WEDNESDAY)
    assert facts["missed_this_week"] == 1  # Tuesday. Wednesday is today, so not yet missed.


def test_nothing_is_missed_on_a_monday() -> None:
    facts = activity_facts(_habit(), [], date(2026, 1, 12))
    assert facts["missed_this_week"] == 0


def test_missed_days_last_week_count_every_empty_day() -> None:
    logs = [_log(20, "2026-01-11T23:59:00")]
    assert activity_facts(_habit(), logs, WEDNESDAY)["missed_last_week"] == 6


def test_days_before_the_habit_existed_are_not_missed() -> None:
    habit = _habit(created="2026-01-13T09:00:00")
    facts = activity_facts(habit, [], date(2026, 1, 15))
    assert facts["missed_this_week"] == 2  # 13 and 14 Jan
    assert facts["missed_last_week"] == 0


def test_weekly_habit_misses_a_whole_week() -> None:
    habit = _habit("Shopping", "weekly")
    facts = activity_facts(habit, [], WEDNESDAY)
    assert (facts["missed_this_week"], facts["missed_last_week"]) == (0, 1)
    logged = [_log(30, "2026-01-07T10:00:00")]  # Wednesday of last week
    assert activity_facts(habit, logged, WEDNESDAY)["missed_last_week"] == 0
    young = _habit("Shopping", "weekly", created="2026-01-13T09:00:00")
    assert activity_facts(young, [], WEDNESDAY)["missed_last_week"] == 0


# --- facts: best day ------------------------------------------------------


def test_best_day_adds_entries_of_the_same_day() -> None:
    logs = [
        _log(20, "2026-01-12T09:00:00"),
        _log(25, "2026-01-12T19:00:00"),
        _log(40, "2026-01-13T09:00:00"),
    ]
    assert activity_facts(_habit(), logs, WEDNESDAY)["best_day"] == (date(2026, 1, 12), 45)


def test_best_day_tie_goes_to_the_earlier_day() -> None:
    logs = [_log(30, "2026-01-13T09:00:00"), _log(30, "2026-01-12T09:00:00")]
    assert activity_facts(_habit(), logs, WEDNESDAY)["best_day"] == (date(2026, 1, 12), 30)


def test_best_day_is_none_without_entries_this_week() -> None:
    logs = [_log(30, "2026-01-07T09:00:00")]
    assert activity_facts(_habit(), logs, WEDNESDAY)["best_day"] is None


# --- facts: the reference date -------------------------------------------


@pytest.mark.parametrize("bad", [None, "2026-01-14", 5])
def test_a_real_reference_date_is_required(bad) -> None:
    with pytest.raises(ValueError):
        activity_facts(_habit(), [], bad)


def test_a_datetime_reference_is_accepted() -> None:
    logs = [_log(30, "2026-01-12T10:00:00")]
    facts = activity_facts(_habit(), logs, datetime(2026, 1, 14, 23, 30))
    assert facts["this_week"] == 30


def test_facts_are_repeatable_and_leave_inputs_alone() -> None:
    habit = _habit()
    logs = [_log(30, "2026-01-12T10:00:00"), _log(20, "2026-01-07T10:00:00")]
    before = [(c.habit_id, c.minutes_spent, c.timestamp) for c in logs]
    assert activity_facts(habit, logs, WEDNESDAY) == activity_facts(habit, logs, WEDNESDAY)
    assert [(c.habit_id, c.minutes_spent, c.timestamp) for c in logs] == before


# --- messages: best point -------------------------------------------------


def test_best_point_when_there_was_more_time_than_last_week() -> None:
    best, _worst = insight_messages(_habit(), _facts(this_week=75, last_week=20))
    assert best == (
        "You spent 55 min more on Cooking this week than last week "
        "(75 min against 20 min). Keep it up."
    )


def test_best_point_when_nothing_was_logged_last_week() -> None:
    best, _worst = insight_messages(_habit(), _facts(this_week=30, last_week=0))
    assert best == "You logged 30 min on Cooking this week and nothing last week. Good start."


def test_best_point_falls_back_to_the_best_day() -> None:
    facts = _facts(this_week=30, last_week=60, best_day=(date(2026, 1, 12), 30))
    best, _worst = insight_messages(_habit(), facts)
    assert best == "Your best day for Cooking this week is Monday with 30 min."


def test_best_point_for_a_weekly_habit_uses_the_total() -> None:
    habit = _habit("Shopping", "weekly")
    facts = _facts(periodicity="weekly", this_week=30, last_week=60, best_day=(date(2026, 1, 12), 30))
    assert insight_messages(habit, facts)[0] == "You logged 30 min on Shopping this week."


def test_best_point_without_any_time() -> None:
    best, _worst = insight_messages(_habit(), _facts())
    assert best == "No best point for Cooking yet. Log some time to see one."


# --- messages: needs attention -------------------------------------------


@pytest.mark.parametrize(
    "missed, words",
    [(1, "1 day missed"), (2, "2 days missed")],
)
def test_worst_point_for_a_daily_habit_counts_missed_days(missed: int, words: str) -> None:
    _best, worst = insight_messages(_habit("Sleeping"), _facts(missed_this_week=missed))
    assert worst == (
        f"You did not spend enough time on Sleeping: {words} this week so far. "
        "You should review your routine for Sleeping."
    )


def test_worst_point_for_a_daily_habit_with_no_misses() -> None:
    _best, worst = insight_messages(_habit("Sleeping"), _facts())
    assert worst == "No missed days for Sleeping this week so far. Nothing to fix."


def test_worst_point_for_a_weekly_habit() -> None:
    habit = _habit("Shopping", "weekly")
    missed = insight_messages(habit, _facts(periodicity="weekly", missed_last_week=1))[1]
    empty = insight_messages(habit, _facts(periodicity="weekly"))[1]
    fine = insight_messages(habit, _facts(periodicity="weekly", this_week=30))[1]
    assert missed == "You missed Shopping last week. You should review your routine for Shopping."
    assert empty == "Nothing logged for Shopping this week yet. Plan a time for it before the week ends."
    assert fine == "No missed weeks for Shopping. Nothing to fix."


def test_insight_from_real_numbers() -> None:
    logs = [_log(60, "2026-01-12T22:00:00"), _log(50, "2026-01-07T22:00:00")]
    habit = _habit("Sleeping")
    best, worst = insight_messages(habit, activity_facts(habit, logs, WEDNESDAY))
    assert best.startswith("You spent 10 min more on Sleeping this week than last week")
    assert "1 day missed this week so far" in worst


# --- tracker wrapper ------------------------------------------------------


def _user(test_user) -> User:
    return User(test_user["name"], test_user["email"], "hash", id=test_user["id"])


def test_tracker_insight_for_a_fixture_habit(db, test_user, seeded_habits) -> None:
    cleaning = next(h for h in seeded_habits if h["name"] == "Cleaning")
    tracker = HabitTracker(db)
    # Cleaning: 51 + 55 + 58 min in the week of 12 Jan, 50 + 54 min in the week before.
    insight = tracker.activity_insight(_user(test_user), cleaning["id"], WEDNESDAY)
    assert (insight["this_week"], insight["last_week"]) == (164, 104)
    assert insight["best"].startswith("You spent 60 min more on Cleaning")
    assert insight["worst"] == "No missed days for Cleaning this week so far. Nothing to fix."

    sunday = tracker.activity_insight(_user(test_user), cleaning["id"], date(2026, 1, 18))
    assert "3 days missed this week so far" in sunday["worst"]  # 15, 16 and 17 Jan


def test_tracker_insight_rejects_another_users_habit(db, test_user) -> None:
    other_id = db.insert(
        "users", {"name": "Other", "email": "other@example.com", "password_hash": "x"}
    )
    tracker = HabitTracker(db)
    theirs = tracker.create_habit(other_id, "Reading", "daily")
    with pytest.raises(ValueError):
        tracker.activity_insight(_user(test_user), theirs.id, WEDNESDAY)


def test_tracker_insight_needs_a_saved_user(db) -> None:
    with pytest.raises(ValueError):
        HabitTracker(db).activity_insight(User("No Id", "n@example.com", "hash"), 1, WEDNESDAY)
