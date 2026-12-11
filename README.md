# Activity Time Habit Tracker

A desktop habit tracker in Python. It helps you record how much time you spend on everyday activities and see your progress over time. Daily habits might be study time, cooking, exercise, sleeping and cleaning. Weekly habits might be shopping and a part-time job.

Built for the IU course *Object Oriented and Functional Programming with Python* (DLBDSOOFPP01).

## Features

- Private accounts: sign up and log in. Passwords are stored as salted PBKDF2 hashes, never as plain text.
- Create **daily** or **weekly** habits, from seven predefined templates or with your own name. Each habit is stamped with its creation date and time.
- Every habit is a coloured button on the dashboard. Click it to log the minutes you spent. Each entry is stamped with the date and time it was saved.
- Rename or delete a habit (delete asks for confirmation and removes the habit with its entries).
- A table with minutes for today, this week and this month, the current streak and the longest streak of every habit.
- A notice on the dashboard for habits with no time logged this week.
- A weekly bar chart, a CSV export of your own records, and an Insights window with a best point and a point to improve for any activity.
- Everything is saved locally in SQLite, so your progress is still there at the next login.

## Requirements

- Python 3.10 or newer. The app was developed and tested with Python 3.14. Tkinter comes with the standard Python installer.
- Two packages from `requirements.txt`: `pytest` (tests) and `matplotlib` (the weekly bar chart).

## Installation and start

1. Get the code and open the project folder:

   ```powershell
   git clone https://github.com/Cherokoskei/activity_time_habit_tracker-IU.git
   cd activity_time_habit_tracker-IU
   ```

   (Or download the ZIP from GitHub, unzip it and open the folder.)

2. Install the packages once:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Start the app:

   ```powershell
   python main.py
   ```

The log-in window opens. Your data is stored in `habits.db` in the project folder and is created on first launch. Deleting that file starts again with an empty database. If `pip` is not recognised on Windows, always write `python -m pip`.

## Using the app

1. **Sign up.** On the log-in window choose **Sign up**. Enter your name, email and password, and type the password again in **Confirm password**. Both boxes must match. Then log in with your email and password. A wrong password and an unknown email show the same error message.
2. **The dashboard.** The toolbar has **New habit**, **Rename**, **Delete**, **This week**, **Insights** and **Export CSV**, and **Log out** is in the top right corner. Rename and Delete stay greyed out until at least one habit exists.
3. **Create a habit.** Click **New habit**. Pick one of the seven templates or type a name, choose **Daily** or **Weekly**, and click **Add habit**. The habit appears as a button: daily habits are blue and weekly habits are amber. You cannot have two habits with the same name.
4. **Complete a task and log time.** Click a habit button. In the window that opens, type the minutes you spent and click **Add** (or press Enter). The entry is saved with the current date and time and appears in the **Already logged** list. You can log more than once in the same day or week. Click **Done** when you are finished.
5. **Rename.** Click **Rename**, choose a habit, change the name and click **Save name**. Only that habit changes.
6. **Delete.** Click **Delete**, choose a habit and confirm. The habit and all its entries are removed.
7. **Progress.** Each button shows the minutes in the current period (today for a daily habit, this ISO week for a weekly habit) and the current streak. The **All activities** table shows, for every habit, the minutes for today, this week and this month, the current streak and the longest streak. A missed day or week sets the current streak back to zero, while the longest streak looks at the whole history and does not drop. The line above the table shows the totals of all habits together.
8. **Weekly notice.** A banner lists the habits with no time logged this week. It turns green when every habit has some time.
9. **This week (chart).** Opens a bar chart of the minutes logged in the current ISO week for every habit. Blue bars are daily habits and amber bars are weekly habits.
10. **Insights.** Pick an activity to see how it went this week compared with last week. The window shows the minutes for both weeks, a best point (for example "You spent 55 min more on Cooking this week than last week") and a point that needs attention. For a daily habit that is the number of days missed this week so far, for a weekly habit it is a missed week, and the advice is to review your routine for that activity. Today is never counted as missed, and days before the habit was created are not counted.
11. **Export CSV.** Saves your habits and time entries to a CSV file you choose. It does not contain your password, and other accounts' habits are not included.

## Predefined habits and example data

