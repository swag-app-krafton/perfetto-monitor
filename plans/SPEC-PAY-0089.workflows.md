---
spec: SPEC-PAY-0089
spec_blob: 6d6326f072e4b4b9eb2406c2ea0385123d998b27
spec_repo_commit: 3ce4bf43800b454f1a7c31e38fa4cd667f585159
site: {repo: perfetto-monitor, path: .github/workflows/}
branch: spec/SPEC-PAY-0089
status: draft
approved_by: Amiit-Kkumar
pipeline_version: v0.2.29
---

[SPEC-PAY-0089](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/specs/SPEC-PAY-0089.md) · [INT-PAY-0076](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/intents/INT-PAY-0076.md)

Copied from kinvrs-pay-admin-panel's `release.yml`; repository variables `ARTIFACT_REPOSITORY_URL`,
`PYPI_REPOSITORY_URL`, `DEPENDENCIES_ROLE`, `RELEASE_ROLE`, `AWS_REGION` (set from the infra's outputs).

- **Python:** the image runs 3.12; the code stays 3.9-safe, because laptops run 3.9.

### T1 — Release on `main`: test, build, push, print the digest
- **Files:** `.github/workflows/release.yml`
- **Change:** on push to `main`: dependencies role → pip and npm at the artifact repository only → Python 3.12 tests with a Postgres service and `CI=1` → frontend `npm run check` → release role → registry login → build and push `swagperf:${GITHUB_SHA}` → print the digest. Actions pinned to full commits. Departure: The frontend checks are the type check, the linter and the tests (there is no `npm run check`); the image is built with buildx, the artifact repository passed as build secrets, and the image test runs on that image; while `IMAGE_REGISTRY` or `RELEASE_ROLE` is unset the image is built and tested but not pushed.
- **Blocked by:** root/T1, root/T2
- **Covers:** AC-22
- **Verify:** `actionlint .github/workflows/release.yml && .venv/bin/python -m unittest tests.test_release_workflow -v`
- **Status:** done
- **Commit:** 38ff229

### T2 — Check the branch's files lie in the declared sites
- **Files:** none
- **Change:** none
- **Blocked by:** T1
- **Covers:** none
- **Verify:** `test -z "$(git diff --name-only origin/main...HEAD | grep -v -E '^(swagperf/|frontend/src/|tests/|\.github/workflows/|web/dist/|plans/|[^/]+$)')"`
- **Status:** done
- **Commit:** none; checked at d294873
