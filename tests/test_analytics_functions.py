"""Tests for the pure analytics functions and the Analytics wrappers.

The pure functions get plain ``Habit`` and ``Completion`` objects, so these
tests need no database. Every date is fixed. The wrapper tests at the
bottom use the shared fixtures to check that the database side passes the
same rows through.
"""

import ast
from datetime import date, datetime
from pathlib import Path

import pytest

import analytics_functions
from analytics_functions import (
    habits_by_periodicity,
    list_habits,
    longest_streak,
    longest_streak_all,
    longest_streaks_by_habit,
    struggled_habits,
)
from models import Completion, Habit, User
from tracker import HabitTracker

OLD = "2025-12-01T08:00:00"


def _habit(habit_id, name, periodicity, created=OLD, active=True):
    return Habit(
        name=name,
        periodicity=periodicity,
        created_at=created,
        is_active=active,
        id=habit_id,
    )


def _logs(habit_id, *stamps):
    return [Completion(habit_id, 10, stamp) for stamp in stamps]


def _days(habit_id, month, *days, hour=18):
    """Check-offs on the given days of one month of 2026."""
    return _logs(habit_id, *[f"2026-{month:02d}-{day:02d}T{hour}:00:00" for day in days])


# --- list_habits ----------------------------------------------------------


def test_list_habits_keeps_active_habits_in_a_stable_order() -> None:
    early = _habit(1, "Walk", "daily", created="2026-01-01T08:00:00")
    hidden = _habit(3, "Hidden", "daily", created="2026-01-02T08:00:00", active=False)
    late = _habit(2, "Read", "daily", created="2026-01-03T08:00:00")
    given = [late, hidden, early]

    assert [h.name for h in list_habits(given)] == ["Walk", "Read"]
    assert [h.name for h in list_habits(given, only_active=False)] == ["Walk", "Hidden", "Read"]
    assert given == [late, hidden, early]  # the caller's list keeps its order


# --- habits_by_periodicity ------------------------------------------------


def test_habits_by_periodicity_returns_only_that_period() -> None:
    habits = [
        _habit(1, "Cooking", "daily"),
        _habit(2, "Shopping", "weekly"),
        _habit(3, "Exercise", "daily"),
    ]
    assert [h.name for h in habits_by_periodicity(habits, "daily")] == ["Cooking", "Exercise"]
    assert [h.name for h in habits_by_periodicity(habits, "weekly")] == ["Shopping"]
    assert [h.name for h in habits_by_periodicity(habits, "  Weekly ")] == ["Shopping"]


@pytest.mark.parametrize("bad", ["monthly", "", "yearly", 5, None])
def test_habits_by_periodicity_rejects_other_values(bad) -> None:
    with pytest.raises(ValueError):
        habits_by_periodicity([_habit(1, "Cooking", "daily")], bad)


# --- longest_streak -------------------------------------------------------


def test_longest_streak_counts_a_clean_run() -> None:
    habit = _habit(1, "Cooking", "daily")
    assert longest_streak(habit, _days(1, 1, 1, 2, 3, 4, 5)) == 5


def test_longest_streak_keeps_the_best_run_after_a_miss() -> None:
    habit = _habit(1, "Cooking", "daily")
    logs = _days(1, 1, 1, 2, 3, 4, 5, 7, 8)  # 6 Jan was missed
    assert longest_streak(habit, logs) == 5
    assert longest_streak(habit, logs, date(2026, 1, 8)) == 5


def test_longest_streak_ignores_order_of_the_input() -> None:
    habit = _habit(1, "Cooking", "daily")
    logs = list(reversed(_days(1, 1, 1, 2, 3, 4, 5)))
    assert longest_streak(habit, logs) == 5


def test_two_entries_on_one_day_count_once() -> None:
    habit = _habit(1, "Cooking", "daily")
    logs = _logs(1, "2026-01-01T10:00:00", "2026-01-01T20:00:00", "2026-01-02T09:00:00")
    assert longest_streak(habit, logs) == 2


def test_no_entries_means_a_streak_of_zero() -> None:
    assert longest_streak(_habit(1, "Cooking", "daily"), []) == 0


