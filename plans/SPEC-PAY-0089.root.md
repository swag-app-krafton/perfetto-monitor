---
spec: SPEC-PAY-0089
spec_blob: 6d6326f072e4b4b9eb2406c2ea0385123d998b27
spec_repo_commit: 3ce4bf43800b454f1a7c31e38fa4cd667f585159
site: {repo: perfetto-monitor, path: ./}
branch: spec/SPEC-PAY-0089
status: draft
approved_by: Amiit-Kkumar
pipeline_version: v0.2.29
---

[SPEC-PAY-0089](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/specs/SPEC-PAY-0089.md) · [INT-PAY-0076](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/intents/INT-PAY-0076.md)

Base images pinned by digest; `trace_processor_shell` for linux-amd64 at the version the `perfetto` package
pins, fetched at build with `ADD --checksum=sha256:…`, nothing fetched at run time; non-root user `swagperf` (10001).

- **Python:** the image runs 3.12; the code stays 3.9-safe, because laptops run 3.9.
- **Pinned additions:** `psycopg[binary]` 3.2.x, `boto3`, `PyJWT[crypto]` 2.x (hosted); `keyring` 25.x (laptop record); `moto[s3]`, `PyYAML` (tests only). Exact versions and hashes are in the lock files (root/T1).

### T1 — Declare the dependencies and lock them
- **Files:** `pyproject.toml`, `requirements-hosted.lock`, `requirements-dev.lock`
- **Change:** runtime, hosted, laptop-record and test dependencies; locks with hashes (`pip-compile --generate-hashes`). Departure: The locks are made with `uv pip compile --generate-hashes` for Python 3.12 on linux x86-64, the image's and the release's, so they are checked for that target; the laptop's Python 3.9 cannot install them.
- **Blocked by:** none
- **Covers:** none
- **Verify:** `uv pip install --dry-run --require-hashes --python-version 3.12 --python-platform x86_64-manylinux_2_28 --target "$(mktemp -d)" -r requirements-hosted.lock`
- **Status:** done
- **Commit:** 55adc99

### T2 — The image
- **Files:** `Dockerfile`, `.dockerignore`
- **Change:** stages: pages (`npm ci`, `vite build --base=/swagperf/`), Flashlight's packages (`npm ci` in `flashlight/`), Python dependencies from the lock, the trace processor with its checksum, then a run stage on `python:3.12-slim` with Node for Flashlight's summary, non-root, `EXPOSE 8787`, `SWAGPERF_MODE=hosted`. `.dockerignore` keeps `traces/`, `history.db`, `apps.local.json`, `sourcemaps/`, `graphify-out/`, `.venv/`, `node_modules/` out. Departure: `.dockerignore` lists what goes in rather than what stays out; the trace processor comes from a stage per architecture, linux/amd64 for the hosted copy and linux/arm64 so the image test runs on an Apple laptop; swagperf runs from `/app` through a `swagperf` launcher rather than being installed.
- **Blocked by:** T1
- **Covers:** AC-21
- **Verify:** `SWAGPERF_TEST_IMAGE=1 .venv/bin/python -m unittest tests.test_image -v`
- **Status:** done
- **Commit:** 365db3b

### T3 — Explain the hosted copy and recording in the README
- **Files:** `README.md`
- **Change:** hosted mode settings; `swagperf config set shared-url`, `login`, `record`; the testers-only rule; running the hosted tests with a local Postgres.
- **Blocked by:** swagperf/T17
- **Covers:** none
- **Verify:** `grep -q "swagperf login" README.md && grep -q "testers' devices" README.md`
- **Status:** done
- **Commit:** 34c91d0

### T4 — Check the branch's files lie in the declared sites
- **Files:** none
- **Change:** none
- **Blocked by:** T1–T3
- **Covers:** none
- **Verify:** `test -z "$(git diff --name-only origin/main...HEAD | grep -v -E '^(swagperf/|frontend/src/|tests/|\.github/workflows/|web/dist/|plans/|[^/]+$)')"`
- **Status:** done
- **Commit:** none; checked at d294873
