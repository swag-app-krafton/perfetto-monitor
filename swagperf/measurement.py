"""The measurement version (SPEC-PAY-0089): which code measured a run.

It is computed, never bumped by hand: the SHA-256 over every file that turns a Perfetto
trace or a Flashlight audit's results into metrics and a rules verdict, and over the app
catalogue they read. When a release changes any of them, the hosted copy measures its
stored runs again, so old and new runs compare like for like.
"""
import hashlib, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Paths from the repository's root, in a fixed order.
MEASURING_FILES = (
    "swagperf/extract.py", "swagperf/derive.py", "swagperf/stability.py", "swagperf/screens.py",
    "swagperf/convert_ios.py", "swagperf/budgets.py", "swagperf/catalogue.py", "swagperf/apps.json",
    "swagperf/analyst.py", "flashlight/summary.js",
)


def version(root=ROOT, files=MEASURING_FILES):
    """The first 16 hex digits of the SHA-256 over each file's path and content."""
    h = hashlib.sha256()
    for rel in files:
        h.update(rel.encode() + b"\0")
        with open(os.path.join(root, rel), "rb") as fh:
            h.update(fh.read())
        h.update(b"\0")
    return h.hexdigest()[:16]
