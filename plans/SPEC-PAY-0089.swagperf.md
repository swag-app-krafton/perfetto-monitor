---
spec: SPEC-PAY-0089
spec_blob: 6d6326f072e4b4b9eb2406c2ea0385123d998b27
spec_repo_commit: 3ce4bf43800b454f1a7c31e38fa4cd667f585159
site: {repo: perfetto-monitor, path: swagperf/}
branch: spec/SPEC-PAY-0089
status: draft
approved_by: Amiit-Kkumar
pipeline_version: v0.2.29
---

[SPEC-PAY-0089](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/specs/SPEC-PAY-0089.md) · [INT-PAY-0076](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/intents/INT-PAY-0076.md)

Store access goes through one adapter (`swagperf/db.py`) with SQLite and Postgres backends and the existing
`?` SQL; files of runs go through `swagperf/blobs.py` (local folder or S3); the queue lives in the database
(`runs.state`), so a restart resumes it.

- **Mode:** `SWAGPERF_MODE=hosted|laptop`, default `laptop`; every hosted setting is read in `swagperf/settings.py`.
- **Test seams:** (H) `server.H` in hosted mode on an ephemeral port, against a real Postgres and a stand-in identity provider (RSA key, JWKS, token minting) in `tests/support/`; (C) the CLI against (H); (I) the built image and `release.yml`. A test that proves a criterion names it as `SPEC-PAY-0089/AC-n` in its docstring.
- **Recording wire format:** `POST /swagperf/api/record`; body = the raw file (Perfetto trace or Flashlight results); header `X-Swagperf-Facts` = base64 JSON `{kind: run|audit, app_pkg, path_kind, device, build, size, stress?}`; `Authorization: Bearer <ID token>`; `X-Swagperf: 1`. Answers 202 `{id, state, duplicate_of?, excluded?}`.
- **Pinned additions:** `psycopg[binary]` 3.2.x, `boto3`, `PyJWT[crypto]` 2.x (hosted); `keyring` 25.x (laptop record); `moto[s3]`, `PyYAML` (tests only). Exact versions and hashes are in the lock files (root/T1).
- **Verdict:** the hosted copy records the rules verdict (`analyst.heuristic`) for every run, never a model verdict (SPEC-PAY-0089.defects.md, D1).
- **Python:** the image runs 3.12; the code stays 3.9-safe, because laptops run 3.9.
- **Local Postgres for every Verify:** `pg_ctl -D ~/.local/share/swagperf-pg -o "-p 55432" start`, database `swagperf_test`, `PG=postgresql://localhost:55432/swagperf_test`. Hosted tests skip when `SWAGPERF_TEST_PG_URL` is unset, and fail instead when `CI` is set.
- **Terms** (pay/GLOSSARY.md), in code and pages: hosted copy, Perfetto trace, app catalogue, Flashlight audit, Simulator run, path kind, baseline, pinned benchmark, excluded run, measurement version.

### T1 — Route every database access through one adapter (prefactor, SQLite only)
- **Files:** `swagperf/db.py`, `swagperf/store.py`
- **Change:** `db.connect()` returns today's SQLite connection behind a small interface (execute with `?`, dict rows, inserted id); `store.connect()` uses it. No behaviour change. Departure: the other modules listed at planning already reach the database through `store.connect()`, so they did not change.
- **Blocked by:** none
- **Covers:** none
- **Verify:** `.venv/bin/python -m unittest discover -s tests` (all existing tests pass)
- **Status:** done
- **Commit:** 8e0df98

