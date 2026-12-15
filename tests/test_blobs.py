"""Recorded files kept by their SHA-256, in a folder or an S3 bucket (SPEC-PAY-0089)."""
import hashlib, os, tempfile, unittest

from tests import support  # noqa: F401  (puts the repo on the path)
from swagperf import blobs


class FilesContract:

    def test_put_exists_fetch(self):
        data = b"perfetto trace bytes" * 100
        sha = hashlib.sha256(data).hexdigest()
        self.assertFalse(self.files.exists(sha))
        self.assertEqual(self.files.put(data), sha)
        self.assertTrue(self.files.exists(sha))
        path = self.files.fetch(sha)
        try:
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), data)
        finally:
            os.remove(path)

    def test_put_a_file_from_disk(self):
        data = os.urandom(3 * 1024 * 1024 + 7)
        fd, src = tempfile.mkstemp()
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        sha = self.files.put_file(src)
        self.assertEqual(sha, hashlib.sha256(data).hexdigest())
        self.assertTrue(os.path.exists(src))  # the caller's file is left alone
        path = self.files.fetch(sha)
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), data)
        os.remove(path); os.remove(src)

    def test_put_twice_keeps_one(self):
        self.assertEqual(self.files.put(b"x"), self.files.put(b"x"))

    def test_a_missing_file_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            self.files.fetch("0" * 64)

    def test_a_key_that_is_not_a_sha256_is_refused(self):
        with self.assertRaises(ValueError):
            self.files.exists("../../etc/passwd")


class TestFolder(FilesContract, unittest.TestCase):
    def setUp(self):
        self.files = blobs.open_files(tempfile.mkdtemp())


class TestS3(FilesContract, unittest.TestCase):
    def setUp(self):
        from moto import mock_aws
        os.environ.setdefault("AWS_DEFAULT_REGION", "ap-south-1")
        for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
            os.environ.setdefault(k, "testing")
        self.mock = mock_aws()
        self.mock.start()
        self.addCleanup(self.mock.stop)
        import boto3
        boto3.client("s3", region_name="ap-south-1").create_bucket(
            Bucket="uat-11-swagperf-traces-test", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        self.files = blobs.open_files("s3://uat-11-swagperf-traces-test/")


if __name__ == "__main__":
    unittest.main()
