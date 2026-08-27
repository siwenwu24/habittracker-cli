"""Cloud storage for habit backups (S3-compatible, tested against Cloudflare R2).

Credentials are read at run time from a local file and never written to stdout,
logs or error messages. Only the bucket name and object keys are ever printed.
"""

from datetime import datetime, timezone
from pathlib import Path

DEFAULT_CREDENTIALS_PATH = Path.home() / ".config" / "test-automation" / "storage_credentials.txt"
BACKUP_PREFIX = "habittracker/"
REQUIRED_KEYS = (
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
    "R2_ENDPOINT",
    "R2_BUCKET_NAME",
)


class StorageError(Exception):
    """Raised for credential and remote-storage problems."""


def load_credentials(path=None):
    """Parse the ``KEY=value`` credentials file.

    Raises StorageError naming any *missing keys* - never their values.
    """
    creds_path = Path(path).expanduser() if path else DEFAULT_CREDENTIALS_PATH
    if not creds_path.is_file():
        raise StorageError("no credentials file at %s" % creds_path)

    values = {}
    with open(creds_path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip("'\"")

    missing = [key for key in REQUIRED_KEYS if not values.get(key)]
    if missing:
        raise StorageError(
            "credentials file %s is missing or has empty: %s"
            % (creds_path, ", ".join(missing))
        )
    return {key: values[key] for key in REQUIRED_KEYS}


def backup_key(now=None):
    """Object key for a new backup, e.g. habittracker/habits-20240510-131500.csv."""
    now = now or datetime.now(timezone.utc)
    return "%shabits-%s.csv" % (BACKUP_PREFIX, now.strftime("%Y%m%d-%H%M%S"))


def _build_client(credentials):
    # Imported lazily so the rest of the CLI works without boto3 installed.
    try:
        import boto3
        from botocore.config import Config
    except ImportError:  # pragma: no cover - depends on the environment
        raise StorageError(
            "boto3 is required for backup and restore: pip install boto3"
        )

    return boto3.client(
        "s3",
        endpoint_url=credentials["R2_ENDPOINT"],
        aws_access_key_id=credentials["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=credentials["R2_SECRET_ACCESS_KEY"],
        region_name="auto",
        config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
    )


class BackupStore:
    """Thin wrapper over the S3 API with the few calls this project needs."""

    def __init__(self, credentials, client=None):
        self.bucket = credentials["R2_BUCKET_NAME"]
        self._client = client if client is not None else _build_client(credentials)

    @classmethod
    def from_file(cls, path=None, client=None):
        return cls(load_credentials(path), client=client)

    def upload(self, local_path, key):
        """Upload a local file and return its key."""
        local_path = Path(local_path)
        if not local_path.is_file():
            raise StorageError("nothing to upload at %s" % local_path)
        with self._call("upload"):
            self._client.upload_file(str(local_path), self.bucket, key)
        return key

    def download(self, key, local_path):
        """Download an object to ``local_path`` and return that path."""
        local_path = Path(local_path)
        if local_path.parent and str(local_path.parent):
            local_path.parent.mkdir(parents=True, exist_ok=True)
        with self._call("download"):
            self._client.download_file(self.bucket, key, str(local_path))
        return local_path

    def list_backups(self):
        """Backups in the bucket, newest first."""
        with self._call("list"):
            paginator = self._client.get_paginator("list_objects_v2")
            pages = paginator.paginate(Bucket=self.bucket, Prefix=BACKUP_PREFIX)
            objects = []
            for page in pages:
                for item in page.get("Contents", []) or []:
                    if item["Key"].endswith(".csv"):
                        objects.append(
                            {
                                "key": item["Key"],
                                "size": item.get("Size"),
                                "last_modified": item.get("LastModified"),
                            }
                        )
        # Keys are timestamped, so sorting by key matches sorting by time even
        # if a server omits LastModified.
        objects.sort(key=lambda item: item["key"], reverse=True)
        return objects

    def latest_backup(self):
        """The newest backup key, or None when the bucket has none."""
        backups = self.list_backups()
        return backups[0]["key"] if backups else None

    def head(self, key):
        """Object metadata: size, last modified, etag."""
        with self._call("metadata lookup"):
            response = self._client.head_object(Bucket=self.bucket, Key=key)
        return {
            "key": key,
            "size": response.get("ContentLength"),
            "last_modified": response.get("LastModified"),
            "etag": (response.get("ETag") or "").strip('"'),
        }

    def _call(self, what):
        return _RemoteCall(what)


class _RemoteCall:
    """Turn botocore exceptions into StorageError without echoing credentials."""

    def __init__(self, what):
        self.what = what

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc is None:
            return False
        try:
            from botocore.exceptions import BotoCoreError, ClientError
        except ImportError:  # pragma: no cover
            return False

        if isinstance(exc, ClientError):
            error = exc.response.get("Error", {})
            raise StorageError(
                "%s failed: %s (%s)"
                % (self.what, error.get("Code", "unknown"), error.get("Message", ""))
            )
        if isinstance(exc, BotoCoreError):
            raise StorageError("%s failed: %s" % (self.what, type(exc).__name__))
        return False
