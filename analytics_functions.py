"""Pure analytics: habits, longest streaks, a hard month and a weekly insight.

These functions do not open the database or the clock. ``Analytics``
loads rows and passes them in. The same arguments always give the same
result, and the lists passed in are left as they were.

A streak is consecutive days for a daily habit, or consecutive ISO
weeks for a weekly habit. Two check-offs in one period count once.
``reference`` limits which check-offs count. ``None`` means the whole
history, not "today": this module never calls ``date.today()``.
"""

from calendar import monthrange
from datetime import date, datetime, timedelta
from functools import partial, reduce
from itertools import groupby
from typing import Sequence

from models import PERIODS, Completion, Habit
from periods import _logged_date, _period_key, _previous_period


def list_habits(
    habits: Sequence[Habit],
    only_active: bool = True,
) -> list[Habit]:
    """Currently tracked habits, in a stable order.

    Arguments:
        habits: Habits to choose from. This list is not reordered.
        only_active: When True, habits with ``is_active`` False are left out.
            Deleting a habit removes its row, so this flag is for a habit
            that was hidden rather than deleted.

    Returns:
        A new list, earliest ``created_at`` first, then name. Habits
        with the same timestamp keep their relative order.

    Example:
        ``list_habits([later, hidden, early])`` returns the active
        habits, earliest creation time first.
    """
    chosen = filter(_is_active, habits) if only_active else habits
    return sorted(chosen, key=_habit_order)


def habits_by_periodicity(
    habits: Sequence[Habit],
    periodicity: str,
) -> list[Habit]:
    """Habits that use one periodicity.

    Inactive habits are included. ``list_habits`` is what drops them.
    The order is creation time, then name, so the result does not depend
    on the order of ``habits``.

    Arguments:
        habits: Habits to choose from. Not modified.
        periodicity: ``"daily"`` or ``"weekly"``. Spaces and capital
            letters are ignored. Anything else is rejected.

    Returns:
        A new list of the matching habits.

    Raises:
        ValueError: If ``periodicity`` is not daily or weekly.

    Example:
        ``habits_by_periodicity(habits, "weekly")`` returns only the
        weekly habits.
    """
    cleaned = _require_period(periodicity)
    matched = filter(partial(_period_is, cleaned), habits)
    return sorted(matched, key=_habit_order)


def longest_streak(
    habit: Habit,
    completions: Sequence[Completion],
    reference: date | None = None,
) -> int:
    """Longest run of consecutive periods that each have a check-off.

    The current streak in ``Analytics.streak`` stops at the first gap
    before ``reference``. This one looks through the whole history (up
    to ``reference``, when one is passed) and keeps the longest run, so
        an old unbroken run still counts after a later miss.

    Arguments:
        habit: Habit the run belongs to. Daily counts days, weekly counts
            ISO weeks. Only completions with this habit's id are used.
        completions: Check-offs for any habits. Not modified.
        reference: Last date that may count. A check-off later in the
            same day or ISO week still counts. ``None`` keeps every
            check-off, including ones after "today".

    Returns:
        The number of periods in the longest run. ``0`` when this habit
        has no check-offs in range.

    Example:
        Logs on 1-5 Jan and 7-8 Jan give ``5``. The current streak on
        8 Jan is ``2``, because 6 Jan was missed.
    """
    days = _dates_for_habit(habit, completions, _as_given_date(reference))
    return _longest_run(habit.periodicity, days)


def longest_streak_all(
    habits: Sequence[Habit],
    completions: Sequence[Completion],
    reference: date | None = None,
) -> tuple[Habit, int] | None:
    """The habit with the longest streak, and that length.

    Arguments:
        habits: Habits to compare. An empty sequence returns ``None``.
        completions: Check-offs for those habits. Not modified.
        reference: Passed through to ``longest_streak``.

    Returns:
        ``(habit, streak)``. When several habits share the longest
        streak, the one created first wins, then the name. ``None``
        when ``habits`` is empty.

    Example:
        Two habits with a streak of 4: the one with the earlier
        ``created_at`` is returned.
    """
    ranked = longest_streaks_by_habit(habits, completions, reference)
    if not ranked:
        return None
    return ranked[0]