def test_longest_streak_ignores_entries_of_other_habits() -> None:
    habit = _habit(1, "Cooking", "daily")
    logs = _days(1, 1, 1, 2) + _days(2, 1, 3, 4, 5)
    assert longest_streak(habit, logs) == 2
    assert longest_streak(habit, _days(2, 1, 3, 4, 5)) == 0


def test_longest_streak_reference_limits_what_counts() -> None:
    habit = _habit(1, "Cooking", "daily")
    logs = _days(1, 1, 1, 2, 3, 4, 5)
    assert longest_streak(habit, logs, date(2026, 1, 3)) == 3
    # A datetime is reduced to its calendar date.
    assert longest_streak(habit, logs, datetime(2026, 1, 3, 23, 30)) == 3


def test_longest_streak_rejects_a_reference_that_is_not_a_date() -> None:
    with pytest.raises(ValueError):
        longest_streak(_habit(1, "Cooking", "daily"), [], "2026-01-03")


def test_daily_streak_runs_across_new_year() -> None:
    habit = _habit(1, "Cooking", "daily")
    logs = _logs(
        1,
        "2025-12-30T18:00:00",
        "2025-12-31T18:00:00",
        "2026-01-01T18:00:00",
        "2026-01-02T18:00:00",
    )
    assert longest_streak(habit, logs) == 4


def test_weekly_streak_runs_across_the_iso_year_boundary() -> None:
    habit = _habit(1, "Shopping", "weekly")
    # 24 Dec is 2025-W52, 31 Dec is 2026-W01 (it starts on 29 Dec), 7 Jan is W02.
    run = _logs(1, "2025-12-24T10:00:00", "2025-12-31T10:00:00", "2026-01-07T10:00:00")
    gap = _logs(1, "2025-12-24T10:00:00", "2026-01-07T10:00:00")
    assert longest_streak(habit, run) == 3
    assert longest_streak(habit, gap) == 1


def test_weekly_entries_in_one_iso_week_count_once() -> None:
    habit = _habit(1, "Shopping", "weekly")
    # Monday and Sunday of 2026-W02, then Monday of W03.
    logs = _logs(1, "2026-01-05T10:00:00", "2026-01-11T22:00:00", "2026-01-12T10:00:00")
    assert longest_streak(habit, logs) == 2


def test_weekly_reference_counts_later_entries_of_the_same_week() -> None:
    habit = _habit(1, "Shopping", "weekly")
    logs = _logs(1, "2026-01-05T10:00:00", "2026-01-16T10:00:00")  # W02, then Friday of W03
    assert longest_streak(habit, logs, date(2026, 1, 13)) == 2  # 13 Jan is in W03


# --- longest_streak_all and longest_streaks_by_habit ---------------------


def test_longest_streak_all_returns_the_best_habit() -> None:
    cooking = _habit(1, "Cooking", "daily")
    shopping = _habit(2, "Shopping", "weekly")
    logs = _days(1, 1, 1, 2, 3) + _logs(2, "2026-01-05T10:00:00")
    habit, streak = longest_streak_all([cooking, shopping], logs)
    assert (habit.name, streak) == ("Cooking", 3)


def test_longest_streak_all_breaks_a_tie_by_creation_time() -> None:
    newer = _habit(1, "Alpha", "daily", created="2026-01-02T08:00:00")
    older = _habit(2, "Beta", "daily", created="2025-12-15T08:00:00")
    logs = _days(1, 1, 1, 2, 3) + _days(2, 1, 1, 2, 3)
    habit, streak = longest_streak_all([newer, older], logs)
    assert (habit.name, streak) == ("Beta", 3)


def test_longest_streak_all_with_no_habits_is_none() -> None:
    assert longest_streak_all([], []) is None


def test_longest_streak_all_with_no_entries_gives_zero() -> None:
    habit, streak = longest_streak_all([_habit(1, "Cooking", "daily")], [])
    assert (habit.name, streak) == ("Cooking", 0)


