---
spec: SPEC-PAY-0089
spec_blob: 6d6326f072e4b4b9eb2406c2ea0385123d998b27
spec_repo_commit: 3ce4bf43800b454f1a7c31e38fa4cd667f585159
site: {repo: perfetto-monitor, path: tests/}
branch: spec/SPEC-PAY-0089
status: draft
approved_by: Amiit-Kkumar
pipeline_version: v0.2.29
---

[SPEC-PAY-0089](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/specs/SPEC-PAY-0089.md) · [INT-PAY-0076](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/intents/INT-PAY-0076.md)

Each test that proves a criterion names it as `SPEC-PAY-0089/AC-n` in its docstring. Hosted tests skip
without `SWAGPERF_TEST_PG_URL`, and fail without it when `CI` is set. `tests/test_server_security.py` is not edited.

- **Mode:** `SWAGPERF_MODE=hosted|laptop`, default `laptop`; every hosted setting is read in `swagperf/settings.py`.
- **Test seams:** (H) `server.H` in hosted mode on an ephemeral port, against a real Postgres and a stand-in identity provider (RSA key, JWKS, token minting) in `tests/support/`; (C) the CLI against (H); (I) the built image and `release.yml`. A test that proves a criterion names it as `SPEC-PAY-0089/AC-n` in its docstring.
- **Recording wire format:** `POST /swagperf/api/record`; body = the raw file (Perfetto trace or Flashlight results); header `X-Swagperf-Facts` = base64 JSON `{kind: run|audit, app_pkg, path_kind, device, build, size, stress?}`; `Authorization: Bearer <ID token>`; `X-Swagperf: 1`. Answers 202 `{id, state, duplicate_of?, excluded?}`.
- **Pinned additions:** `psycopg[binary]` 3.2.x, `boto3`, `PyJWT[crypto]` 2.x (hosted); `keyring` 25.x (laptop record); `moto[s3]`, `PyYAML` (tests only). Exact versions and hashes are in the lock files (root/T1).
- **Verdict:** the hosted copy records the rules verdict (`analyst.heuristic`) for every run, never a model verdict (SPEC-PAY-0089.defects.md, D1).
- **Local Postgres for every Verify:** `pg_ctl -D ~/.local/share/swagperf-pg -o "-p 55432" start`, database `swagperf_test`, `PG=postgresql://localhost:55432/swagperf_test`. Hosted tests skip when `SWAGPERF_TEST_PG_URL` is unset, and fail instead when `CI` is set.

### T1 — Harness: the hosted copy on a port, a stand-in identity provider, a test database
- **Files:** `tests/support/__init__.py`, `tests/support/hosted.py`, `tests/support/idp.py`
- **Change:** (`__init__.py` holds the test-database helpers) start `server.H` in hosted mode against `SWAGPERF_TEST_PG_URL` (a fresh schema per test class) and a temp files folder; mint ID tokens (right, expired, other issuer, other client) from a local RSA key and serve its JWKS.
- **Blocked by:** swagperf/T1
- **Covers:** none
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.support.hosted -v`
- **Status:** done
- **Commit:** 8107b07

### T2 — Storage tests run against both stores
- **Files:** `tests/test_store_backends.py`
- **Change:** one suite (record, baseline, benchmark, compare, sizes, audits) run on SQLite and on Postgres; each store brings the pre-0089 schema up to date at connect. Departure: the pre-0089 schema is written inline in the test, so there is no fixture file.
- **Blocked by:** swagperf/T1
- **Covers:** AC-15
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_store_backends -v` (fails until swagperf/T2)
- **Status:** done
- **Commit:** 8e0df98

### T3 — Prefix, health and host
- **Files:** `tests/test_hosted_prefix.py`
- **Change:** pages, assets and API under `/swagperf` only; health 200 without sign-in, not 200 with the database stopped; a foreign host refused; laptop T-001 tests run untouched. Departure: From code review: the health check is tested at the task's own address, and the host rule on every other route (D6).
- **Blocked by:** T1
- **Covers:** AC-1, AC-2, AC-6
- **Verify:** `git diff --exit-code origin/main -- tests/test_server_security.py && SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_prefix tests.test_server_security -v`
- **Status:** done
- **Commit:** 8107b07