def longest_streaks_by_habit(
    habits: Sequence[Habit],
    completions: Sequence[Completion],
    reference: date | None = None,
) -> list[tuple[Habit, int]]:
    """Every habit with its longest streak, longest first.

    Arguments:
        habits: Habits to measure. Not modified.
        completions: Check-offs for those habits. Not modified.
        reference: Passed through to ``longest_streak``.

    Returns:
        A new list of ``(habit, streak)``. A tie keeps the habit created
        first, then the name, so the first row matches
        ``longest_streak_all``.

    Example:
        Streaks of 1, 4 and 2 come back in the order 4, 2, 1.
    """
    rows = map(
        lambda habit: (habit, longest_streak(habit, completions, reference)),
        habits,
    )
    return sorted(rows, key=_streak_rank)


def struggled_habits(
    habits: Sequence[Habit],
    completions: Sequence[Completion],
    year: int,
    month: int,
) -> list[tuple[Habit, int, int]]:
    """Habits in one calendar month, most missed periods first.

    A daily habit has one period per day in the month. A weekly habit
    has one period per ISO week whose Monday falls in the month, so the
    week of 29 Dec 2025 is not a January period even though 1–4 Jan
    belong to it. Periods before the habit's creation date are left out:
    a habit created on the 14th is not failed for the days before that.

    Arguments:
        habits: Habits to score. Not modified.
        completions: Check-offs. A period with at least one is not missed.
            Not modified.
        year: Calendar year, such as ``2026``.
        month: Calendar month from 1 to 12.

    Returns:
        ``(habit, missed_periods, total_periods)``, most missed first,
        then by name. A habit created after the month has zeros.

    Example:
        A daily habit created on 1 Jan 2026 with no check-offs returns
        ``(habit, 31, 31)`` for January.
    """
    rows = map(
        lambda habit: _struggle_row(habit, completions, year, month),
        habits,
    )
    return sorted(rows, key=_struggle_rank)


WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def activity_facts(
    habit: Habit,
    completions: Sequence[Completion],
    reference: date,
) -> dict:
    """Numbers behind the insight for one habit: this ISO week and last week.

    The week runs Monday to Sunday. A missed period is a day (daily habit)
    or a week (weekly habit) with no check-off. Today is never counted as
    missed, because the habit can still be logged later in the day. Days
    before the habit was created are not counted either.

    Arguments:
        habit: Habit to look at. Only completions with its id are used.
        completions: Check-offs for any habits. Not modified.
        reference: The date treated as today. Required, because this
            module never reads the clock.

    Returns:
        A new dictionary with ``periodicity``, ``this_week`` and
        ``last_week`` (minutes), ``missed_this_week`` and
        ``missed_last_week`` (counts), and ``best_day``, which is
        ``(date, minutes)`` for the busiest day this week or ``None``.

    Raises:
        ValueError: If ``reference`` is not a date.

    Example:
        A daily habit logged on Monday and Tuesday, looked at on
        Thursday, has ``missed_this_week`` of ``1`` (Wednesday).
    """
    today = _require_reference(reference)
    this_monday = _monday_of(today)
    last_monday = this_monday - timedelta(days=7)
    this_sunday = this_monday + timedelta(days=6)
    last_sunday = last_monday + timedelta(days=6)
    rows = tuple(_habit_rows(habit, completions))
    logged = frozenset(map(_row_day, rows))
    created = _logged_date(habit.created_at)
    daily = habit.periodicity == "daily"
    return {
        "periodicity": habit.periodicity,
        "this_week": _minutes_between(rows, this_monday, this_sunday),
        "last_week": _minutes_between(rows, last_monday, last_sunday),
        "missed_this_week": (
            _missed_days(logged, created, this_monday, today - timedelta(days=1))
            if daily
            else 0
        ),
        "missed_last_week": (
            _missed_days(logged, created, last_monday, last_sunday)
            if daily
            else _missed_week(logged, created, last_monday, last_sunday)
        ),
        "best_day": _best_day(rows, this_monday, this_sunday),
    }


