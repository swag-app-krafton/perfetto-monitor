# App size and JS bundle split · design

Date: 2026-10-07 · Status: approved by the user ("Looks right, implement this E2E now
without additional inputs") · Decisions and the exploration behind them:
[brainstorm log](2026-10-07-app-size-brainstorm-log.md) (SZ-U1–U7, SZ-F1–F10).

## What it does

Every recorded Android run also records the size of the app as installed on the
phone, so swagperf keeps a size history per app and device and marks every increase
against the previous build. A reviewer decides whether an increase matters: size has
no thresholds, never changes a run's verdict and never opens a P- issue (SZ-U6).

A size reading covers:

- **Install size:** bytes of the APK files on the phone (`pm path`: base + split APKs)
  (SZ-U3). Not user data, cache or ART's compiled code.
- **Breakdown** of each APK file into parts, by stored (compressed) bytes, so parts
  add up to the file: `dex`, `native:<abi>`, `resources` (`res/`, `resources.arsc`),
  `js bundle`, `assets` (other), `other` (manifest, signing, zip directory).
- **Largest entries:** every zip entry of 64 KB or more, so a grown or new file (a
  2.4 MB PNG) can be named.
- **JS bundle:** the bundle shipped in the APK, its bytes, whether it is Hermes
  bytecode, and its Hermes source hash.
- **JS split** (when that build's composed map is in `sourcemaps/`): bytes per
  package and per file. Worked out when a reading is read, not when it is recorded,
  so a map archived later still applies (as for crash stacks).

## When it is taken (SZ-U4)

Automatically, after every recorded Android run: dashboard capture, each stress
session, manual stop, and CLI `capture --analyse`. iOS runs and simulators are
skipped (a simulator `.app` is not what users install).

1. **Cheap probe:** `pm path <pkg>`, `stat -c %s` of each APK, `versionCode` and
   `lastUpdateTime` from `dumpsys package`. The probe key is a hash of those.
2. A probe key seen before links the run to its existing reading. Nothing is pulled.
3. Otherwise the APKs are pulled into a temporary folder, measured, and deleted.
   The content hash (sha256 over each APK's sha256) dedupes reinstalls of the same
   build: a known content hash reuses its reading and records the new probe key.

Measuring never fails a run. Any error leaves the run recorded with
`meta.size = {"error": …}` and the error is logged.

## Storage

- `app_sizes`: one row per (platform, app_pkg, device, content_sha): `first_seen`,
  `version_name`, `version_code`, `install_bytes`, `js_bytes`, `js_hermes`,
  `hbc_source_hash`, `detail_json` (files, parts, largest entries, bundle path).
- `app_size_probes`: probe_key → size_id.
- A run's `meta_json.size`: `{"id", "install_bytes", "js_bytes", "previous_id",
  "delta_bytes", "js_delta_bytes"}`, so History and run details show it without a
  join.
- Pulled APKs are not kept (106 MB per build today).

## Previous build and increases (SZ-U6)

Readings are ordered per (platform, app, device) by `first_seen`; a reading's
previous build is the one before it in that list. Every number is shown with its
change against the previous build, in bytes and percent: install size, each part,
the JS bundle, each JS package, each large entry. Packages and entries that are new
are marked *new*; ones that disappeared are marked *removed*. An increase is marked
(▲); a decrease is shown (▼) but is not called out. Reinstalling an older build
reuses its old reading, so it does not appear as a new row.

## JS split method

The composed Hermes map is one line whose columns are bytecode offsets. The map is
decoded with `symbolicate._BasicMap`. Bytes in `[first function offset, last mapped
column)` are attributed by segment (a segment owns the bytes up to the next one);
`x_hermes_function_offsets` gives the first function's offset. Two rows are never
attributed to a package and are shown as such:

- *Hermes header and function table:* bytes before the first function.
- *Strings, metadata and debug info:* bytes from the last mapped column to the end.

On the 1.0.1-dryrun build that moves FlashList from a wrong 451 KB to its real size
(SZ-F8). A package is the `node_modules/<name>` or `<@scope/name>` of the source;
anything else is the app's own code, grouped by its first folder (`src/…`). A
bundle without a matching map, or a plain-JS bundle, shows its total only.

The bundle measured is the one in the APK. An app that updates its JS over the air
runs a different bundle; the page says so.

## Logging (SZ-U5)

Every run logs the full reading, whether it was just measured or reused: install
size and change, each APK file and part with change, large entries that changed,
the JS bundle with change, and every JS package with change (when the map is
there). The dashboard's job log shows the same lines; the CLI prints them.

## Dashboard

A new **App size** page (ANALYSE group, Perfetto profiler, Android): scoped by the
top bar's app; device picked on the page.

- KPI tiles: install size, JS bundle, change against the previous build.
- Install size per build as stacked bars by part.
- JS bundle per build as a line.
- A table of builds (newest first) with install size, JS bundle and their changes.
- The selected build: parts, JS packages and largest entries, each with its change.

`GET /api/sizes?app=&device=` (readings with changes), `GET /api/size?id=` (one
reading with its split and the comparison with its previous build).

## Out of scope

iOS, on-demand and CI (`--apk`) readings (SZ-U4), thresholds, North Star targets,
P- issues, download size via bundletool, OTA bundles.

## Testing

Unit tests over synthetic APKs (zip files built in the test) and a synthetic Hermes
map: part breakdown sums to file size, largest entries, bundle detection, split
bounds (header and trailing rows), package naming, previous-build ordering and
deltas, probe/content dedupe, error path, and the logged lines. A check against the
real 1.0.1-dryrun archive runs when that folder exists. Frontend: domain tests for
delta formatting and a render test of the page.
