"""An in-memory stand-in for the S3 client, so tests never touch the network."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from botocore.exceptions import ClientError


class FakeClientError(ClientError):
    """A real botocore ClientError, so the storage layer handles it for real."""

    def __init__(self, code="NoSuchKey", message="not found"):
        super().__init__({"Error": {"Code": code, "Message": message}}, "FakeOp")


class FakeS3Client:
    """Stores objects in a dict keyed by (bucket, key)."""

    def __init__(self, clock_start=None):
        self.objects = {}
        self.uploads = []
        self.downloads = []
        self.fail_with = None
        self._now = clock_start or datetime(2024, 5, 10, 12, 0, tzinfo=timezone.utc)

    def _tick(self):
        self._now += timedelta(minutes=1)
        return self._now

    def _maybe_fail(self):
        if self.fail_with is not None:
            raise self.fail_with

    def put(self, bucket, key, body, when=None):
        self.objects[(bucket, key)] = {
            "body": body if isinstance(body, bytes) else body.encode("utf-8"),
            "last_modified": when or self._tick(),
        }

    # --- the subset of the boto3 S3 client interface we use -----------------

    def upload_file(self, filename, bucket, key):
        self._maybe_fail()
        body = Path(filename).read_bytes()
        self.put(bucket, key, body)
        self.uploads.append((filename, bucket, key))

    def download_file(self, bucket, key, filename):
        self._maybe_fail()
        item = self.objects.get((bucket, key))
        if item is None:
            raise FakeClientError("NoSuchKey", "key does not exist")
        Path(filename).write_bytes(item["body"])
        self.downloads.append((bucket, key, filename))

    def head_object(self, Bucket, Key):
        self._maybe_fail()
        item = self.objects.get((Bucket, Key))
        if item is None:
            raise FakeClientError("404", "not found")
        return {
            "ContentLength": len(item["body"]),
            "LastModified": item["last_modified"],
            "ETag": '"deadbeef"',
        }

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        return _FakePaginator(self)


class _FakePaginator:
    def __init__(self, client):
        self.client = client

    def paginate(self, Bucket, Prefix=""):
        self.client._maybe_fail()
        contents = [
            {
                "Key": key,
                "Size": len(item["body"]),
                "LastModified": item["last_modified"],
            }
            for (bucket, key), item in sorted(self.client.objects.items())
            if bucket == Bucket and key.startswith(Prefix)
        ]
        # Return two pages to exercise the pagination loop.
        midpoint = len(contents) // 2
        return [{"Contents": contents[:midpoint]}, {"Contents": contents[midpoint:]}]


CREDENTIALS = {
    "R2_ACCESS_KEY_ID": "fake-key-id",
    "R2_SECRET_ACCESS_KEY": "fake-secret",
    "R2_ENDPOINT": "https://example.invalid",
    "R2_BUCKET_NAME": "test-bucket",
}
