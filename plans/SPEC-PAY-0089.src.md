---
spec: SPEC-PAY-0089
spec_blob: 6d6326f072e4b4b9eb2406c2ea0385123d998b27
spec_repo_commit: 3ce4bf43800b454f1a7c31e38fa4cd667f585159
site: {repo: perfetto-monitor, path: frontend/src/}
branch: spec/SPEC-PAY-0089
status: draft
approved_by: Amiit-Kkumar
pipeline_version: v0.2.29
---

[SPEC-PAY-0089](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/specs/SPEC-PAY-0089.md) · [INT-PAY-0076](https://github.com/swag-app-krafton/kinvrs-canon/blob/3ce4bf43800b454f1a7c31e38fa4cd667f585159/pay/intents/INT-PAY-0076.md)

The base path comes from Vite's `import.meta.env.BASE_URL` (the image builds with `vite build --base=/swagperf/`,
so `vite.config.ts` does not change); the mode from `/api/mode`.

- **Mode:** `SWAGPERF_MODE=hosted|laptop`, default `laptop`; every hosted setting is read in `swagperf/settings.py`.
- **Test seams:** (H) `server.H` in hosted mode on an ephemeral port, against a real Postgres and a stand-in identity provider (RSA key, JWKS, token minting) in `tests/support/`; (C) the CLI against (H); (I) the built image and `release.yml`. A test that proves a criterion names it as `SPEC-PAY-0089/AC-n` in its docstring.
- **Terms** (pay/GLOSSARY.md), in code and pages: hosted copy, Perfetto trace, app catalogue, Flashlight audit, Simulator run, path kind, baseline, pinned benchmark, excluded run, measurement version.

### T1 — Serve the pages and calls under the base path
- **Files:** `frontend/src/api/client.ts`, `frontend/src/app/router.tsx`, `frontend/src/api/client.test.ts`, `frontend/src/lib/sse.ts`, `frontend/src/app/Sidebar.tsx`
- **Change:** every API call and the router use `BASE_URL`; a 401 sends the browser to `<base>signin?next=…`. Departure: The hosted pages are built with `vite build --base=/swagperf/` and `VITE_SWAGPERF_MODE=hosted` in the image, so `vite.config.ts` is unchanged; when an error answer carries a `message`, the page shows it.
- **Blocked by:** none
- **Covers:** AC-1, AC-3
- **Verify:** `cd frontend && npx vitest run src/api/client.test.ts`
- **Status:** done
- **Commit:** 0375c69

### T2 — Hide every capture control in the hosted copy
- **Files:** `frontend/src/api/hooks.ts`, `frontend/src/app/routes.ts`, `frontend/src/app/routes.test.ts`, `frontend/src/features/stress/StressPage.tsx`
- **Change:** in hosted mode the RUN screens (Capture, Stress, Manual, Run audit) and device pickers are not shown or routed. Departure: Device polling is off in hosted mode and the Stress page hides its start card; the sidebar reads its screens from `routes.ts`, so `Sidebar.tsx` and `TopBar.tsx` needed no change for this.
- **Blocked by:** swagperf/T4
- **Covers:** AC-5
- **Verify:** `cd frontend && npx vitest run src/app/routes.test.ts`
- **Status:** done
- **Commit:** 0375c69

### T3 — Show who recorded a run, its state and its measurement version
- **Files:** `frontend/src/api/types.ts`, `frontend/src/app/RunDetails.tsx`, `frontend/src/features/history/`, `frontend/src/app/runMeta.ts`, `frontend/src/app/runMeta.test.ts`
- **Change:** runs list and Run details show recorder, when, processing / measured / failed with reason, and the measurement version. Departure: The runs list shows "Recorded by" in the hosted copy, and a Processing or Failed badge on a run not yet measured. From code review: Run details say the verdict is the rules', never a model's (D1).
- **Blocked by:** swagperf/T9
- **Covers:** AC-10, AC-12, AC-14
- **Verify:** `cd frontend && npx vitest run src/app/runMeta.test.ts`
- **Status:** done
- **Commit:** 0375c69

### T4 — Exclude and restore from Run details
- **Files:** `frontend/src/app/RunDetails.tsx`, `frontend/src/app/Exclusion.tsx`, `frontend/src/app/runMeta.ts`, `frontend/src/api/hooks.ts`, `frontend/src/features/history/`, `frontend/src/app/exclude.test.tsx`
- **Change:** Exclude asks for a reason; excluded runs are marked and left out of the default list (a filter shows them); Restore; pinning is disabled for an excluded run, and Exclude is disabled on the pinned benchmark with "unpin it first".
- **Blocked by:** swagperf/T13
- **Covers:** AC-13
- **Verify:** `cd frontend && npx vitest run src/app/exclude.test.tsx`
- **Status:** done
- **Commit:** 0375c69

### T5 — Record from the laptop's Run details
- **Files:** `frontend/src/app/RunDetails.tsx`, `frontend/src/app/RecordToHosted.tsx`, `frontend/src/api/hooks.ts`, `frontend/src/api/types.ts`, `frontend/src/app/record.test.tsx`
- **Change:** on the laptop, "Record to the hosted copy" (with the testers-only line) and, once done, "Recorded as #N".
- **Blocked by:** swagperf/T17
- **Covers:** AC-17, AC-19, AC-20
- **Verify:** `cd frontend && npx vitest run src/app/record.test.tsx`
- **Status:** done
- **Commit:** 0375c69

### T6 — Rebuild the bundled pages and run every frontend check
- **Files:** none in this site (the image builds its own pages; the laptop's committed pages are dist/T1)
- **Change:** none Departure: There is no `npm run check`; the checks are the type check, the linter and the tests.
- **Blocked by:** T1–T5
- **Covers:** none
- **Verify:** `cd frontend && npm run typecheck && npm run lint && npm test`
- **Status:** done
- **Commit:** none; checked at d294873

### T7 — Check the branch's files lie in the declared sites
- **Files:** none
- **Change:** none
- **Blocked by:** T1–T6
- **Covers:** none
- **Verify:** `test -z "$(git diff --name-only origin/main...HEAD | grep -v -E '^(swagperf/|frontend/src/|tests/|\.github/workflows/|web/dist/|plans/|[^/]+$)')"`
- **Status:** done
- **Commit:** none; checked at d294873
