# habittracker

A small habit tracker for the command line. Habits and their daily completions
live in a local SQLite database, and the CLI reports a current and best streak
for each habit.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Run it as a module:

```bash
python -m habittracker list
```

## Usage

```bash
python -m habittracker add "read 20 pages"
python -m habittracker done "read 20 pages"
python -m habittracker done "read 20 pages" --date 2024-05-09
python -m habittracker undone "read 20 pages" --date 2024-05-09
python -m habittracker streak "read 20 pages"
python -m habittracker list
```

`list` prints one line per habit:

```
read 20 pages  streak 3    best 7    total 21   last 2024-05-10
```

A current streak counts consecutive days ending today. If today has not been
marked yet, the streak is measured from yesterday instead, so it does not look
broken first thing in the morning.

## Database location

By default the database is `~/.local/share/habittracker/habits.db`. Override it
with `--db /path/to/habits.db` or by setting `HABITTRACKER_DB`.

## Tests

```bash
pytest
```
