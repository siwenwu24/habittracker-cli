# habittracker

A small habit tracker for the command line. Habits and their daily completions
live in a local SQLite database, and the CLI reports a current and best streak
for each habit. History can be exported to CSV, backed up to an S3-compatible
bucket, and restored onto another machine.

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

`boto3` is only needed for the `backup`, `backups` and `restore` commands; the
rest of the CLI works without it.

## Tracking habits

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

## Exporting history

```bash
python -m habittracker export                    # habits-<timestamp>.csv
python -m habittracker export -o my-habits.csv
```

The CSV has one row per completion, plus one row per habit that has never been
marked done (with an empty `done_on`) so that an export is a complete snapshot:

```csv
habit,created_at,done_on
read 20 pages,2024-04-01,2024-05-09
read 20 pages,2024-04-01,2024-05-10
new habit,2024-05-10,
```

## Backup and restore

`backup` exports the history to a temporary CSV and uploads it to the bucket
under the `habittracker/` prefix, named `habits-<UTC timestamp>.csv`.

```bash
python -m habittracker backup                      # export + upload
python -m habittracker backup --verify              # re-read the object metadata after upload
python -m habittracker backup --keep-local out.csv  # also keep the uploaded CSV locally
python -m habittracker backups                      # list backups in the bucket, newest first
```

`restore` downloads a backup and rebuilds the local database from it. Because
it replaces everything in the local database, it asks for confirmation unless
you pass `--yes`.

```bash
python -m habittracker restore                          # most recent backup, with a prompt
python -m habittracker restore --yes                    # no prompt
python -m habittracker restore --key habittracker/habits-20240510-131500.csv
python -m habittracker restore --to-csv backup.csv      # download only, leave the database alone
```

To recover onto a new machine, point `--db` at a path that does not exist yet:

```bash
python -m habittracker --db ~/habits.db restore --yes
```

The rebuild happens in a single transaction after the whole CSV has been
validated, so a truncated or corrupt backup leaves the existing database alone.

### Configuring storage credentials

Credentials are read at run time from
`~/.config/test-automation/storage_credentials.txt` — nothing is compiled in,
and nothing is written to the environment. The file is `KEY=value` per line;
blank lines and `#` comments are ignored.

```ini
R2_ACCESS_KEY_ID=your-access-key-id
R2_SECRET_ACCESS_KEY=your-secret-access-key
R2_ENDPOINT=https://<account-id>.r2.cloudflarestorage.com
R2_BUCKET_NAME=your-bucket-name
```

Keep the file readable only by you:

```bash
chmod 600 ~/.config/test-automation/storage_credentials.txt
```

Point at a different file with `--credentials`:

```bash
python -m habittracker backup --credentials ./staging-credentials.txt
```

All four keys are required. If any are missing the command fails and names the
missing keys — the values are never printed, logged, or included in error
messages. Only the bucket name and object keys ever appear in output.

The endpoint is S3-compatible: it is developed against Cloudflare R2, but any
S3-compatible endpoint (including AWS S3 itself) works.

## Database location

By default the database is `~/.local/share/habittracker/habits.db`. Override it
with `--db /path/to/habits.db` or by setting `HABITTRACKER_DB`.

## Tests

```bash
pytest
```

The backup and restore tests replace the boto3 client with an in-memory fake,
so the suite needs no network access and no real credentials. Credential
parsing is exercised against temporary files with dummy values.
