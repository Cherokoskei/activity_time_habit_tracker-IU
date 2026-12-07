"""Tests for the rule that one user cannot have two habits with the same name."""

import pytest

from tracker import HabitTracker


def test_second_habit_with_the_same_name_is_rejected(db, test_user) -> None:
    tracker = HabitTracker(db)
    tracker.create_habit(test_user["id"], "Exercise", "daily")
    with pytest.raises(ValueError, match="already have"):
        tracker.create_habit(test_user["id"], "Exercise", "daily")
    assert len(tracker.get_habits(test_user["id"])) == 1


@pytest.mark.parametrize("again", ["exercise", "  EXERCISE  ", "Exercise"])
def test_the_check_ignores_capital_letters_and_spaces(db, test_user, again: str) -> None:
    tracker = HabitTracker(db)
    tracker.create_habit(test_user["id"], "Exercise", "daily")
    with pytest.raises(ValueError):
        tracker.create_habit(test_user["id"], again, "weekly")


def test_two_users_can_use_the_same_name(db, test_user) -> None:
    other_id = db.insert(
        "users",
        {"name": "Other", "email": "other@example.com", "password_hash": "x"},
    )
    tracker = HabitTracker(db)
    tracker.create_habit(test_user["id"], "Exercise", "daily")
    tracker.create_habit(other_id, "Exercise", "daily")
    assert len(tracker.get_habits(other_id)) == 1


def test_renaming_to_a_name_in_use_is_rejected(db, test_user) -> None:
    tracker = HabitTracker(db)
    tracker.create_habit(test_user["id"], "Exercise", "daily")
    cooking = tracker.create_habit(test_user["id"], "Cooking", "daily")
    with pytest.raises(ValueError, match="already have"):
        tracker.edit_habit(test_user["id"], cooking.id, name="exercise")
    names = [h.name for h in tracker.get_habits(test_user["id"])]
    assert names == ["Exercise", "Cooking"]


def test_a_habit_can_change_only_the_capitals_of_its_own_name(db, test_user) -> None:
    tracker = HabitTracker(db)
    habit = tracker.create_habit(test_user["id"], "Exercise", "daily")
    tracker.edit_habit(test_user["id"], habit.id, name="exercise")
    assert tracker.get_habits(test_user["id"])[0].name == "exercise"


def test_a_name_can_be_reused_after_the_habit_is_deleted(db, test_user) -> None:
    tracker = HabitTracker(db)
    habit = tracker.create_habit(test_user["id"], "Exercise", "daily")
    tracker.delete_habit(test_user["id"], habit.id)
    tracker.create_habit(test_user["id"], "Exercise", "daily")
    assert len(tracker.get_habits(test_user["id"])) == 1
