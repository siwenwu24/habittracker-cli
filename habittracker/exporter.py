"""Reading habit history out to CSV and loading it back in."""

import csv
from datetime import date, datetime

from .core import HabitError, parse_day

FIELDNAMES = ["habit", "created_at", "done_on"]


def default_export_name(now=None):
    """Local filename used when the user does not pass --output."""
    now = now or datetime.now()
    return "habits-%s.csv" % now.strftime("%Y%m%d-%H%M%S")


def history_rows(conn):
    """Every completion as a flat row, plus a blank row per unused habit.

    Habits that have never been marked done still get a row with an empty
    ``done_on`` so that an export followed by a restore keeps them.
    """
    rows = conn.execute(
        """
        SELECT h.name AS habit, h.created_at AS created_at, c.done_on AS done_on
        FROM habits h
        LEFT JOIN completions c ON c.habit_id = h.id
        ORDER BY h.name, c.done_on
        """
    ).fetchall()
    return [
        {
            "habit": row["habit"],
            "created_at": row["created_at"],
            "done_on": row["done_on"] or "",
        }
        for row in rows
    ]


def write_csv(conn, path):
    """Write the full history to ``path`` and return the number of rows."""
    rows = history_rows(conn)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def read_csv(handle):
    """Parse an exported CSV into validated rows."""
    reader = csv.DictReader(handle)
    if reader.fieldnames is None:
        raise HabitError("backup file is empty")

    missing = [name for name in FIELDNAMES if name not in reader.fieldnames]
    if missing:
        raise HabitError(
            "backup file is missing column(s): %s" % ", ".join(missing)
        )

    rows = []
    for number, raw in enumerate(reader, start=2):
        habit = (raw.get("habit") or "").strip()
        if not habit:
            raise HabitError("line %d: missing habit name" % number)

        created_at = (raw.get("created_at") or "").strip()
        done_on = (raw.get("done_on") or "").strip()
        # parse_day raises HabitError on anything that is not YYYY-MM-DD.
        if created_at:
            parse_day(created_at)
        if done_on:
            parse_day(done_on)

        rows.append(
            {"habit": habit, "created_at": created_at, "done_on": done_on}
        )
    return rows


def rebuild(conn, rows):
    """Replace the contents of the database with ``rows``.

    Returns ``(habit_count, completion_count)``. Everything happens in one
    transaction, so a bad file leaves the existing database untouched.
    """
    created = {}
    completions = set()
    for row in rows:
        habit = row["habit"]
        existing = created.get(habit)
        if not existing or (row["created_at"] and row["created_at"] < existing):
            created[habit] = row["created_at"] or existing or date.today().isoformat()
        if row["done_on"]:
            completions.add((habit, row["done_on"]))

    with conn:
        conn.execute("DELETE FROM completions")
        conn.execute("DELETE FROM habits")
        ids = {}
        for habit in sorted(created):
            cur = conn.execute(
                "INSERT INTO habits (name, created_at) VALUES (?, ?)",
                (habit, created[habit]),
            )
            ids[habit] = cur.lastrowid
        for habit, done_on in sorted(completions):
            conn.execute(
                "INSERT INTO completions (habit_id, done_on) VALUES (?, ?)",
                (ids[habit], done_on),
            )

    return len(created), len(completions)
