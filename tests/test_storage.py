from datetime import datetime, timezone

import pytest

from habittracker import storage
from habittracker.storage import BackupStore, StorageError
from tests.fakes import CREDENTIALS, FakeClientError

SECRET = "s3cret-value-should-never-be-printed"


def write_credentials(tmp_path, body):
    path = tmp_path / "storage_credentials.txt"
    path.write_text(body, encoding="utf-8")
    return path


def test_load_credentials_reads_key_values(tmp_path):
    path = write_credentials(
        tmp_path,
        "R2_ACCESS_KEY_ID=abc123\n"
        "R2_SECRET_ACCESS_KEY=%s\n"
        "R2_ENDPOINT=https://accountid.r2.cloudflarestorage.com\n"
        "R2_BUCKET_NAME=habits\n" % SECRET,
    )

    creds = storage.load_credentials(path)

    assert creds["R2_ACCESS_KEY_ID"] == "abc123"
    assert creds["R2_SECRET_ACCESS_KEY"] == SECRET
    assert creds["R2_BUCKET_NAME"] == "habits"


def test_load_credentials_ignores_comments_blank_lines_and_quotes(tmp_path):
    path = write_credentials(
        tmp_path,
        "# storage config\n"
        "\n"
        'R2_ACCESS_KEY_ID="abc123"\n'
        "R2_SECRET_ACCESS_KEY='shh'\n"
        "R2_ENDPOINT=https://example.com  \n"
        "R2_BUCKET_NAME=habits\n"
        "NOT_A_PAIR\n",
    )

    creds = storage.load_credentials(path)

    assert creds["R2_ACCESS_KEY_ID"] == "abc123"
    assert creds["R2_SECRET_ACCESS_KEY"] == "shh"
    assert creds["R2_ENDPOINT"] == "https://example.com"
    assert set(creds) == set(storage.REQUIRED_KEYS)


def test_load_credentials_reports_missing_keys_by_name_only(tmp_path):
    path = write_credentials(
        tmp_path,
        "R2_ACCESS_KEY_ID=abc123\nR2_SECRET_ACCESS_KEY=%s\n" % SECRET,
    )

    with pytest.raises(StorageError) as excinfo:
        storage.load_credentials(path)

    message = str(excinfo.value)
    assert "R2_ENDPOINT" in message and "R2_BUCKET_NAME" in message
    assert SECRET not in message
    assert "abc123" not in message


def test_load_credentials_treats_an_empty_value_as_missing(tmp_path):
    path = write_credentials(
        tmp_path,
        "R2_ACCESS_KEY_ID=\n"
        "R2_SECRET_ACCESS_KEY=x\n"
        "R2_ENDPOINT=https://example.com\n"
        "R2_BUCKET_NAME=habits\n",
    )

    with pytest.raises(StorageError) as excinfo:
        storage.load_credentials(path)
    assert "R2_ACCESS_KEY_ID" in str(excinfo.value)


def test_load_credentials_missing_file(tmp_path):
    with pytest.raises(StorageError) as excinfo:
        storage.load_credentials(tmp_path / "nope.txt")
    assert "no credentials file" in str(excinfo.value)


def test_backup_key_is_timestamped_under_the_prefix():
    key = storage.backup_key(datetime(2024, 5, 10, 13, 15, 0, tzinfo=timezone.utc))
    assert key == "habittracker/habits-20240510-131500.csv"


def test_backup_keys_sort_chronologically():
    early = storage.backup_key(datetime(2024, 5, 10, 1, 0, 0, tzinfo=timezone.utc))
    late = storage.backup_key(datetime(2024, 5, 10, 2, 0, 0, tzinfo=timezone.utc))
    assert early < late


def test_upload_sends_the_file_contents(store, fake_client, tmp_path):
    local = tmp_path / "habits.csv"
    local.write_text("habit,created_at,done_on\n", encoding="utf-8")

    key = store.upload(local, "habittracker/habits-20240510-131500.csv")

    assert key == "habittracker/habits-20240510-131500.csv"
    assert fake_client.objects[("test-bucket", key)]["body"] == local.read_bytes()


def test_upload_rejects_a_missing_local_file(store, tmp_path):
    with pytest.raises(StorageError) as excinfo:
        store.upload(tmp_path / "gone.csv", "habittracker/habits.csv")
    assert "nothing to upload" in str(excinfo.value)


def test_download_writes_the_object_to_disk(store, fake_client, tmp_path):
    fake_client.put("test-bucket", "habittracker/habits-1.csv", "hello")
    target = tmp_path / "nested" / "out.csv"

    store.download("habittracker/habits-1.csv", target)

    assert target.read_text(encoding="utf-8") == "hello"


def test_download_of_a_missing_key_raises_storage_error(store, tmp_path):
    with pytest.raises(StorageError):
        store.download("habittracker/nope.csv", tmp_path / "out.csv")


def test_list_backups_is_newest_first_and_skips_other_files(store, fake_client):
    fake_client.put("test-bucket", "habittracker/habits-20240101-000000.csv", "a")
    fake_client.put("test-bucket", "habittracker/habits-20240301-000000.csv", "bb")
    fake_client.put("test-bucket", "habittracker/notes.txt", "ignored")
    fake_client.put("test-bucket", "other/habits-20250101-000000.csv", "wrong prefix")

    keys = [item["key"] for item in store.list_backups()]

    assert keys == [
        "habittracker/habits-20240301-000000.csv",
        "habittracker/habits-20240101-000000.csv",
    ]
    assert store.list_backups()[0]["size"] == 2


def test_latest_backup_picks_the_newest_key(store, fake_client):
    for stamp in ["20240101-000000", "20240301-000000", "20240201-000000"]:
        fake_client.put("test-bucket", "habittracker/habits-%s.csv" % stamp, "x")

    assert store.latest_backup() == "habittracker/habits-20240301-000000.csv"


def test_latest_backup_is_none_when_the_bucket_is_empty(store):
    assert store.latest_backup() is None


def test_head_returns_metadata(store, fake_client):
    fake_client.put("test-bucket", "habittracker/habits-1.csv", "12345")

    meta = store.head("habittracker/habits-1.csv")

    assert meta["size"] == 5
    assert meta["etag"] == "deadbeef"
    assert meta["last_modified"] is not None


def test_client_errors_become_storage_errors_without_leaking_credentials(
    store, fake_client, tmp_path
):
    fake_client.fail_with = FakeClientError("AccessDenied", "no")
    local = tmp_path / "habits.csv"
    local.write_text("habit,created_at,done_on\n", encoding="utf-8")

    with pytest.raises(StorageError) as excinfo:
        store.upload(local, "habittracker/habits.csv")

    message = str(excinfo.value)
    assert "AccessDenied" in message
    assert CREDENTIALS["R2_SECRET_ACCESS_KEY"] not in message


def test_from_file_builds_a_store_without_touching_the_network(tmp_path, fake_client):
    path = write_credentials(
        tmp_path,
        "R2_ACCESS_KEY_ID=abc\n"
        "R2_SECRET_ACCESS_KEY=%s\n"
        "R2_ENDPOINT=https://example.com\n"
        "R2_BUCKET_NAME=habits\n" % SECRET,
    )

    store = BackupStore.from_file(path, client=fake_client)

    assert store.bucket == "habits"
