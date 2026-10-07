# App size + JS bundle split · brainstorm log

Running log for adding application size monitoring and a JS bundle size split to
swagperf. IDs prefixed `SZ-`. User decisions and Claude proposals are kept apart.

## Current state

- Path: architectural (new measurement subsystem, storage, dashboard page). Spec →
  plan → implementation, each gated on the user.
- Stage: clarifying questions Design approved; implementing end to end (spec `2026-10-07-app-size-design.md`), 2026-10-07..

## Decisions register

| ID | Decision | Status | Date | Source |
|---|---|---|---|---|
| SZ-U1 | Add app size monitoring and a JS bundle size split to swagperf | Decided (user) | 2026-10-07 | "to the perfetto monitor also add the application size monitoring, along with the JS bundle size split as well" |
| SZ-U2 | Scope: the JS bundle size (with its split) and the installed app size, kept as a history, flagged when it deviates | Decided (user) | 2026-10-07 | SZ-Q1: "Yes the JS bundle size + the installed app size. To basically have a history for the app size and flag if deviating" |
| SZ-U3 | Installed size = the APK files on the phone (base + splits via `pm path`), broken down into dex, native per ABI, resources, assets, JS bundle. No diskstats, no data/cache | Decided (user) | 2026-10-07 | SZ-Q2: "Yes option A" |
| SZ-U4 | A size reading is taken automatically with every recorded Android capture, once per installed build (cheap check first, pull + analyse only on a new build). No on-demand command or `--apk` CI path for now | Decided (user) | 2026-10-07 | SZ-Q3: "option A" (recommendation was C) |
| SZ-U5 | Running swagperf logs all the size details: every capture prints and stores the full reading (installed size, APK breakdown, JS bundle total + per-package split, flags), even when the build is unchanged and the reading is reused | Decided (user), interpretation proposed by Claude | 2026-10-07 | "When running the perfetto-monitor it should log all the details" (interpretation awaiting the user's correction) |
| SZ-U6 | No deviation thresholds for now: each reading shows its increase (bytes and %) against the previous build of the same app, per part and per JS package; the reviewer decides. Size never changes a run's verdict | Decided (user) | 2026-10-07 | SZ-Q4: "Leave the deviation % for now, just mark the size increase from previous runs, and let the reviewer decide" |
| SZ-U7 | Approach 1 (one size reading per installed build, own table, runs link to it) and design section 1 approved; implement end to end with no further questions. Sections 2–3 (page, logging, errors, tests) are Claude's calls, recorded in the spec | Decided (user) | 2026-10-07 | "Looks right, implement this E2E now without additional inputs" |

## Facts checked (2026-10-07, read-only probe)

Input: staged release `~/Documents/swag-pay-release-archive/v1.0.1-2-dryrun`
(Android `com.swag.pay` 1.0.1-dryrun, versionCode 1, commit `a7a2466`).

| ID | Fact | Source |
|---|---|---|
| SZ-F1 | The archive already holds everything a size report needs: APK (106 MB), Hermes bundle (1,186,192 B), composed map, packager map, `manifest.json` with sha256 + byte counts | `manifest.json` |
| SZ-F2 | APK split by compressed bytes: assets other than the bundle 26.75 MB, native x86 19.29, x86_64 18.45, arm64-v8a 17.15, armeabi-v7a 11.57, dex 13.53 (37.72 raw), resources 2.07, JS bundle 1.19 MB | `zipfile` over the APK |
| SZ-F3 | It is a universal APK: four ABIs ship together, so ~49 MB of native code is for ABIs a given phone never loads. A per-device download size needs an AAB + bundletool (not installed) or per-ABI APK splits | APK listing; `which bundletool` |
| SZ-F4 | Largest assets are uncompressed Compose PNGs: two 2,448,092 B files with identical size (`scanner_sticker_guitar.png`, `home_sticker_top_right.png`, likely duplicates), several 1.1–1.9 MB `figma_*` PNGs | `unzip -l` |
| SZ-F5 | Dex is 37.7 MB raw: release has `isMinifyEnabled = false` (also noted in TRACKER F-022) | APK listing, TRACKER.md |
| SZ-F6 | Largest native libs (arm64): `libreactnative.so` 6.98 MB, `libbarhopper_v3.so` (ML Kit barcode) 4.95, `libhermesvm.so` 2.47, `libc++_shared.so` 1.29 | APK listing |
| SZ-F7 | The Hermes composed map is one line whose columns are bytecode offsets (608 sources), so each mapping segment owns the bytes up to the next one. Summed per source this attributes all 1,186,192 B; per package: `react-native` 497 KB, `@shopify/flash-list` 451 KB, unmapped 68 KB, app `src/` 51 KB, `@react-native/virtualized-lists` 34 KB | Probe script over `android-index.android.bundle.map` |
| SZ-F8 | FlashList's 451 KB was wrong. The last mapped instruction is at byte 777,774 (in FlashList's `useRecyclerViewController.js`); the 408,418 B after it are Hermes' string table, metadata and debug info, which the naive rule gave to the last file. Likewise bytes before the first function (`x_hermes_function_offsets` → 19,786) are the header and function table. Fix: attribute only `[first function offset, last mapped column)` by segment; report header and trailing data as their own unattributed rows | `symbolicate._BasicMap` over the same map, 2026-10-07 |
| SZ-F9 | Tools on this Mac: `apkanalyzer` (Homebrew + SDK cmdline-tools), build-tools 35/36; no `bundletool`, no `aapt2` on PATH | `which` |
| SZ-F11 | Hermes map columns are offsets into the bytecode stream, not the file: `x_hermes_function_offsets` starts at 0 (the global function). So there is no header band before the first column; everything outside the bytecode (header, string table, function info, debug info) is one 408,418 B row on 1.0.1-dryrun. Final split: react-native 509 KB, unmapped bytecode 69 KB, FlashList 53 KB, app `src/` 52 KB | `appsize.js_split` over the archived map, 2026-10-07 |
| SZ-F12 | Palette: `--c4` is too close to `--c2` to tell apart (T-006), so the install-size bars use three colours (native, dex, JS bundle) and draw assets, resources and other uncoloured | `docs/FEATURES.md` §17, 2026-10-07 |
| SZ-F10 | No device connected on 2026-10-07; what the shell user can read under `/data/app` and how fresh `dumpsys diskstats` is are unverified | `adb devices` |

