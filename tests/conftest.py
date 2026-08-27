import pytest

from habittracker import core, db


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "test.db")
    yield connection
    connection.close()


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "habits.db"


@pytest.fixture
def seeded_db(db_path):
    """A database on disk with two habits, one of them never completed."""
    connection = db.connect(db_path)
    core.add_habit(connection, "read")
    core.add_habit(connection, "unused")
    core.mark_done(connection, "read", "2024-01-01")
    core.mark_done(connection, "read", "2024-01-02")
    connection.close()
    return db_path


@pytest.fixture
def fake_client():
    from tests.fakes import FakeS3Client

    return FakeS3Client()


@pytest.fixture
def store(fake_client):
    from habittracker.storage import BackupStore
    from tests.fakes import CREDENTIALS

    return BackupStore(CREDENTIALS, client=fake_client)