def insight_messages(habit: Habit, facts: dict) -> tuple[str, str]:
    """The best point and the point that needs attention, as plain sentences.

    The best point is more time than last week when there is, otherwise
    the busiest day or the time logged so far. The weak point follows
    missed days (daily habit) or a missed week (weekly habit), and adds
    advice to review the routine.

    Arguments:
        habit: Habit the sentences are about. Only its name is used.
        facts: The dictionary from ``activity_facts``. Not modified.

    Returns:
        ``(best, worst)`` as two sentences.

    Example:
        ``"You did not spend enough time on Sleeping: 2 days missed
        this week so far. You should review your routine for Sleeping."``
    """
    return (_best_message(habit.name, facts), _worst_message(habit.name, facts))


def _is_active(habit: Habit) -> bool:
    """True when the habit is still shown."""
    return bool(habit.is_active)


def _habit_order(habit: Habit) -> tuple[str, str]:
    """Sort key: creation timestamp, then name.

    ISO timestamps sort in time order, so no date parsing is required
    to put earlier habits first.
    """
    return (habit.created_at, habit.name)


def _period_is(periodicity: str, habit: Habit) -> bool:
    """True when ``habit`` uses ``periodicity``."""
    return habit.periodicity == periodicity


def _require_period(periodicity: object) -> str:
    """Return ``daily`` or ``weekly``.

    Raises:
        ValueError: If the value is not one of those two periods.
    """
    if not isinstance(periodicity, str):
        raise ValueError("Periodicity must be 'daily' or 'weekly'.")
    cleaned = periodicity.strip().lower()
    if cleaned not in PERIODS:
        raise ValueError("Periodicity must be 'daily' or 'weekly'.")
    return cleaned


def _as_given_date(reference: date | None) -> date | None:
    """Return the calendar date that was passed in.

    ``None`` stays ``None``. There is no default of today: the caller
    decides the cut-off, and an omitted cut-off means the whole history.

    Raises:
        ValueError: If ``reference`` is not a date.
    """
    if reference is None:
        return None
    if isinstance(reference, datetime):
        return reference.date()
    if isinstance(reference, date):
        return reference
    raise ValueError("Reference must be a date.")


def _dates_for_habit(
    habit: Habit,
    completions: Sequence[Completion],
    reference: date | None,
) -> list[date]:
    """One date per period this habit actually checked off.

    Other habits' rows are ignored. Dates after ``reference`` are ignored
    when a reference is given. Grouping by period is what makes two
    check-offs on the same day count once.
    """
    own = filter(lambda completion: completion.habit_id == habit.id, completions)
    days = map(lambda completion: _logged_date(completion.timestamp), own)
    if reference is not None:
        limit = _period_key(reference, habit.periodicity)
        days = filter(
            lambda day: _period_key(day, habit.periodicity) <= limit,
            days,
        )
    return _one_date_per_period(habit.periodicity, list(days))


def _one_date_per_period(period: str, days: Sequence[date]) -> list[date]:
    """Collapse every check-off in a period down to one representative date."""
    key_of = partial(_key_for, period)
    ordered = sorted(days, key=key_of)
    grouped = groupby(ordered, key=key_of)
    return list(map(lambda item: next(item[1]), grouped))


def _key_for(period: str, day: date) -> tuple[int, ...]:
    """Period identity of ``day``, for sorting and grouping."""
    return _period_key(day, period)


