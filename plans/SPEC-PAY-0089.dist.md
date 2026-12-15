---
spec: SPEC-PAY-0089
spec_blob: 6d6326f072e4b4b9eb2406c2ea0385123d998b27
spec_repo_commit: 3ce4bf43800b454f1a7c31e38fa4cd667f585159
site: {repo: perfetto-monitor, path: web/dist/}
branch: spec/SPEC-PAY-0089
status: draft
approved_by: Amiit-Kkumar
pipeline_version: v0.2.29
---

[SPEC-PAY-0089](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/specs/SPEC-PAY-0089.md) · [INT-PAY-0076](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/intents/INT-PAY-0076.md)

The laptop dashboard serves these committed pages; they are rebuilt from `frontend/src/` with the default base
(`/`), never hand-edited. The site was added by SPEC-PAY-0089.defects.md, D2.

### T1 — Rebuild and commit the laptop's pages from the finished frontend
- **Files:** `web/dist/`
- **Change:** `npm run build` output, so the laptop shows "Record to the hosted copy", "Recorded as #N" and the new run state without a local build.
- **Blocked by:** src/T6
- **Covers:** none
- **Verify:** `cd frontend && npm run build && git diff --exit-code -- ../web/dist` (the committed pages equal a fresh build)
- **Status:** done
- **Commit:** d294873

### T2 — Check the branch's files lie in the declared sites
- **Files:** none
- **Change:** none
- **Blocked by:** T1
- **Covers:** none
- **Verify:** `test -z "$(git diff --name-only origin/main...HEAD | grep -v -E '^(swagperf/|frontend/src/|tests/|\.github/workflows/|web/dist/|plans/|[^/]+$)')"`
- **Status:** done
- **Commit:** none; checked at d294873