## Questions

### SZ-Q1 · What is the main job of size monitoring? (asked 2026-10-07)

| Option | Pros | Cons |
|---|---|---|
| A. Our own release builds: size per build from the release archive, trend across versions, North Star targets, gate in CI | Matches how sizes regress (one PR adds a lib); JS split is exact because we have the maps | Says nothing about competitors |
| B. Any installed app: pull APK(s) over adb, like capture | Fits swagperf's "profile any app" model; competitor comparison | No source maps for others, so no JS split; device-specific splits |
| C. Both, A first (recommended) | Gate on ours, context from theirs; B reuses A's APK analyser | More scope; B is a second phase |

Answer (user, 2026-10-07): "Yes the JS bundle size + the installed app size. To basically have a history for the app size and flag if deviating." Recorded as SZ-U2. Read as: the installed app (what is on the phone) is the size source, not only the release archive; history + deviation flags are the point.

### SZ-Q2 · What does "installed app size" count? (asked 2026-10-07)

| Option | Pros | Cons |
|---|---|---|
| A. Install size only: bytes of the APK files on the phone (`pm path` → base + split APKs), with the APK broken down (dex, native per ABI, resources, assets, JS bundle) (recommended) | Exact, readable by the shell user without root, deterministic per build, works for any app incl. competitors; the breakdown says *why* it grew | Excludes compiled ART code (oat/odex) and user data |
| B. A + the Android storage figures (app / data / cache) from `dumpsys diskstats` | Matches the number in Settings › Apps | Unverified here (no device); diskstats is refreshed by a background job, so it can be stale; data/cache depend on usage, not the build, so they are noisy for a size gate |
| C. A + data and cache via `run-as` | Fresh numbers | Only works on debuggable builds, which swagperf never judges |

Answer (user, 2026-10-07): "Yes option A". Recorded as SZ-U3.

### SZ-Q3 · When is a size reading taken? (asked 2026-10-07)

