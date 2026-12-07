"""Period keys shared by the analytics class and the pure functions.

A daily period is one calendar date. A weekly period is an ISO week
(``date.isocalendar()``), which has its own year. Week 1 of a year can
start in December of the previous calendar year, so week numbers are
never subtracted by hand. The previous week is found by going back
seven days and reading ``isocalendar()`` again.

``monthly`` is only a summing window for the progress table. It is not
a habit period. These helpers used to live in ``analytics.py``. They
moved here so the pure functions can use the same rules without
importing the database.
"""

from datetime import date, datetime, timedelta

# Windows ``total_time`` can sum. ``monthly`` is the progress table's
# calendar month. It is not a habit periodicity (see ``models.PERIODS``).
WINDOWS = ("daily", "weekly", "monthly")


def _clean_period(period: object) -> str:
    """Return ``daily``, ``weekly`` or ``monthly``.

    ``monthly`` is only a summing window for the progress table. A habit
    cannot be created with that period.
    """
    if not isinstance(period, str):
        raise ValueError("Period must be 'daily', 'weekly' or 'monthly'.")
    cleaned = period.strip().lower()
    if cleaned not in WINDOWS:
        raise ValueError("Period must be 'daily', 'weekly' or 'monthly'.")
    return cleaned


def _logged_date(timestamp: str) -> date:
    """Calendar date of an ISO timestamp stored on a completion."""
    return datetime.fromisoformat(timestamp).date()


def _period_key(day: date, period: str) -> tuple[int, ...]:
    """Identity of the period that contains ``day``.

    Weekly keys use the ISO year, not the calendar year. Otherwise the
    last days of December would be grouped with the wrong week.
    """
    if period == "daily":
        return (day.toordinal(),)
    if period == "monthly":
        return (day.year, day.month)
    iso = day.isocalendar()
    return (iso.year, iso.week)


def _previous_period(day: date, period: str) -> date:
    """The date one period before ``day``, staying inside that period's key.

    Streaks walk daily and weekly habits only. The month column sums
    minutes; it does not step backwards through months.
    """
    if period == "daily":
        return day - timedelta(days=1)
    return day - timedelta(days=7)
