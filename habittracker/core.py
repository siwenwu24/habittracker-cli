"""Habit bookkeeping: creating habits, marking them done, counting streaks."""

from datetime import date, datetime, timedelta

DATE_FORMAT = "%Y-%m-%d"


class HabitError(Exception):
    """Raised when a caller asks for something the data does not support."""


def parse_day(value):
    """Accept a YYYY-MM-DD string, a date, or None (meaning today)."""
    if value is None:
        return date.today()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(value, DATE_FORMAT).date()
    except ValueError:
        raise HabitError("dates must look like YYYY-MM-DD, got %r" % (value,))


def add_habit(conn, name):
    """Create a habit and return its row id."""
    name = name.strip()
    if not name:
        raise HabitError("habit name cannot be empty")

    cur = conn.execute("SELECT id FROM habits WHERE name = ?", (name,))
    if cur.fetchone():
        raise HabitError("habit %r already exists" % name)

    cur = conn.execute(
        "INSERT INTO habits (name, created_at) VALUES (?, ?)",
        (name, date.today().isoformat()),
    )
    conn.commit()
    return cur.lastrowid


def list_habits(conn):
    """All habits, oldest first."""
    return conn.execute(
        "SELECT id, name, created_at FROM habits ORDER BY id"
    ).fetchall()


def get_habit(conn, name):
    row = conn.execute(
        "SELECT id, name, created_at FROM habits WHERE name = ?", (name.strip(),)
    ).fetchone()
    if row is None:
        raise HabitError("no habit named %r" % name)
    return row


def mark_done(conn, name, day=None):
    """Record a completion. Marking the same day twice is a no-op."""
    habit = get_habit(conn, name)
    when = parse_day(day)
    conn.execute(
        "INSERT OR IGNORE INTO completions (habit_id, done_on) VALUES (?, ?)",
        (habit["id"], when.isoformat()),
    )
    conn.commit()
    return when


def unmark(conn, name, day=None):
    """Remove a completion. Returns True if a row was actually deleted."""
    habit = get_habit(conn, name)
    when = parse_day(day)
    cur = conn.execute(
        "DELETE FROM completions WHERE habit_id = ? AND done_on = ?",
        (habit["id"], when.isoformat()),
    )
    conn.commit()
    return cur.rowcount > 0


def completions(conn, name):
    """Every day a habit was completed, oldest first."""
    habit = get_habit(conn, name)
    rows = conn.execute(
        "SELECT done_on FROM completions WHERE habit_id = ? ORDER BY done_on",
        (habit["id"],),
    ).fetchall()
    return [parse_day(row["done_on"]) for row in rows]


def current_streak(conn, name, today=None):
    """Consecutive days up to today.

    A habit that was done yesterday but not yet today still counts, so the
    streak does not look broken just because it is early in the day.
    """
    today = parse_day(today)
    done = set(completions(conn, name))
    if not done:
        return 0

    cursor = today if today in done else today - timedelta(days=1)
    streak = 0
    while cursor in done:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def longest_streak(conn, name):
    """The best run of consecutive days the habit has ever had."""
    done = completions(conn, name)
    if not done:
        return 0

    best = run = 1
    for previous, current in zip(done, done[1:]):
        if current - previous == timedelta(days=1):
            run += 1
        else:
            run = 1
        best = max(best, run)
    return best


def summary(conn, today=None):
    """One row per habit with the numbers the CLI wants to show."""
    out = []
    for habit in list_habits(conn):
        days = completions(conn, habit["name"])
        out.append(
            {
                "name": habit["name"],
                "created_at": habit["created_at"],
                "total": len(days),
                "current_streak": current_streak(conn, habit["name"], today),
                "longest_streak": longest_streak(conn, habit["name"]),
                "last_done": days[-1].isoformat() if days else None,
            }
        )
    return out