### T2 — Add the Postgres backend
- **Files:** `swagperf/db.py`, `swagperf/store.py`
- **Change:** Postgres connection (psycopg, dict rows), `?`→`%s`, inserted id by `returning id`, schema translated (identity keys), migrations read the catalog instead of `pragma`, `insert or replace` written as `on conflict … do update`; password or a short-lived RDS token from the task role when none is given (the token's region comes from `SWAGPERF_DB_IAM_REGION`, a setting added in this task).
- **Blocked by:** T1, tests/T2
- **Covers:** AC-15
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_store_backends -v`
- **Status:** done
- **Commit:** 8e0df98

### T3 — Serve the hosted copy under its prefix, with health and its host rule
- **Files:** `swagperf/settings.py`, `swagperf/server.py`
- **Change:** hosted mode reads its settings; strips `/swagperf` before routing and answers nothing outside it; `/swagperf/api/health` checks the database; `access_error` admits only the configured host in hosted mode, loopback rules unchanged on the laptop; binds `0.0.0.0` only in hosted mode. Departure: From code review: the health check answers before the host rule, because the ingress checks it at the task's own address (an IP and port as Host); every other route keeps the rule (spec defect D6, awaiting its ruling).
- **Blocked by:** T2, tests/T1, tests/T3
- **Covers:** AC-1, AC-2, AC-6
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_prefix tests.test_server_security -v`
- **Status:** done
- **Commit:** 8107b07

### T4 — Turn off capture in the hosted copy
- **Files:** `swagperf/server.py`, `swagperf/settings.py`
- **Change:** device, capture, stress-start, manual, Flashlight-audit-start and job routes answer 404 in hosted mode; `/api/mode` tells the pages the mode.
- **Blocked by:** T3, tests/T4
- **Covers:** AC-5
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_modes -v`
- **Status:** done
- **Commit:** 8107b07

### T5 — Require the sign-in on every hosted route but health
- **Files:** `swagperf/auth.py`, `swagperf/server.py`, `swagperf/settings.py`
- **Change:** ID-token check (issuer, audience = web or CLI client, expiry, `token_use=id`, keys from the pool's JWKS, cached); browser PKCE sign-in, callback and sign-out under `/swagperf/signin…`; a signed session cookie; pages redirect, API calls get 401; no roles; `/api/me` answers the signed-in person. Departure: From code review: `OIDC_REDIRECT_URI` may name the ingress or the web client's whole callback; only its scheme and host are kept.
- **Blocked by:** T3, tests/T5
- **Covers:** AC-3, AC-4
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_signin -v`
- **Status:** done
- **Commit:** 8107b07

### T6 — Keep recorded files in a local folder or an S3 bucket
- **Files:** `swagperf/blobs.py`, `swagperf/settings.py`
- **Change:** put, fetch-to-temp and exists by SHA-256 key; `SWAGPERF_FILES` is a folder or `s3://bucket/`.
- **Blocked by:** tests/T6
- **Covers:** none
- **Verify:** `.venv/bin/python -m unittest tests.test_blobs -v`
- **Status:** done
- **Commit:** 3389cea

### T7 — Compute the measurement version
- **Files:** `swagperf/measurement.py`
- **Change:** the first 16 hex digits of a SHA-256 over each measuring file's path and bytes: `extract.py`, `derive.py`, `stability.py`, `screens.py`, `convert_ios.py`, `budgets.py`, `catalogue.py`, `apps.json`, `analyst.py` and `flashlight/summary.js`. Departure: `screens.py`, `convert_ios.py`, `catalogue.py` and `analyst.py` were added, because each changes a stored number or verdict.
- **Blocked by:** none
- **Covers:** none
- **Verify:** `.venv/bin/python -m unittest tests.test_measurement_version -v`
- **Status:** done
- **Commit:** 536844b

### T8 — Add the recording columns to both stores
- **Files:** `swagperf/store.py`
- **Change:** runs and Flashlight audits gain `state`, `failure`, `content_sha`, `recorded_by_name`, `recorded_by_email`, `recorded_at`, `measurement_version`, `excluded_by`, `excluded_at`, `excluded_reason`; laptop runs keep `meta_json.recorded = {hosted_id, at}`. Migrations for both backends. Departure: Flashlight audits keep their own `state` and `error`, so they gain every recording column but those two; a laptop run's `meta_json.recorded` is `{hosted_id, url, at, duplicate}`, written by T17.
- **Blocked by:** T2
- **Covers:** AC-15
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_store_backends -v`
- **Status:** done
- **Commit:** 6b13b7e

### T9 — Record a Perfetto trace: store, queue, measure with the laptop's code
- **Files:** `swagperf/ingest.py`, `swagperf/measure_queue.py`, `swagperf/server.py`, `swagperf/store.py`, `swagperf/blobs.py`, `swagperf/settings.py`, `swagperf/db.py`
- **Change:** `POST /api/record` stores the file by SHA-256 and queues the run (202); a worker runs `extract_any`, `capture_problems` (an empty capture is refused and nothing kept), `store.record`, the rules verdict (D1); the run keeps the recorder from the token and the measurement version; the same SHA-256 answers with the first run, saying when it is excluded. Departure: A recording waits in a local spool (`SWAGPERF_SPOOL`) and goes to the files store only once it is accepted, so a refused trace leaves no file and the store needs no delete; refusals are kept in `recording_refusals`, so polling answers `refused` with its reason; a duplicate answers 200 (202 when a failed recording is recorded again, which queues it again); every answer carries `kind`, and polling is `GET /api/record?kind=&id=`; `captured_at` is optional.
- **Blocked by:** T5, T6, T7, T8, tests/T7, tests/T9
- **Covers:** AC-7, AC-9, AC-10, AC-11
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_record tests.test_hosted_refusals -v`
- **Status:** done
- **Commit:** 851a09a

### T10 — Measure one at a time, in arrival order, and resume after a restart
- **Files:** `swagperf/measure_queue.py`, `swagperf/settings.py`, `swagperf/store.py`, `swagperf/db.py`
- **Change:** `SWAGPERF_MEASURE_WORKERS` (default 1) workers take the oldest queued run; failure keeps its reason; runs left `processing` are queued again at start. Departure: On Postgres the schema is applied once per process under an advisory lock, so the worker and request threads never race to create it.
- **Blocked by:** T9, tests/T10
- **Covers:** AC-12
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_queue -v`
- **Status:** done
- **Commit:** 851a09a

### T11 — Record a Flashlight audit and summarise it with the laptop's summary code
- **Files:** `swagperf/ingest.py`, `swagperf/flashlight.py`, `swagperf/measure_queue.py`, `swagperf/store.py`
- **Change:** `kind: audit` stores the results file; the worker calls `summarise()` from `flashlight/summary.js` through `node` with the results; only a finished audit is accepted. Departure: An unfinished audit (no successful iteration) is refused in the request itself, before anything is queued.
- **Blocked by:** T9, tests/T8
- **Covers:** AC-8
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_audit -v`
- **Status:** done
- **Commit:** 851a09a

### T12 — Record a stress test as its session runs plus its stress record
- **Files:** `swagperf/ingest.py`, `swagperf/store.py`, `swagperf/measure_queue.py`
- **Change:** facts carry `stress = {key, seq, of, label, cold}`; the stress record is made on the first session and finished when the last is measured. Departure: The stress facts also carry `platform`; a refused session clears its session's run, a failed one keeps it.
- **Blocked by:** T10, tests/T11
- **Covers:** AC-17
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_stress -v`
- **Status:** done
- **Commit:** 851a09a

### T13 — Exclude and restore a run
- **Files:** `swagperf/store.py`, `swagperf/server.py`, `swagperf/trend.py`
- **Change:** `POST /api/run/exclude` (reason required) and `/api/run/restore`; baselines, regressions, trend and the default history leave excluded runs out; pinning an excluded run and excluding the pinned benchmark are refused.
- **Blocked by:** T9, tests/T12
- **Covers:** AC-13
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_exclude -v`
- **Status:** done
- **Commit:** 987269c

### T14 — Re-measure every stored run when the measurement version changes
- **Files:** `swagperf/store.py`, `swagperf/server.py`
- **Change:** at start, runs and Flashlight audits with another measurement version are queued again; each run's version is in its API answer. Departure: A recording refused on re-measure (its file fetched from the store) is marked failed, not deleted.
- **Blocked by:** T10, T11, tests/T13
- **Covers:** AC-14
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_remeasure -v`
- **Status:** done
- **Commit:** 52314df

### T15 — Keep model summaries off in the hosted copy
- **Files:** `swagperf/server.py`
- **Change:** in hosted mode the summary and Copilot routes answer that summaries are off; no model key is read and no model call is made. Departure: The hosted copy answers 403 `summaries_off` before any model code is reached, so `analyst.py` and `copilot.py` did not change.
- **Blocked by:** T5, tests/T14
- **Covers:** AC-16
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_hosted_no_model -v`
- **Status:** done
- **Commit:** 74dbdc5

### T16 — `swagperf login`, `logout` and the shared address
- **Files:** `swagperf/cli.py`, `swagperf/cli_auth.py`, `swagperf/server.py`
- **Change:** `swagperf config set shared-url …`; `login` opens the browser for PKCE with a loopback callback and keeps tokens in the keychain (`keyring`), refreshing them; `logout` removes them; nothing is written to a file. Departure: The hosted copy's open `GET /api/signin-config` gives the command line the sign-in address and its client.
- **Blocked by:** T5, tests/T15
- **Covers:** AC-18
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_cli_login -v`
- **Status:** done
- **Commit:** eff3243

### T17 — Ask to record after each run, and `swagperf record`
- **Files:** `swagperf/cli.py`, `swagperf/recorder.py`, `swagperf/server.py`, `swagperf/runmeta.py`, `swagperf/store.py`
- **Change:** after `capture`, `stress run`, `manual stop` and `audit run`, ask "Record this run to the hosted copy? Only runs from testers' devices and test accounts. [y/N]"; `--record`/`--no-record`; `swagperf record <run | stress:N | audit:N>`; the laptop server's `POST /api/record/<ref>` for Run details; without a sign-in it says so and sends nothing; the laptop run keeps the hosted id. Departure: `runmeta.py` passes `recorded` to the page; the `dashboard` command serves the hosted copy in hosted mode (the image's start command); the hosted copy answers 404 to `POST /api/record/<ref>`.
- **Blocked by:** T9, T11, T12, T16, tests/T16
- **Covers:** AC-17, AC-19, AC-20
- **Verify:** `SWAGPERF_TEST_PG_URL=$PG .venv/bin/python -m unittest tests.test_cli_record -v`
- **Status:** done
- **Commit:** 8af3dd3

### T18 — Check the branch's files lie in the declared sites
- **Files:** none
- **Change:** none
- **Blocked by:** T1–T17
- **Covers:** none
- **Verify:** `test -z "$(git diff --name-only origin/main...HEAD | grep -v -E '^(swagperf/|frontend/src/|tests/|\.github/workflows/|web/dist/|plans/|[^/]+$)')"`
- **Status:** done
- **Commit:** none; checked at d294873
