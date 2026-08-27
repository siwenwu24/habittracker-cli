"""End-to-end tests for the backup, backups and restore commands.

Only the construction of the boto3 client is replaced: credentials are parsed
from a real (fake-valued) file and the BackupStore code runs unmodified.
"""

import pytest

from habittracker import cli, core, db, storage
from tests.fakes import FakeS3Client

SECRET = "s3cret-value-should-never-be-printed"

CREDENTIALS_FILE = (
    "R2_ACCESS_KEY_ID=fake-access-key\n"
    "R2_SECRET_ACCESS_KEY=%s\n"
    "R2_ENDPOINT=https://accountid.r2.cloudflarestorage.com\n"
    "R2_BUCKET_NAME=test-bucket\n" % SECRET
)


@pytest.fixture
def creds_path(tmp_path):
    path = tmp_path / "storage_credentials.txt"
    path.write_text(CREDENTIALS_FILE, encoding="utf-8")
    return path


@pytest.fixture
def cloud(monkeypatch):
    """Stub out only the boto3 client factory."""
    client = FakeS3Client()
    monkeypatch.setattr(storage, "_build_client", lambda credentials: client)
    return client


def run(db_path, creds_path, *argv):
    args = ["--db", str(db_path), argv[0], "--credentials", str(creds_path)]
    return cli.main(args + list(argv[1:]))


def stored_keys(client):
    return sorted(key for _, key in client.objects)


# --- backup -----------------------------------------------------------------


def test_backup_uploads_the_history(seeded_db, creds_path, cloud, capsys):
    assert run(seeded_db, creds_path, "backup") == 0

    keys = stored_keys(cloud)
    assert len(keys) == 1
    assert keys[0].startswith("habittracker/habits-")
    assert keys[0].endswith(".csv")

    body = cloud.objects[("test-bucket", keys[0])]["body"].decode("utf-8")
    lines = body.splitlines()
    assert lines[0] == "habit,created_at,done_on"
    assert [line.split(",")[2] for line in lines[1:]] == ["2024-01-01", "2024-01-02", ""]

    out = capsys.readouterr().out
    assert "uploaded 3 row(s) to test-bucket/%s" % keys[0] in out


def test_backup_never_prints_credentials(seeded_db, creds_path, cloud, capsys):
    assert run(seeded_db, creds_path, "backup", "--verify") == 0

    captured = capsys.readouterr()
    combined = captured.out + captured.err
    assert SECRET not in combined
    assert "fake-access-key" not in combined
    assert "r2.cloudflarestorage.com" not in combined


def test_backup_cleans_up_its_temporary_csv(seeded_db, creds_path, cloud):
    assert run(seeded_db, creds_path, "backup") == 0

    uploaded_path = cloud.uploads[0][0]
    import os

    assert not os.path.exists(uploaded_path)


def test_backup_keep_local_writes_a_copy(seeded_db, creds_path, cloud, tmp_path, capsys):
    copy = tmp_path / "kept.csv"

    assert run(seeded_db, creds_path, "backup", "--keep-local", str(copy)) == 0

    key = stored_keys(cloud)[0]
    assert copy.read_bytes() == cloud.objects[("test-bucket", key)]["body"]
    assert str(copy) in capsys.readouterr().out


def test_backup_verify_reads_the_metadata_back(seeded_db, creds_path, cloud, capsys):
    assert run(seeded_db, creds_path, "backup", "--verify") == 0

    out = capsys.readouterr().out
    assert "verified:" in out
    assert "bytes" in out
    assert "etag: deadbeef" in out


def test_backup_reports_an_upload_failure(seeded_db, creds_path, cloud, capsys):
    from tests.fakes import FakeClientError

    cloud.fail_with = FakeClientError("AccessDenied", "denied")

    assert run(seeded_db, creds_path, "backup") == 1

    err = capsys.readouterr().err
    assert "AccessDenied" in err
    assert SECRET not in err


def test_backup_with_a_bad_credentials_file(seeded_db, tmp_path, cloud, capsys):
    path = tmp_path / "creds.txt"
    path.write_text("R2_ACCESS_KEY_ID=only-this-one\n", encoding="utf-8")

    assert run(seeded_db, path, "backup") == 1

    err = capsys.readouterr().err
    assert "R2_BUCKET_NAME" in err
    assert "only-this-one" not in err


def test_backup_with_a_missing_credentials_file(seeded_db, tmp_path, cloud, capsys):
    assert run(seeded_db, tmp_path / "nope.txt", "backup") == 1
    assert "no credentials file" in capsys.readouterr().err


# --- backups (listing) ------------------------------------------------------


def test_backups_lists_newest_first(seeded_db, creds_path, cloud, capsys):
    for stamp in ["20240101-000000", "20240301-000000"]:
        cloud.put("test-bucket", "habittracker/habits-%s.csv" % stamp, "x")

    assert run(seeded_db, creds_path, "backups") == 0

    lines = [line for line in capsys.readouterr().out.splitlines() if "habits-" in line]
    assert "20240301" in lines[0]
    assert "20240101" in lines[1]


