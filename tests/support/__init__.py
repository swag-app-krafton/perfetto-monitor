"""Shared test support for the hosted copy (SPEC-PAY-0089).

Hosted tests run against a real Postgres named by `SWAGPERF_TEST_PG_URL`, such as
`postgresql://localhost:55432/swagperf_test`. When it is unset they skip on a laptop
and fail under CI (`CI` set), so a pipeline can never pass without them.
"""
import os, sys, unittest, uuid
from urllib.parse import quote

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def pg_url():
    """The test Postgres's address. Skips the calling test without one, and fails
    instead under CI."""
    url = os.environ.get("SWAGPERF_TEST_PG_URL")
    if url:
        return url
    if os.environ.get("CI"):
        raise AssertionError("SWAGPERF_TEST_PG_URL is not set; hosted tests cannot run under CI without it")
    raise unittest.SkipTest("SWAGPERF_TEST_PG_URL is not set")


class PgSchema:
    """A fresh, empty schema in the test Postgres, dropped on `drop()`. `url` points
    a store at it, so each test class starts from no tables."""

    def __init__(self):
        import psycopg
        self._base = pg_url()
        self.name = "t_" + uuid.uuid4().hex[:12]
        with psycopg.connect(self._base, autocommit=True) as c:
            c.execute(f"create schema {self.name}")
        sep = "&" if "?" in self._base else "?"
        self.url = f"{self._base}{sep}options={quote('-csearch_path=' + self.name)}"

    def drop(self):
        import psycopg
        with psycopg.connect(self._base, autocommit=True) as c:
            c.execute(f"drop schema if exists {self.name} cascade")