| Option | Pros | Cons |
|---|---|---|
| A. Automatically with every recorded Android capture, deduplicated by build: a cheap check first (`pm path` + file sizes + `lastUpdateTime`); the APKs are pulled and analysed only when the installed build changed | History fills itself with no new habit; every perf run is tied to a size row | The first capture after an install pays for one pull (~106 MB for today's universal APK over USB) |
| B. Only on demand: `swagperf size --pkg …` and a button on the new page | No cost added to captures | History has gaps whenever nobody remembers to run it |
| C. A + B, plus `swagperf size --apk <file>` for a release archive or CI with no phone (recommended) | Covers phone, ad hoc and CI; the release pipeline can gate a build before it is installed anywhere | Three entry points into one analyser (the analyser itself is shared) |

Answer (user, 2026-10-07): "option A". Recorded as SZ-U4. The on-demand command and the `--apk` path for CI/archives are out of scope until asked for.

### SZ-Q4 · What counts as "deviating"? (asked 2026-10-07)

Fact behind the options: a build's size is deterministic (same APK, same bytes), so swagperf's trailing-median + z-score rule for timings has no variance to work with here.

| Option | Pros | Cons |
|---|---|---|
| A. Against the previous build of the same app (by version), with fixed thresholds: total install +2% or +1 MB; JS bundle +5% or +50 KB; any one APK part (dex, native ABI, resources, assets) +10% or +500 KB; any JS package +20 KB, or a new package over 20 KB. Shrinkage is shown, never flagged (recommended) | Catches the step change one PR causes; every flag names what moved; no noise because sizes don't vary | Slow creep (many small steps under threshold) goes unflagged |
| B. A, plus against the pinned benchmark build when one is set (the existing benchmark mechanism, one gate at +10%) | Also catches slow creep since a known-good release | A second reference to explain on the page |
| C. Only North Star targets per app in `apps.json` (e.g. install ≤ 60 MB, JS ≤ 1.5 MB) | Simple, product-owned | Says nothing until the line is crossed; competitors have no targets, so they never flag |

North Star targets can be added on top of A or B for our own app; per the swagperf rule, never asserted on another app.

Answer (user, 2026-10-07): "Leave the deviation % for now, just mark the size increase from previous runs, and let the reviewer decide." Recorded as SZ-U6. None of A–C; no thresholds, no North Star targets for size yet.

## Approaches (presented 2026-10-07)

| Option | Pros | Cons |
|---|---|---|
| 1. A size reading is its own record, one per installed build (`app_sizes` table keyed by app + APK fingerprint); each run points at the reading it saw (recommended) | Matches SZ-U4 (one reading per build); "previous build" is a plain lookup; stress sessions on one build share a row; history is per build, not per run | One new table + a run→reading link |
| 2. Fold size into every run's metrics JSON and reuse `regressions()` | Reuses existing compare/trend code | Copies the same numbers into every run of a build; `regressions()` is threshold- and baseline-based, which SZ-U6 rejects; `reextract` would have to re-pull APKs |
| 3. A separate script/report outside swagperf | No coupling | Loses the per-run link and the dashboard; the user asked for it inside the monitor |

Status: approach 1 approved by the user with design section 1, 2026-10-07 ("Looks right, implement this E2E now without additional inputs"). Recorded as SZ-U7.

## Session log

- 2026-10-07: User asked for app size monitoring and a JS bundle split. Classified
  architectural. Probe over the staged release archive (SZ-F1–F9). Asked SZ-Q1.
- 2026-10-07: SZ-Q1 answered (SZ-U2). Tried to check on-device install-size sources; no phone connected (SZ-F10). Asked SZ-Q2.
- 2026-10-07: SZ-Q2 answered: option A (SZ-U3). Asked SZ-Q3 (trigger).
- 2026-10-07: SZ-Q3 answered: option A (SZ-U4). Asked SZ-Q4 (deviation rule).
- 2026-10-07: User added mid-turn: "When running the perfetto-monitor it should log all the details". Recorded as SZ-U5 with Claude's reading; asked the user to correct it if wrong.
- 2026-10-07: SZ-Q4 answered (SZ-U6). Presented approaches 1–3 (recommend 1) and design section 1 (measurement + storage).
- 2026-10-07: User approved approach 1 + section 1 and asked for E2E implementation without further input (SZ-U7). Cross-check resolved SZ-F8 (trailing string table/debug info was misattributed). Spec written.
- 2026-10-07: Implemented. SZ-F11 (no header band; one non-bytecode row) and SZ-F12 (three colours) found while building. Browser check against a scratch history (real 1.0.1-dryrun APK + a modified copy) found "+320 B (−0.0%)": the percent is now signed by the change ("+<0.1%"). 394 backend tests pass on the clean commit; 196 frontend tests, typecheck and lint pass.
- 2026-10-07: User asked to commit and merge. Committed only this work (`22635b0`, `8ed94f4`) on `feat/app-size`, staging just the app-size lines of `cli.py` (the working tree also holds unrelated, uncommitted edits from 2026-09-28, left as they were); fast-forwarded `main`. Not pushed.
