---
spec: SPEC-SWAGPAYAPP-0160
spec_blob: 3d468914a234b7f0eb518a32dc7328376b9ced74
spec_repo_commit: cfdfd01f918f648533314e6138e533ed8b8b75bd
site: {repo: perfetto-monitor, path: frontend/}
branch: spec/SPEC-SWAGPAYAPP-0160
status: draft
approved_by:
pipeline_version: core@cfdfd01+sp@unavailable+pt@unavailable
---

Spec: [SPEC-SWAGPAYAPP-0160](https://github.com/swag-app-krafton/kinvrs-canon/blob/cfdfd01f918f648533314e6138e533ed8b8b75bd/swagpayapp/specs/SPEC-SWAGPAYAPP-0160.md) · Intent: [INT-SWAGPAYAPP-0154](https://github.com/swag-app-krafton/kinvrs-canon/blob/cfdfd01f918f648533314e6138e533ed8b8b75bd/swagpayapp/intents/INT-SWAGPAYAPP-0154.md)

**Pinned to the spec's pull request branch**; re-pin once it merges.

**Choices.** The lane is a page whose content is a frame on `http://127.0.0.1:8090/?embed=swagperf`, loaded by the
browser straight from the forwarded phone; swagperf's server forwards nothing. Killcam's framing policy allows only
loopback parents, so the page also works when swagperf is served on 127.0.0.1. `TEST` is `(cd frontend && npm test)`.

### T1 — Add the Killcam lane page
- **Files:** `frontend/src/features/killcam/KillcamLane.tsx`, `frontend/src/features/killcam/KillcamLane.test.tsx`,
  `frontend/src/app/routes.ts`, `frontend/src/app/routes.test.ts`, `frontend/src/app/AppShell.tsx`
- **Change:** A "Killcam" lane in the navigation; its page frames the phone's dashboard and, beside it, says how to
  start the forward (`perfetto_init killcam`) for either phone.
- **Blocked by:** none
- **Covers:** AC-14
- **Verify:** `TEST -- KillcamLane routes`
- **Status:** done (a `killcam` lane in the store, routes, switch, shell and router; the committed `web/dist` is rebuilt)
- **Commit:** see git log

### T2 — Check that the branch changed nothing outside its sites
- **Files:** none
- **Change:** As root/T4.
- **Blocked by:** T1
- **Covers:** none
- **Verify:** the same command as root/T4
- **Status:** todo
- **Commit:**