def _longest_run(period: str, days: Sequence[date]) -> int:
    """Length of the longest run of successive periods in ``days``.

    ``days`` is already one date per period, in order. A gap resets the
    run. The previous period is found with ``_previous_period`` so an
    ISO week that crosses 1 January stays intact.
    """

    def step(
        state: tuple[int, int, date | None],
        day: date,
    ) -> tuple[int, int, date | None]:
        best, run, previous = state
        follows = previous is not None and _follows(previous, day, period)
        run = run + 1 if follows else 1
        return (max(best, run), run, day)

    best, _run, _previous = reduce(step, days, (0, 0, None))
    return best


def _follows(previous: date, day: date, period: str) -> bool:
    """True when ``day`` is the period immediately after ``previous``.

    The step back uses ``_previous_period`` rather than subtracting week
    numbers, so the week that starts on 29 Dec 2025 is adjacent to the
    week that starts on 5 Jan 2026.
    """
    return _period_key(_previous_period(day, period), period) == _period_key(previous, period)


def _streak_rank(row: tuple[Habit, int]) -> tuple[int, str, str]:
    """Longest streak first, then the earliest habit, then the name."""
    habit, streak = row
    return (-streak, habit.created_at, habit.name)


def _struggle_row(
    habit: Habit,
    completions: Sequence[Completion],
    year: int,
    month: int,
) -> tuple[Habit, int, int]:
    """``(habit, missed periods, periods that counted)`` for one month."""
    periods = _periods_in_month(habit, year, month)
    checked = _checked_keys(habit, completions)

    def count_miss(total: int, day: date) -> int:
        return total + (_period_key(day, habit.periodicity) not in checked)

    missed = reduce(count_miss, periods, 0)
    return (habit, missed, len(periods))


def _periods_in_month(habit: Habit, year: int, month: int) -> list[date]:
    """Periods of ``habit`` in the month, starting on its creation date.

    Earlier days are not a miss: the habit did not exist yet.
    """
    created = _logged_date(habit.created_at)
    if habit.periodicity == "daily":
        candidates = _days_in_month(year, month)
    else:
        candidates = _mondays_in_month(year, month)
    return list(filter(lambda day: day >= created, candidates))


def _days_in_month(year: int, month: int) -> list[date]:
    """Every calendar date in the month."""
    last = monthrange(year, month)[1]
    return list(map(lambda day: date(year, month, day), range(1, last + 1)))


def _mondays_in_month(year: int, month: int) -> list[date]:
    """Monday of each ISO week that starts during the month.

    The week is identified by its Monday. A week that starts in the
    previous month is that month's period, even if it spills in here.
    """
    first = date(year, month, 1)
    offset = (7 - first.weekday()) % 7
    monday = first + timedelta(days=offset)
    return list(_mondays_until_month_ends(monday, month))


def _mondays_until_month_ends(monday: date, month: int) -> list[date]:
    """Mondays from ``monday`` while they stay in ``month``."""
    collected: list[date] = []
    cursor = monday
    while cursor.month == month:
        collected.append(cursor)
        cursor = cursor + timedelta(days=7)
    return collected


def _checked_keys(habit: Habit, completions: Sequence[Completion]) -> set[tuple[int, ...]]:
    """Period keys this habit has at least one check-off in."""
    own = filter(lambda completion: completion.habit_id == habit.id, completions)
    return set(
        map(
            lambda completion: _period_key(
                _logged_date(completion.timestamp),
                habit.periodicity,
            ),
            own,
        )
    )


def _struggle_rank(row: tuple[Habit, int, int]) -> tuple[int, str]:
    """Most missed periods first, then the habit name."""
    habit, missed, _total = row
    return (-missed, habit.name)


def _require_reference(reference: object) -> date:
    """A calendar date, reduced from a datetime when needed.

    Raises:
        ValueError: If no date was given, or the value is not a date.
    """
    day = _as_given_date(reference)  # type: ignore[arg-type]
    if day is None:
        raise ValueError("A reference date is required.")
    return day


