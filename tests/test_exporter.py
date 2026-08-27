from datetime import date

import pytest

from habittracker import core, exporter
from habittracker.core import HabitError


def seed(conn):
    core.add_habit(conn, "read")
    core.add_habit(conn, "walk")
    core.add_habit(conn, "unused")
    core.mark_done(conn, "read", "2024-01-01")
    core.mark_done(conn, "read", "2024-01-02")
    core.mark_done(conn, "walk", "2024-01-02")


def test_history_rows_includes_habits_without_completions(conn):
    seed(conn)
    rows = exporter.history_rows(conn)

    assert {"habit": "unused", "created_at": date.today().isoformat(), "done_on": ""} in rows
    assert len(rows) == 4


def test_write_csv_has_a_header_and_one_row_per_completion(conn, tmp_path):
    seed(conn)
    target = tmp_path / "habits.csv"

    assert exporter.write_csv(conn, target) == 4

    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "habit,created_at,done_on"
    assert lines[1].startswith("read,")
    assert len(lines) == 5


def test_export_then_restore_round_trips(conn, tmp_path):
    seed(conn)
    target = tmp_path / "habits.csv"
    exporter.write_csv(conn, target)

    # Wipe the database, then rebuild it from the CSV.
    conn.execute("DELETE FROM completions")
    conn.execute("DELETE FROM habits")
    conn.commit()

    with open(target, encoding="utf-8", newline="") as handle:
        rows = exporter.read_csv(handle)
    habits, completions = exporter.rebuild(conn, rows)

    assert (habits, completions) == (3, 3)
    assert [row["name"] for row in core.list_habits(conn)] == ["read", "unused", "walk"]
    assert core.completions(conn, "read") == [date(2024, 1, 1), date(2024, 1, 2)]
    assert core.completions(conn, "unused") == []
    assert core.longest_streak(conn, "read") == 2


def test_rebuild_replaces_existing_data(conn, tmp_path):
    core.add_habit(conn, "old habit")
    core.mark_done(conn, "old habit", "2024-01-01")

    rows = [{"habit": "new habit", "created_at": "2024-02-01", "done_on": "2024-02-02"}]
    exporter.rebuild(conn, rows)

    assert [row["name"] for row in core.list_habits(conn)] == ["new habit"]


def test_rebuild_deduplicates_repeated_completions(conn):
    rows = [
        {"habit": "read", "created_at": "2024-01-01", "done_on": "2024-01-02"},
        {"habit": "read", "created_at": "2024-01-01", "done_on": "2024-01-02"},
    ]
    assert exporter.rebuild(conn, rows) == (1, 1)


def test_rebuild_keeps_the_earliest_created_at(conn):
    rows = [
        {"habit": "read", "created_at": "2024-03-01", "done_on": "2024-03-02"},
        {"habit": "read", "created_at": "2024-01-01", "done_on": "2024-03-03"},
    ]
    exporter.rebuild(conn, rows)

    assert core.get_habit(conn, "read")["created_at"] == "2024-01-01"


def test_read_csv_rejects_a_missing_column(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("habit,done_on\nread,2024-01-01\n", encoding="utf-8")

    with open(path, encoding="utf-8") as handle:
        with pytest.raises(HabitError) as excinfo:
            exporter.read_csv(handle)
    assert "created_at" in str(excinfo.value)


def test_read_csv_rejects_a_blank_habit_name(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("habit,created_at,done_on\n,2024-01-01,2024-01-02\n", encoding="utf-8")

    with open(path, encoding="utf-8") as handle:
        with pytest.raises(HabitError):
            exporter.read_csv(handle)


def test_read_csv_rejects_a_malformed_date(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text(
        "habit,created_at,done_on\nread,2024-01-01,01/02/2024\n", encoding="utf-8"
    )

    with open(path, encoding="utf-8") as handle:
        with pytest.raises(HabitError):
            exporter.read_csv(handle)


def test_read_csv_rejects_an_empty_file(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("", encoding="utf-8")

    with open(path, encoding="utf-8") as handle:
        with pytest.raises(HabitError):
            exporter.read_csv(handle)


def test_a_bad_row_leaves_the_database_untouched(conn, tmp_path):
    seed(conn)
    before = exporter.history_rows(conn)

    path = tmp_path / "bad.csv"
    path.write_text(
        "habit,created_at,done_on\nfine,2024-01-01,2024-01-02\nbad,2024-01-01,nope\n",
        encoding="utf-8",
    )
    with open(path, encoding="utf-8") as handle:
        with pytest.raises(HabitError):
            exporter.read_csv(handle)

    assert exporter.history_rows(conn) == before
