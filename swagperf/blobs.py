"""The hosted copy's recorded files: Perfetto traces and Flashlight audit results, kept
by the SHA-256 of their content (SPEC-PAY-0089).

`SWAGPERF_FILES` is a folder (tests, a local run) or `s3://<bucket>/` (uat). The same
content is kept once; the key is its SHA-256, so a duplicate recording is found by its
key alone.
"""
import base64, hashlib, os, re, shutil, tempfile

_SHA = re.compile(r"^[0-9a-f]{64}$")


def _key(sha):
    if not _SHA.match(sha or ""):
        raise ValueError(f"not a SHA-256: {sha!r}")
    return f"{sha[:2]}/{sha}"


def sha_of_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def open_files(target):
    """The file store at `target`: a folder path or an s3:// address."""
    if str(target).startswith("s3://"):
        return _S3(target)
    return _Folder(target)


class _Folder:
    def __init__(self, root):
        self.root = os.path.abspath(root)

    def _path(self, sha):
        return os.path.join(self.root, _key(sha))

    def exists(self, sha):
        return os.path.isfile(self._path(sha))

    def put(self, data):
        sha = hashlib.sha256(data).hexdigest()
        p = self._path(sha)
        if not os.path.isfile(p):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p))
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, p)
        return sha

    def put_file(self, src):
        """Keep the file at `src` (left in place) by its SHA-256, which it returns."""
        sha = sha_of_file(src)
        p = self._path(sha)
        if not os.path.isfile(p):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p))
            os.close(fd)
            shutil.copyfile(src, tmp)
            os.replace(tmp, p)
        return sha

    def fetch(self, sha):
        """A temporary copy of the file, which the caller removes."""
        p = self._path(sha)
        if not os.path.isfile(p):
            raise FileNotFoundError(sha)
        fd, tmp = tempfile.mkstemp(suffix=".bin")
        os.close(fd)
        shutil.copyfile(p, tmp)
        return tmp


class _S3:
    def __init__(self, target):
        import boto3
        rest = target[len("s3://"):]
        self.bucket, _, prefix = rest.partition("/")
        self.prefix = prefix.strip("/")
        self.s3 = boto3.client("s3")

    def _k(self, sha):
        return f"{self.prefix}/{_key(sha)}" if self.prefix else _key(sha)

    def exists(self, sha):
        from botocore.exceptions import ClientError
        try:
            self.s3.head_object(Bucket=self.bucket, Key=self._k(sha))
            return True
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def put(self, data):
        sha = hashlib.sha256(data).hexdigest()
        if not self.exists(sha):
            self.s3.put_object(Bucket=self.bucket, Key=self._k(sha), Body=data,
                               ChecksumSHA256=base64.b64encode(bytes.fromhex(sha)).decode())
        return sha

    def put_file(self, src):
        sha = sha_of_file(src)
        if not self.exists(sha):
            with open(src, "rb") as fh:
                self.s3.put_object(Bucket=self.bucket, Key=self._k(sha), Body=fh,
                                   ChecksumSHA256=base64.b64encode(bytes.fromhex(sha)).decode())
        return sha

    def fetch(self, sha):
        if not self.exists(sha):
            raise FileNotFoundError(sha)
        fd, tmp = tempfile.mkstemp(suffix=".bin")
        os.close(fd)
        self.s3.download_file(self.bucket, self._k(sha), tmp)
        return tmp
