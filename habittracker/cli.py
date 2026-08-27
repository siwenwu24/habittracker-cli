"""Command line entry point."""

import argparse
import sys
from pathlib import Path

from . import db, exporter
from .core import (
    HabitError,
    add_habit,
    current_streak,
    longest_streak,
    mark_done,
    summary,
    unmark,
)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="habits", description="Track daily habits and their streaks."
    )
    parser.add_argument(
        "--db", help="path to the SQLite database (default: ~/.local/share/habittracker/habits.db)"
    )
    sub = parser.add_subparsers(dest="command")

    p_add = sub.add_parser("add", help="add a new habit")
    p_add.add_argument("name")

    sub.add_parser("list", help="list habits with their streaks")

    p_done = sub.add_parser("done", help="mark a habit done for a day")
    p_done.add_argument("name")
    p_done.add_argument("--date", dest="day", help="YYYY-MM-DD, defaults to today")

    p_undone = sub.add_parser("undone", help="remove a completion for a day")
    p_undone.add_argument("name")
    p_undone.add_argument("--date", dest="day", help="YYYY-MM-DD, defaults to today")

    p_streak = sub.add_parser("streak", help="show the streak for one habit")
    p_streak.add_argument("name")

    p_export = sub.add_parser("export", help="write the full history to a CSV file")
    p_export.add_argument(
        "-o", "--output", help="CSV path (default: habits-<timestamp>.csv)"
    )

    return parser


def cmd_add(conn, args):
    add_habit(conn, args.name)
    print("added habit: %s" % args.name.strip())


def cmd_list(conn, args):
    rows = summary(conn)
    if not rows:
        print("no habits yet - try: habits add \"drink water\"")
        return

    width = max(len(row["name"]) for row in rows)
    for row in rows:
        print(
            "%-*s  streak %-4d best %-4d total %-4d last %s"
            % (
                width,
                row["name"],
                row["current_streak"],
                row["longest_streak"],
                row["total"],
                row["last_done"] or "-",
            )
        )


def cmd_done(conn, args):
    when = mark_done(conn, args.name, args.day)
    print("%s done on %s (streak: %d)" % (
        args.name.strip(), when.isoformat(), current_streak(conn, args.name)
    ))


def cmd_undone(conn, args):
    when = args.day or "today"
    if unmark(conn, args.name, args.day):
        print("cleared %s for %s" % (args.name.strip(), when))
    else:
        print("%s was not marked done for %s" % (args.name.strip(), when))


def cmd_streak(conn, args):
    print(
        "%s: current %d, best %d"
        % (
            args.name.strip(),
            current_streak(conn, args.name),
            longest_streak(conn, args.name),
        )
    )


def cmd_export(conn, args):
    path = Path(args.output) if args.output else Path(exporter.default_export_name())
    rows = exporter.write_csv(conn, path)
    print("exported %d row(s) to %s" % (rows, path))


COMMANDS = {
    "add": cmd_add,
    "list": cmd_list,
    "done": cmd_done,
    "undone": cmd_undone,
    "streak": cmd_streak,
    "export": cmd_export,
}


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 1

    conn = db.connect(args.db)
    try:
        return COMMANDS[args.command](conn, args) or 0
    except HabitError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