def test_longest_streaks_by_habit_are_sorted_longest_first() -> None:
    habits = [_habit(1, "One", "daily"), _habit(2, "Four", "daily"), _habit(3, "Two", "daily")]
    logs = _days(1, 1, 1) + _days(2, 1, 1, 2, 3, 4) + _days(3, 1, 1, 2)
    rows = longest_streaks_by_habit(habits, logs)
    assert [(h.name, n) for h, n in rows] == [("Four", 4), ("Two", 2), ("One", 1)]


# --- struggled_habits -----------------------------------------------------


def test_struggled_daily_habit_counts_days_without_a_check_off() -> None:
    habit = _habit(1, "Cooking", "daily", created="2026-01-01T08:00:00")
    logs = _days(1, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)  # ten distinct days
    assert struggled_habits([habit], logs, 2026, 1) == [(habit, 21, 31)]


def test_struggled_ignores_days_before_the_habit_existed() -> None:
    habit = _habit(1, "Cooking", "daily", created="2026-01-20T08:00:00")
    assert struggled_habits([habit], [], 2026, 1) == [(habit, 12, 12)]  # 20 to 31 Jan


def test_struggled_weekly_uses_the_monday_of_each_iso_week() -> None:
    habit = _habit(1, "Shopping", "weekly")
    logs = _logs(1, "2026-01-07T10:00:00", "2026-01-21T10:00:00")  # Wednesdays of W02 and W04
    assert struggled_habits([habit], logs, 2026, 1) == [(habit, 2, 4)]


def test_struggled_weekly_week_that_starts_in_december_is_not_january() -> None:
    habit = _habit(1, "Shopping", "weekly")
    logs = _logs(1, "2026-01-03T10:00:00")  # Saturday of the week that starts 29 Dec
    assert struggled_habits([habit], logs, 2026, 1) == [(habit, 4, 4)]


def test_struggled_weekly_months_can_have_five_mondays() -> None:
    habit = _habit(1, "Shopping", "weekly")
    assert struggled_habits([habit], [], 2026, 3) == [(habit, 5, 5)]  # 2, 9, 16, 23, 30 Mar
    assert struggled_habits([habit], [], 2026, 2) == [(habit, 4, 4)]


def test_struggled_habit_created_after_the_month_has_no_periods() -> None:
    habit = _habit(1, "Cooking", "daily", created="2026-03-05T08:00:00")
    assert struggled_habits([habit], [], 2026, 1) == [(habit, 0, 0)]


def test_struggled_most_missed_first_then_by_name() -> None:
    zed = _habit(1, "Zed", "daily")
    alpha = _habit(2, "Alpha", "daily")
    beta = _habit(3, "Beta", "daily")
    logs = _days(3, 1, *range(1, 32))  # Beta is checked off every day
    rows = struggled_habits([zed, alpha, beta], logs, 2026, 1)
    assert [(h.name, missed) for h, missed, _total in rows] == [
        ("Alpha", 31),
        ("Zed", 31),
        ("Beta", 0),
    ]


def test_struggled_ignores_check_offs_of_other_habits() -> None:
    habit = _habit(1, "Cooking", "daily")
    logs = _days(2, 1, *range(1, 32))
    assert struggled_habits([habit], logs, 2026, 1) == [(habit, 31, 31)]


def test_struggled_rejects_an_invalid_month() -> None:
    with pytest.raises(ValueError):
        struggled_habits([_habit(1, "Cooking", "daily")], [], 2026, 13)


# --- purity ---------------------------------------------------------------


def _snapshot(habits, completions):
    return (
        [(h.id, h.name, h.periodicity, h.created_at, h.is_active) for h in habits],
        [(c.id, c.habit_id, c.minutes_spent, c.timestamp) for c in completions],
    )


def _everything(habits, completions):
    """Run every pure function and reduce the result to plain values."""
    best = longest_streak_all(habits, completions)
    return (
        [h.id for h in list_habits(habits)],
        [h.id for h in habits_by_periodicity(habits, "daily")],
        longest_streak(habits[0], completions),
        (best[0].id, best[1]),
        [(h.id, n) for h, n in longest_streaks_by_habit(habits, completions)],
        [(h.id, m, t) for h, m, t in struggled_habits(habits, completions, 2026, 1)],
    )


