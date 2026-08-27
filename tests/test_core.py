from datetime import date, timedelta

import pytest

from habittracker import core


def test_add_and_list_habits(conn):
    core.add_habit(conn, "read")
    core.add_habit(conn, "stretch")

    names = [row["name"] for row in core.list_habits(conn)]
    assert names == ["read", "stretch"]


def test_add_habit_strips_whitespace(conn):
    core.add_habit(conn, "  floss  ")
    assert core.get_habit(conn, "floss")["name"] == "floss"


def test_duplicate_habit_is_rejected(conn):
    core.add_habit(conn, "read")
    with pytest.raises(core.HabitError):
        core.add_habit(conn, "read")


def test_empty_habit_name_is_rejected(conn):
    with pytest.raises(core.HabitError):
        core.add_habit(conn, "   ")


def test_unknown_habit_raises(conn):
    with pytest.raises(core.HabitError):
        core.mark_done(conn, "nope")


def test_mark_done_is_idempotent(conn):
    core.add_habit(conn, "read")
    core.mark_done(conn, "read", "2024-01-01")
    core.mark_done(conn, "read", "2024-01-01")

    assert core.completions(conn, "read") == [date(2024, 1, 1)]


def test_bad_date_raises(conn):
    core.add_habit(conn, "read")
    with pytest.raises(core.HabitError):
        core.mark_done(conn, "read", "01/01/2024")


def test_unmark(conn):
    core.add_habit(conn, "read")
    core.mark_done(conn, "read", "2024-01-01")

    assert core.unmark(conn, "read", "2024-01-01") is True
    assert core.unmark(conn, "read", "2024-01-01") is False
    assert core.completions(conn, "read") == []


def test_current_streak_counts_back_from_today(conn):
    today = date(2024, 5, 10)
    core.add_habit(conn, "read")
    for offset in range(3):
        core.mark_done(conn, "read", today - timedelta(days=offset))

    assert core.current_streak(conn, "read", today) == 3


def test_current_streak_survives_a_missing_today(conn):
    today = date(2024, 5, 10)
    core.add_habit(conn, "read")
    core.mark_done(conn, "read", today - timedelta(days=1))
    core.mark_done(conn, "read", today - timedelta(days=2))

    assert core.current_streak(conn, "read", today) == 2


def test_current_streak_is_zero_after_a_gap(conn):
    today = date(2024, 5, 10)
    core.add_habit(conn, "read")
    core.mark_done(conn, "read", today - timedelta(days=3))

    assert core.current_streak(conn, "read", today) == 0


def test_current_streak_with_no_completions(conn):
    core.add_habit(conn, "read")
    assert core.current_streak(conn, "read", date(2024, 5, 10)) == 0


def test_longest_streak_picks_the_best_run(conn):
    core.add_habit(conn, "read")
    for day in ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-09", "2024-01-10"]:
        core.mark_done(conn, "read", day)

    assert core.longest_streak(conn, "read") == 3


def test_summary_reports_each_habit(conn):
    today = date(2024, 5, 10)
    core.add_habit(conn, "read")
    core.add_habit(conn, "walk")
    core.mark_done(conn, "read", today)
    core.mark_done(conn, "read", today - timedelta(days=1))

    rows = {row["name"]: row for row in core.summary(conn, today)}
    assert rows["read"]["total"] == 2
    assert rows["read"]["current_streak"] == 2
    assert rows["read"]["last_done"] == today.isoformat()
    assert rows["walk"]["total"] == 0
    assert rows["walk"]["last_done"] is None
