"""Progress calculations: time in the current period, and the streak.

A daily period is one calendar date. A weekly period is an ISO week
(``date.isocalendar()``), which has its own year. Week 1 of a year can
start in December of the previous calendar year, so week numbers are
never subtracted by hand. The previous week is found by going back
seven days and reading ``isocalendar()`` again.

Habits are only daily or weekly. The progress table still has a month
column, so totals can also be summed over one calendar month. That
month is a window, not a habit period, and it has no streak of its own.

The reference date defaults to today. Tests pass a fixed date so the
result does not change depending on when the suite runs.

Longest streaks, habits by period and the hardest month are calculated
by the pure functions in ``analytics_functions``. The methods here load
the rows from the database and pass them in.
"""

from datetime import date, datetime, timedelta

import analytics_functions as functions
from database import Database
from models import Completion, Habit, User
from periods import _clean_period, _logged_date, _period_key, _previous_period


class Analytics:
    """Read completions and calculate totals and streaks.

    Arguments:
        database: Open Database. This class only reads.
    """

    def __init__(self, database: Database) -> None:
        self._database = database

    def total_time(
        self,
        habit: Habit,
        period: str,
        reference: date | None = None,
    ) -> int:
        """Total minutes logged for ``habit`` in one period.

        Arguments:
            habit: Habit whose completions are summed. Needs an id.
            period: ``"daily"`` (that calendar date), ``"weekly"``
                (the ISO week that contains the reference date) or
                ``"monthly"`` (that calendar month, for the progress table).
            reference: The date the period is taken from. Defaults to today.

        Returns:
            Whole minutes. Zero when nothing was logged in the period.
            Several entries in the same period are added together.

        Raises:
            ValueError: If ``period`` is not daily, weekly or monthly,
                or the habit has not been saved.
        """
        period_name = _clean_period(period)
        ref = _as_date(reference)
        ref_key = _period_key(ref, period_name)
        total = 0
        for row in self._completion_rows(habit):
            logged = _logged_date(row["timestamp"])
            if _period_key(logged, period_name) == ref_key:
                total += int(row["minutes_spent"])
        return total

    def streak(self, habit: Habit, reference: date | None = None) -> int:
        """Consecutive successful periods ending at the reference period.

        Daily habits count days. Weekly habits count ISO weeks. The
        current period has to contain at least one completion; if it
        was missed, the streak is 0. A gap further back stops the count
        as well. Two completions in one period count as a single period.

        Arguments:
            habit: Habit to measure. Periodicity selects days or weeks.
            reference: End of the streak. Defaults to today.

        Returns:
            How many periods are in the streak.

        Raises:
            ValueError: If the habit has not been saved.
        """
        period_name = _clean_period(habit.periodicity)
        ref = _as_date(reference)
        ref_key = _period_key(ref, period_name)
        # Ignore periods after the reference. A completion later in the
        # same week still counts, because the key is the whole ISO week.
        keys = set()
        for row in self._completion_rows(habit):
            key = _period_key(_logged_date(row["timestamp"]), period_name)
            if key <= ref_key:
                keys.add(key)

        cursor = ref
        count = 0
        while _period_key(cursor, period_name) in keys:
            count += 1
            cursor = _previous_period(cursor, period_name)
        return count

    def summary(self, user: User, reference: date | None = None) -> list[dict]:
        """Progress for every habit belonging to ``user``.

        Arguments:
            user: Account whose habits are listed. Needs an id.
            reference: Date treated as "today" for the totals and streaks.

        Returns:
            One dictionary per habit, in id order, with ``habit_id``,
            ``name``, ``periodicity``, ``total_time`` (current period)
            and ``streak``. The current period follows the habit:
            today for a daily habit, this ISO week for a weekly habit.

        Raises:
            ValueError: If the user has not been saved.
        """
        report = []
        for habit in self._habits_for(user):
            report.append(
                {
                    "habit_id": habit.id,
                    "name": habit.name,
                    "periodicity": habit.periodicity,
                    "total_time": self.total_time(habit, habit.periodicity, reference),
                    "streak": self.streak(habit, reference),
                }
            )
        return report

    def overview(self, user: User, reference: date | None = None) -> list[dict]:
        """Minutes for every habit on the same three periods.

        ``summary`` follows each habit's own period, so a daily habit
        shows today and a weekly habit shows this ISO week. This report
        uses today, this ISO week and this calendar month for every
        habit, which is what a single progress table needs.

        Arguments:
            user: Account whose habits are listed. Needs an id.
            reference: Date treated as today. Defaults to today.

        Returns:
            One dictionary per habit, in id order, with ``habit_id``,
            ``name``, ``periodicity``, ``today``, ``week``, ``month``
            and ``streak``.

        Raises:
            ValueError: If the user has not been saved.
        """
        report = []
        for habit in self._habits_for(user):
            report.append(
                {
                    "habit_id": habit.id,
                    "name": habit.name,
                    "periodicity": habit.periodicity,
                    "today": self.total_time(habit, "daily", reference),
                    "week": self.total_time(habit, "weekly", reference),
                    "month": self.total_time(habit, "monthly", reference),
                    "streak": self.streak(habit, reference),
                }
            )
        return report

    def weekly_minutes(self, user: User, reference: date | None = None) -> list[dict]:
        """Minutes each habit logged in the ISO week of ``reference``.

        Daily and weekly habits are both measured over that same week.
        ``summary`` still uses each habit's own period (today or this
        week). The chart needs one shared week so the bars can be compared.

        Arguments:
            user: Account whose habits are included. Needs an id.
            reference: Any date inside the week. Defaults to today.

        Returns:
            One dictionary per habit, in id order, with ``habit_id``,
            ``name``, ``periodicity`` and ``minutes``. A habit with no
            entries this week is included with zero minutes.

        Raises:
            ValueError: If the user has not been saved.
        """
        return [
            {
                "habit_id": habit.id,
                "name": habit.name,
                "periodicity": habit.periodicity,
                "minutes": self.total_time(habit, "weekly", reference),
            }
            for habit in self._habits_for(user)
        ]

    def lacking_this_week(self, user: User, reference: date | None = None) -> list[dict]:
        """Habits with no minutes in the ISO week of ``reference``.

        A habit counts as lacking for the week when nothing was logged
        between Monday and Sunday, whatever its own period is. Time
        logged earlier in the month but not in this week still counts
        as lacking.

        Arguments:
            user: Account whose habits are checked. Needs an id.
            reference: Any date inside the week. Defaults to today.

        Returns:
            The ``weekly_minutes`` rows whose minutes are zero, in id order.

        Raises:
            ValueError: If the user has not been saved.
        """
        return [row for row in self.weekly_minutes(user, reference) if row["minutes"] == 0]

    def list_habits(self, user: User) -> list[Habit]:
        """Currently tracked habits, earliest created first.

        Arguments:
            user: Account whose habits are listed. Needs an id.

        Returns:
            A new list. See ``analytics_functions.list_habits``.

        Raises:
            ValueError: If the user has not been saved.
        """
        return functions.list_habits(self._habits_for(user))

    def habits_by_periodicity(self, user: User, periodicity: str) -> list[Habit]:
        """Habits of one user that share a periodicity.

        Arguments:
            user: Account whose habits are listed. Needs an id.
            periodicity: ``"daily"`` or ``"weekly"``.

        Returns:
            A new list of the matching habits.

        Raises:
            ValueError: If the periodicity is not daily or weekly, or the
                user has not been saved.
        """
        return functions.habits_by_periodicity(self._habits_for(user), periodicity)

    def longest_streak(self, habit: Habit, reference: date | None = None) -> int:
        """Longest run of consecutive periods for one saved habit.

        ``streak`` stops at the first gap before the reference date. This
        keeps the longest run in the whole history, so it never drops
        after a miss.

        Arguments:
            habit: Saved habit to measure.
            reference: Last date that may count. ``None`` uses the
                whole history.

        Returns:
            How many periods are in the longest run. Zero for no entries.

        Raises:
            ValueError: If the habit has not been saved.
        """
        completions = [Completion.from_row(row) for row in self._completion_history(habit)]
        return functions.longest_streak(habit, completions, reference)

    def longest_streak_all(
        self,
        user: User,
        reference: date | None = None,
    ) -> tuple[Habit, int] | None:
        """The user's habit with the longest streak, and that length.

        Arguments:
            user: Account whose habits are compared. Needs an id.
            reference: Last date that may count. ``None`` uses the
                whole history.

        Returns:
            ``(habit, streak)``, or ``None`` when the user has no habits.

        Raises:
            ValueError: If the user has not been saved.
        """
        habits = self._habits_for(user)
        return functions.longest_streak_all(habits, self._completions_for(habits), reference)

    def longest_streaks_by_habit(
        self,
        user: User,
        reference: date | None = None,
    ) -> list[tuple[Habit, int]]:
        """Every habit of the user with its longest streak, longest first.

        Arguments:
            user: Account whose habits are measured. Needs an id.
            reference: Last date that may count. ``None`` uses the
                whole history.

        Returns:
            ``(habit, streak)`` rows, longest first.

        Raises:
            ValueError: If the user has not been saved.
        """
        habits = self._habits_for(user)
        return functions.longest_streaks_by_habit(
            habits, self._completions_for(habits), reference
        )

    def struggled_last_month(
        self,
        user: User,
        reference: date | None = None,
    ) -> list[tuple[Habit, int, int]]:
        """Habits with the most missed periods in the previous calendar month.

        Arguments:
            user: Account whose habits are scored. Needs an id.
            reference: Date treated as today. The month before it is
                scored. Defaults to today.

        Returns:
            ``(habit, missed_periods, total_periods)``, most missed first.
            See ``analytics_functions.struggled_habits``.

        Raises:
            ValueError: If the user has not been saved.
        """
        today = _as_date(reference)
        # Day 1 of this month, minus one day, is the last day of last
        # month. That is also correct in January (it gives December).
        last_month = today.replace(day=1) - timedelta(days=1)
        habits = self._habits_for(user)
        return functions.struggled_habits(
            habits, self._completions_for(habits), last_month.year, last_month.month
        )

    def activity_insight(self, habit: Habit, reference: date | None = None) -> dict:
        """Best point and weak point of one habit, this week against last week.

        Arguments:
            habit: Saved habit to look at.
            reference: Date treated as today. Defaults to today.

        Returns:
            A dictionary with ``habit_id``, ``name``, ``periodicity``,
            ``this_week`` and ``last_week`` (minutes), and the two
            sentences ``best`` and ``worst``.

        Raises:
            ValueError: If the habit has not been saved.
        """
        today = _as_date(reference)
        completions = [Completion.from_row(row) for row in self._completion_history(habit)]
        facts = functions.activity_facts(habit, completions, today)
        best, worst = functions.insight_messages(habit, facts)
        return {
            "habit_id": habit.id,
            "name": habit.name,
            "periodicity": habit.periodicity,
            "this_week": facts["this_week"],
            "last_week": facts["last_week"],
            "best": best,
            "worst": worst,
        }

    def _habits_for(self, user: User) -> list[Habit]:
        """Active habits owned by ``user``, oldest first."""
        if user.id is None:
            raise ValueError("User has not been saved.")
        rows = self._database.query(
            """
            SELECT id, user_id, name, periodicity, created_at, is_active
            FROM habits
            WHERE user_id = ? AND is_active = 1
            ORDER BY id
            """,
            (user.id,),
        )
        return [Habit.from_row(row) for row in rows]

    def _completion_rows(self, habit: Habit) -> list:
        """Completions for one saved habit."""
        if habit.id is None:
            raise ValueError("Habit has not been saved.")
        return self._database.query(
            """
            SELECT minutes_spent, timestamp
            FROM completions
            WHERE habit_id = ?
            ORDER BY timestamp
            """,
            (habit.id,),
        )

    def _completion_history(self, habit: Habit) -> list:
        """Completion rows with the habit id, for the pure functions."""
        if habit.id is None:
            raise ValueError("Habit has not been saved.")
        return self._database.query(
            """
            SELECT id, habit_id, minutes_spent, timestamp
            FROM completions
            WHERE habit_id = ?
            ORDER BY timestamp, id
            """,
            (habit.id,),
        )

    def _completions_for(self, habits: list[Habit]) -> list[Completion]:
        """Every completion of the given habits, loaded in one query."""
        if not habits:
            return []
        marks = ", ".join("?" for _ in habits)
        rows = self._database.query(
            f"""
            SELECT id, habit_id, minutes_spent, timestamp
            FROM completions
            WHERE habit_id IN ({marks})
            ORDER BY timestamp, id
            """,
            tuple(habit.id for habit in habits),
        )
        return [Completion.from_row(row) for row in rows]


def _as_date(reference: date | None) -> date:
    """Use today when the caller does not pass a date.

    ``datetime`` is a subclass of ``date``, so it is checked first and
    reduced to a calendar date. The time of day does not change the period.
    """
    if reference is None:
        return date.today()
    if isinstance(reference, datetime):
        return reference.date()
    if isinstance(reference, date):
        return reference
    raise ValueError("Reference must be a date.")