def test_functions_are_repeatable_and_leave_their_inputs_alone() -> None:
    habits = [_habit(2, "Shopping", "weekly"), _habit(1, "Cooking", "daily")]
    completions = _days(1, 1, 5, 3, 4, 9) + _logs(2, "2026-01-12T10:00:00")
    before = _snapshot(habits, completions)

    first = _everything(habits, completions)
    second = _everything(habits, completions)

    assert first == second
    assert _snapshot(habits, completions) == before


def test_the_module_never_reads_the_clock_or_the_database() -> None:
    source = Path(analytics_functions.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    called = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}

    assert not called & {"today", "now", "utcnow", "execute", "query", "connect"}
    assert not imported & {"database", "sqlite3"}


# --- Analytics and HabitTracker wrappers ---------------------------------


def _user(test_user) -> User:
    return User(test_user["name"], test_user["email"], "hash", id=test_user["id"])


def test_wrapper_lists_habits_by_periodicity(db, test_user, seeded_habits) -> None:
    analytics = HabitTracker(db).analytics
    user = _user(test_user)
    daily = analytics.habits_by_periodicity(user, "daily")
    weekly = analytics.habits_by_periodicity(user, "weekly")
    assert [h.name for h in daily] == ["Cleaning", "Cooking", "Exercise", "IU study time", "Sleeping"]
    assert [h.name for h in weekly] == ["Part-time job", "Shopping"]
    assert len(analytics.list_habits(user)) == 7


def test_wrapper_finds_the_longest_streak_in_the_fixture(db, test_user, seeded_habits) -> None:
    tracker = HabitTracker(db)
    user = _user(test_user)
    # Weekly habits are logged in all four ISO weeks. Daily ones peak at three days.
    habit, streak = tracker.longest_streak_all(user)
    assert (habit.name, streak) == ("Part-time job", 4)
    rows = tracker.longest_streaks_by_habit(user)
    assert [n for _h, n in rows] == [4, 4, 3, 3, 3, 3, 3]
    assert tracker.analytics.longest_streak(rows[-1][0]) == 3


def test_wrapper_streak_is_longest_not_current(db, test_user) -> None:
    tracker = HabitTracker(db)
    habit = tracker.create_habit(
        test_user["id"], "Cooking", "daily", created_at="2025-12-01T08:00:00"
    )
    for day in (1, 2, 3, 4, 5, 7, 8):
        tracker.log_completion(
            test_user["id"], habit.id, 20, timestamp=f"2026-01-{day:02d}T18:00:00"
        )
    assert tracker.analytics.streak(habit, date(2026, 1, 8)) == 2
    assert tracker.analytics.longest_streak(habit, date(2026, 1, 8)) == 5


def test_wrapper_with_no_habits_has_no_best_streak(db, test_user) -> None:
    assert HabitTracker(db).longest_streak_all(_user(test_user)) is None


def test_wrapper_struggled_last_month_scores_the_previous_month(db, test_user, seeded_habits) -> None:
    tracker = HabitTracker(db)
    rows = tracker.struggled_last_month(_user(test_user), date(2026, 2, 10))
    summary = [(h.name, missed, total) for h, missed, total in rows]
    # Daily habits were checked off on 9 of the 27 days from 5 to 31 Jan.
    # Weekly habits were checked off in all four weeks.
    assert summary == [
        ("Cleaning", 18, 27),
        ("Cooking", 18, 27),
        ("Exercise", 18, 27),
        ("IU study time", 18, 27),
        ("Sleeping", 18, 27),
        ("Part-time job", 0, 4),
        ("Shopping", 0, 4),
    ]


def test_wrapper_struggled_last_month_in_january_looks_at_december(db, test_user, seeded_habits) -> None:
    rows = HabitTracker(db).struggled_last_month(_user(test_user), date(2026, 1, 15))
    # Every fixture habit was created on 5 Jan, so December has no periods.
    assert {(missed, total) for _h, missed, total in rows} == {(0, 0)}


def test_wrappers_need_a_saved_user(db) -> None:
    unsaved = User("No Id", "none@example.com", "hash")
    analytics = HabitTracker(db).analytics
    with pytest.raises(ValueError):
        analytics.longest_streak_all(unsaved)
    with pytest.raises(ValueError):
        analytics.struggled_last_month(unsaved)