### T4 — No capture in the hosted copy
- **Files:** `tests/test_hosted_modes.py`
- **Change:** each device, capture, stress, manual, audit-start and job route answers 404 in hosted mode.
- **Blocked by:** T1
- **Covers:** AC-5
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_modes -v`
- **Status:** done
- **Commit:** 8107b07

### T5 — Sign-in
- **Files:** `tests/test_hosted_signin.py`
- **Change:** page redirect and return; API 401 for none, expired, other issuer, other client; a person in no group may view, record, exclude, restore and pin. Departure: Recording, excluding and restoring by a person in no group are tested in `tests/test_hosted_exclude.py` (T12), which records runs first.
- **Blocked by:** T1
- **Covers:** AC-3, AC-4
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_signin -v`
- **Status:** done
- **Commit:** 8107b07, 987269c

### T6 — Files store contract, local and S3
- **Files:** `tests/test_blobs.py`
- **Change:** put, exists and fetch by SHA-256 on a folder and on an S3 bucket faked by `moto`.
- **Blocked by:** none
- **Covers:** none
- **Verify:** `.venv/bin/python -m unittest tests.test_blobs -v`
- **Status:** done
- **Commit:** 3389cea

### T7 — Recording measures like the laptop (three kinds of Perfetto trace)
- **Files:** `tests/test_hosted_record.py`, `tests/support/hosted.py`
- **Change:** an instrumented app's synthetic trace, another app's (`synth_android`) and a converted Simulator trace each give the same metrics and rules verdict as `extract_any` + `heuristic` on the laptop; 202 then processing then measured; the Simulator run has no North Star targets, at most warn, cannot be pinned; recorder and time kept. Departure: The Simulator trace is the synthetic one from `swagperf/synth_ios.py`, so no fixture file was added.
- **Blocked by:** T1
- **Covers:** AC-7, AC-10
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_record -v`
- **Status:** done
- **Commit:** 851a09a

### T8 — A Flashlight audit summarises like the laptop
- **Files:** `tests/test_hosted_audit.py`
- **Change:** `flashlight/fixtures/results.json` recorded gives `tests/fixtures/flashlight_summary.json`'s summary and score; an unfinished audit is refused.
- **Blocked by:** T1
- **Covers:** AC-8
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_audit -v`
- **Status:** done
- **Commit:** 851a09a

### T9 — Refusals and duplicates
- **Files:** `tests/test_hosted_refusals.py`
- **Change:** a trace without the target app's slices is refused with its reason and nothing is stored (no row, no file); the same file twice is one run, the answer names it, and an excluded first run stays excluded.
- **Blocked by:** T1
- **Covers:** AC-9, AC-11
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_refusals -v`
- **Status:** done
- **Commit:** 851a09a

### T10 — The queue
- **Files:** `tests/test_hosted_queue.py`
- **Change:** with one worker, the second run stays processing until the first is done; arrival order; a failing run shows its reason; a restart resumes.
- **Blocked by:** T1
- **Covers:** AC-12
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_queue -v`
- **Status:** done
- **Commit:** 851a09a

### T11 — A stress test recorded
- **Files:** `tests/test_hosted_stress.py`
- **Change:** N session uploads make one stress record with N measured runs.
- **Blocked by:** T1
- **Covers:** AC-17
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_stress -v`
- **Status:** done
- **Commit:** 851a09a

### T12 — Exclude and restore
- **Files:** `tests/test_hosted_exclude.py`
- **Change:** reason required; out of baselines, trend and the default list; cannot be pinned; the pinned benchmark cannot be excluded; details show who, when, why; restore brings it back.
- **Blocked by:** T1
- **Covers:** AC-13
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_exclude -v`
- **Status:** done
- **Commit:** 987269c