def _monday_of(day: date) -> date:
    """The Monday of the ISO week that contains ``day``."""
    return day - timedelta(days=day.weekday())


def _habit_rows(habit: Habit, completions: Sequence[Completion]):
    """``(date, minutes)`` for each check-off of this habit."""
    own = filter(lambda completion: completion.habit_id == habit.id, completions)
    return map(lambda completion: (_logged_date(completion.timestamp), completion.minutes_spent), own)


def _row_day(row: tuple[date, int]) -> date:
    """The date part of a ``(date, minutes)`` row."""
    return row[0]


def _minutes_between(rows: Sequence[tuple[date, int]], first: date, last: date) -> int:
    """Total minutes on days from ``first`` to ``last``, both included."""
    inside = filter(lambda row: first <= row[0] <= last, rows)
    return reduce(lambda total, row: total + row[1], inside, 0)


def _missed_days(logged: frozenset, created: date, first: date, last: date) -> int:
    """Days from ``first`` to ``last`` with no check-off, from creation on."""
    span = map(lambda offset: first + timedelta(days=offset), range((last - first).days + 1))
    due = filter(lambda day: day >= created, span)
    return len(list(filter(lambda day: day not in logged, due)))


def _missed_week(logged: frozenset, created: date, first: date, last: date) -> int:
    """1 when the whole week had no check-off and the habit already existed."""
    existed = created <= last
    anything = any(map(lambda day: first <= day <= last, logged))
    return 1 if existed and not anything else 0


def _best_day(rows: Sequence[tuple[date, int]], first: date, last: date):
    """The busiest day in the range as ``(date, minutes)``, or ``None``.

    Several entries on one day are added together. Equal days go to the
    earlier date.
    """
    inside = filter(lambda row: first <= row[0] <= last, rows)
    per_day = reduce(
        lambda totals, row: {**totals, row[0]: totals.get(row[0], 0) + row[1]},
        inside,
        {},
    )
    if not per_day:
        return None
    return min(per_day.items(), key=lambda item: (-item[1], item[0]))


def _count_text(count: int, one: str, many: str) -> str:
    """``1 day`` or ``3 days``."""
    return f"{count} {one if count == 1 else many}"


def _best_message(name: str, facts: dict) -> str:
    """The positive sentence for one habit."""
    this_week, last_week = facts["this_week"], facts["last_week"]
    if this_week > last_week and last_week == 0:
        return f"You logged {this_week} min on {name} this week and nothing last week. Good start."
    if this_week > last_week:
        return (
            f"You spent {this_week - last_week} min more on {name} this week than last week "
            f"({this_week} min against {last_week} min). Keep it up."
        )
    best_day = facts["best_day"]
    if best_day is not None and facts["periodicity"] == "daily":
        day, minutes = best_day
        return f"Your best day for {name} this week is {WEEKDAYS[day.weekday()]} with {minutes} min."
    if this_week > 0:
        return f"You logged {this_week} min on {name} this week."
    return f"No best point for {name} yet. Log some time to see one."


def _worst_message(name: str, facts: dict) -> str:
    """The sentence about missed days or weeks, with advice."""
    advice = f"You should review your routine for {name}."
    if facts["periodicity"] == "daily":
        missed = facts["missed_this_week"]
        if missed > 0:
            days = _count_text(missed, "day", "days")
            return f"You did not spend enough time on {name}: {days} missed this week so far. {advice}"
        return f"No missed days for {name} this week so far. Nothing to fix."
    if facts["missed_last_week"] > 0:
        return f"You missed {name} last week. {advice}"
    if facts["this_week"] == 0:
        return f"Nothing logged for {name} this week yet. Plan a time for it before the week ends."
    return f"No missed weeks for {name}. Nothing to fix."
