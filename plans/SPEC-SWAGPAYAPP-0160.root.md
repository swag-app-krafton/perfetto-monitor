---
spec: SPEC-SWAGPAYAPP-0160
spec_blob: 3d468914a234b7f0eb518a32dc7328376b9ced74
spec_repo_commit: cfdfd01f918f648533314e6138e533ed8b8b75bd
site: {repo: perfetto-monitor, path: ./}
branch: spec/SPEC-SWAGPAYAPP-0160
status: draft
approved_by:
pipeline_version: core@cfdfd01+sp@unavailable+pt@unavailable
---

Spec: [SPEC-SWAGPAYAPP-0160](https://github.com/swag-app-krafton/kinvrs-canon/blob/cfdfd01f918f648533314e6138e533ed8b8b75bd/swagpayapp/specs/SPEC-SWAGPAYAPP-0160.md) · Intent: [INT-SWAGPAYAPP-0154](https://github.com/swag-app-krafton/kinvrs-canon/blob/cfdfd01f918f648533314e6138e533ed8b8b75bd/swagpayapp/intents/INT-SWAGPAYAPP-0154.md)

**Pinned to the spec's pull request branch**; re-pin once it merges.

**Choices.** The launcher, `perfetto_init`, is the only root file that changes. One lane for whichever phone is attached:
`adb forward tcp:8090 tcp:8090` for an Android phone, `iproxy 8090 8090` (libimobiledevice) for an iPhone, run in the
background with its process id kept so a second run reuses it. `doctor` asks `http://127.0.0.1:8090/api/status`.
swagperf's own server does not change. The shell tests run with a stub `adb`, `iproxy` and `idevice_id` on `PATH` and
a stub status server.

### T1 — Forward Killcam's port for the attached phone
- **Files:** `perfetto_init`, `tests/test_perfetto_init_killcam.py`
- **Change:** A `killcam` step finds the attached phone (adb for Android, `idevice_id -l` for iOS) and forwards port
  8090 with the matching tool; no phone, or no tool, prints what is missing and exits non-zero.
- **Blocked by:** none
- **Covers:** AC-14
- **Verify:** `python3 -I -m unittest discover -s tests -p test_perfetto_init_killcam.py`
- **Status:** done
- **Commit:** see git log

### T2 — Report Killcam in doctor
- **Files:** `perfetto_init`, `tests/test_perfetto_init_killcam.py`
- **Change:** `doctor` prints Killcam running (platform and version from `/api/status`) or not running, with the
  forward command to try; a timeout counts as not running.
- **Blocked by:** T1
- **Covers:** AC-14
- **Verify:** `python3 -I -m unittest discover -s tests -p test_perfetto_init_killcam.py`
- **Status:** done
- **Commit:** see git log

### T3 — Record the lane in the tracker and the README
- **Files:** `docs/TRACKER.md`, `README.md`
- **Change:** The Killcam lane row moves to in progress (then shipped); the README's lane section names both phones.
- **Blocked by:** T2, frontend/T1
- **Covers:** none
- **Verify:** `grep -q 'iproxy 8090 8090' README.md`
- **Status:** done
- **Commit:** see git log

### T4 — Check that the branch changed nothing outside its sites
- **Files:** none
- **Change:** List the branch's changed files against `main`; each is `perfetto_init`, `README.md`, under `frontend/`,
  `tests/`, `docs/` or `plans/`.
- **Blocked by:** T1–T3
- **Covers:** none
- **Verify:** `git diff --name-only origin/main...HEAD | grep -vE '^(frontend|tests|docs|plans)/|^(perfetto_init|README.md)$' ; test $? -eq 1`
- **Status:** todo
- **Commit:**