def test_backups_when_the_bucket_is_empty(seeded_db, creds_path, cloud, capsys):
    assert run(seeded_db, creds_path, "backups") == 0
    assert "no backups" in capsys.readouterr().out


# --- restore ----------------------------------------------------------------


def test_backup_then_restore_on_a_fresh_database(
    seeded_db, creds_path, cloud, tmp_path, capsys
):
    assert run(seeded_db, creds_path, "backup") == 0
    capsys.readouterr()

    fresh = tmp_path / "new-machine.db"
    assert run(fresh, creds_path, "restore", "--yes") == 0

    conn = db.connect(fresh)
    try:
        assert [row["name"] for row in core.list_habits(conn)] == ["read", "unused"]
        assert [day.isoformat() for day in core.completions(conn, "read")] == [
            "2024-01-01",
            "2024-01-02",
        ]
        assert core.completions(conn, "unused") == []
        assert core.longest_streak(conn, "read") == 2
    finally:
        conn.close()

    assert "restored 2 habit(s) and 2 completion(s)" in capsys.readouterr().out


def test_restore_picks_the_most_recent_backup(seeded_db, creds_path, cloud, capsys):
    cloud.put(
        "test-bucket",
        "habittracker/habits-20240101-000000.csv",
        "habit,created_at,done_on\nold,2024-01-01,2024-01-01\n",
    )
    cloud.put(
        "test-bucket",
        "habittracker/habits-20240301-000000.csv",
        "habit,created_at,done_on\nnew,2024-03-01,2024-03-01\n",
    )

    assert run(seeded_db, creds_path, "restore", "--yes") == 0

    conn = db.connect(seeded_db)
    try:
        assert [row["name"] for row in core.list_habits(conn)] == ["new"]
    finally:
        conn.close()
    assert "habits-20240301-000000.csv" in capsys.readouterr().out


def test_restore_can_target_a_specific_key(seeded_db, creds_path, cloud):
    cloud.put(
        "test-bucket",
        "habittracker/habits-20240101-000000.csv",
        "habit,created_at,done_on\nold,2024-01-01,2024-01-01\n",
    )
    cloud.put(
        "test-bucket",
        "habittracker/habits-20240301-000000.csv",
        "habit,created_at,done_on\nnew,2024-03-01,2024-03-01\n",
    )

    assert (
        run(
            seeded_db,
            creds_path,
            "restore",
            "--yes",
            "--key",
            "habittracker/habits-20240101-000000.csv",
        )
        == 0
    )

    conn = db.connect(seeded_db)
    try:
        assert [row["name"] for row in core.list_habits(conn)] == ["old"]
    finally:
        conn.close()


def test_restore_without_any_backups(seeded_db, creds_path, cloud, capsys):
    assert run(seeded_db, creds_path, "restore", "--yes") == 1
    assert "no backups found" in capsys.readouterr().err


def test_restore_to_csv_leaves_the_database_alone(
    seeded_db, creds_path, cloud, tmp_path, capsys
):
    cloud.put(
        "test-bucket",
        "habittracker/habits-20240301-000000.csv",
        "habit,created_at,done_on\nnew,2024-03-01,2024-03-01\n",
    )
    target = tmp_path / "downloaded.csv"

    assert run(seeded_db, creds_path, "restore", "--to-csv", str(target)) == 0

    assert "new,2024-03-01,2024-03-01" in target.read_text(encoding="utf-8")
    conn = db.connect(seeded_db)
    try:
        assert [row["name"] for row in core.list_habits(conn)] == ["read", "unused"]
    finally:
        conn.close()
    assert str(target) in capsys.readouterr().out


def test_restore_needs_confirmation_when_not_a_terminal(
    seeded_db, creds_path, cloud, capsys
):
    cloud.put(
        "test-bucket",
        "habittracker/habits-20240301-000000.csv",
        "habit,created_at,done_on\nnew,2024-03-01,2024-03-01\n",
    )

    assert run(seeded_db, creds_path, "restore") == 1

    captured = capsys.readouterr()
    assert "re-run with --yes" in captured.err
    assert "restore cancelled" in captured.out

    conn = db.connect(seeded_db)
    try:
        assert [row["name"] for row in core.list_habits(conn)] == ["read", "unused"]
    finally:
        conn.close()


def test_restore_rejects_a_corrupt_backup(seeded_db, creds_path, cloud, capsys):
    cloud.put(
        "test-bucket",
        "habittracker/habits-20240301-000000.csv",
        "habit,created_at\nbroken,2024-03-01\n",
    )

    assert run(seeded_db, creds_path, "restore", "--yes") == 1
    assert "done_on" in capsys.readouterr().err

    conn = db.connect(seeded_db)
    try:
        assert [row["name"] for row in core.list_habits(conn)] == ["read", "unused"]
    finally:
        conn.close()