### T13 — Re-measure on a new measurement version
- **Files:** `tests/test_hosted_remeasure.py`, `tests/test_measurement_version.py`
- **Change:** the version changes when a measuring file changes; a start with another version re-queues every stored run and audit; each run reports its version.
- **Blocked by:** T1
- **Covers:** AC-14
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_remeasure tests.test_measurement_version -v`
- **Status:** done
- **Commit:** 536844b, 52314df

### T14 — No model calls
- **Files:** `tests/test_hosted_no_model.py`
- **Change:** asking for a summary or Copilot answer makes no outbound request (socket blocked) and reads no `ANTHROPIC_API_KEY`.
- **Blocked by:** T1
- **Covers:** AC-16
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_no_model -v`
- **Status:** done
- **Commit:** 74dbdc5

### T15 — `swagperf login`
- **Files:** `tests/test_cli_login.py`, `tests/support/keychain.py`, `tests/support/hosted.py`
- **Change:** login through the stand-in provider stores tokens in an in-memory keyring; no token in any file under a temp HOME; without sign-in, record says so and sends nothing. Departure: "Without sign-in, record says so and sends nothing" is tested in `tests/test_cli_record.py` (T16).
- **Blocked by:** T1
- **Covers:** AC-18
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_cli_login -v`
- **Status:** done
- **Commit:** eff3243

### T16 — The record prompt and `swagperf record`
- **Files:** `tests/test_cli_record.py`, `tests/support/hosted_main.py`, `tests/support/hosted.py`, `tests/test_hosted_modes.py`
- **Change:** after capture, stress run, manual stop and audit run (devices faked): Enter records nothing; `--record` records; `--no-record` neither asks nor records; `record <ref>` and the laptop's `POST /api/record/<ref>` record; the prompt carries the testers-only line; the laptop run shows the hosted id. Departure: These tests run the hosted copy in a subprocess, because the command line's store is the process-wide `store.DB`.
- **Blocked by:** T1, T15
- **Covers:** AC-17, AC-19, AC-20
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_cli_record -v`
- **Status:** done
- **Commit:** 8af3dd3

### T17 — The image
- **Files:** `tests/test_image.py`
- **Change:** builds the image (skips unless `SWAGPERF_TEST_IMAGE=1`); asserts a non-root user, the trace processor's SHA-256, and with `--network none` a fixture Perfetto trace measured and a fixture Flashlight audit summarised. Departure: The measured trace is compared with the laptop's measurement of the same bytes, and the image is checked to hold no model library (AC-16); `SWAGPERF_TEST_IMAGE_PLATFORM` runs it for linux/arm64 on an Apple laptop, whose amd64 emulation cannot run the trace processor; `SWAGPERF_TEST_IMAGE_TAG` tests an image already built, as the release does.
- **Blocked by:** root/T2
- **Covers:** AC-21
- **Verify:** `SWAGPERF_TEST_IMAGE=1 .venv/bin/python -m unittest tests.test_image -v`
- **Status:** done
- **Commit:** 365db3b, 38ff229

### T18 — The release workflow
- **Files:** `tests/test_release_workflow.py`
- **Change:** `release.yml` triggers only on push to `main`; pip and npm point only at the artifact repository; the push target is the `swagperf` repository only.
- **Blocked by:** workflows/T1
- **Covers:** AC-22
- **Verify:** `.venv/bin/python -m unittest tests.test_release_workflow -v`
- **Status:** done
- **Commit:** 38ff229

### T19 — Check the branch's files lie in the declared sites
- **Files:** none
- **Change:** none
- **Blocked by:** T1–T18
- **Covers:** none
- **Verify:** `test -z "$(git diff --name-only origin/main...HEAD | grep -v -E '^(swagperf/|frontend/src/|tests/|\.github/workflows/|web/dist/|plans/|[^/]+$)')"`
- **Status:** done
- **Commit:** none; checked at d294873