The create window offers these templates:

| Habit | Periodicity |
| --- | --- |
| IU study time | Daily |
| Cooking | Daily |
| Exercise | Daily |
| Sleeping | Daily |
| Cleaning | Daily |
| Shopping | Weekly |
| Part-time job | Weekly |

`tests/conftest.py` builds the same seven habits with example entries for four weeks (Monday 5 January 2026 to Sunday 1 February 2026). The tests use this data as their fixture.

## Analytics

The analytics functions are in `analytics_functions.py`. They are written in a functional style: each one is a pure function that takes lists of `Habit` and `Completion` objects and returns a new result. They do not open the database, read the clock, print anything or change the lists you pass in, so the same input always gives the same answer. The `Analytics` class loads the rows from SQLite and passes them in, and the dashboard reads the results through `HabitTracker`.

| Function | What it returns |
| --- | --- |
| `list_habits(habits)` | The currently tracked (active) habits, earliest created first |
| `habits_by_periodicity(habits, "daily")` | All habits that are daily, or all that are weekly |
| `longest_streak(habit, completions)` | The longest run of consecutive periods for one habit |
| `longest_streak_all(habits, completions)` | The habit with the longest streak and its length, or `None` |
| `longest_streaks_by_habit(habits, completions)` | Every habit with its longest streak, longest first |
| `struggled_habits(habits, completions, year, month)` | `(habit, missed, total)` for a month, most missed first |
| `activity_facts(habit, completions, reference)` | This week and last week in minutes, missed days or weeks, and the busiest day, for one habit |
| `insight_messages(habit, facts)` | The best point and the point that needs attention, as two sentences |

How the numbers are counted:

- A daily streak counts consecutive days. A weekly streak counts consecutive ISO weeks. Two entries in the same day or week count once, and a missed period ends the run. A week that crosses 1 January stays one week.
- For `struggled_habits`, a daily habit has one period per day of the month. A weekly habit has one period per ISO week that starts on a Monday inside the month. Periods before the habit was created are not counted.
- A `reference` date limits which entries count. Leaving it out means the whole history. The functions never use today's date themselves.

Example in Python:

```python
from analytics_functions import longest_streak_all, struggled_habits

best = longest_streak_all(habits, completions)          # (habit, streak) or None
rows = struggled_habits(habits, completions, 2026, 1)   # January 2026
```

Through the tracker, with a logged-in `user`:

```python
tracker.longest_streak_all(user)
tracker.habits_by_periodicity(user, "weekly")
tracker.struggled_last_month(user)
tracker.activity_insight(user, habit_id)   # best point and point to improve
```

## Tests

From the project folder:

```powershell
python -m pytest
```

The tests use an in-memory database and fixed dates. They do not open a window and they do not read `habits.db`. They cover the database, models, sign up and log in, the habit tracker, the analytics functions, the insights, the duplicate-name rule, and the chart and export helpers.

## Design

The windows call `AuthService` and `HabitTracker`. Those classes use the `Database` class, which is the only place with SQL. The GUI never talks to SQLite itself. `Habit` stores what a habit is and how often it recurs, and `Completion` stores one logged entry with its own timestamp. `diagrams_text.md` describes the original phase 1 class diagram and user flow in plain text.

## Project structure

```text
activity_time_habit_tracker-IU/
├── main.py                 # starts the app
├── database.py             # all SQLite access
├── models.py               # User, Habit, Completion
├── auth.py                 # sign up and log in
├── tracker.py              # create, rename, delete, log time, insights
├── analytics.py            # totals, streaks, summary, loads data for the functions
├── analytics_functions.py  # pure functions: streaks, habits by period, missed periods, insights
├── periods.py              # shared day and ISO-week helpers
├── charts.py               # draws the weekly bar chart
├── templates.py            # the seven predefined habits
├── gui/
│   ├── app.py              # switches between screens
│   ├── login.py            # log in and sign up
│   └── dashboard.py        # habit buttons, dialogs, progress, insights
├── tests/                  # pytest, no GUI
├── requirements.txt        # pytest and matplotlib
├── diagrams_text.md        # phase 1 design in text form
└── habits.db               # created on first launch
```
## License

Created for coursework at IU Internationale Hochschule. For educational and personal use.