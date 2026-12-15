/** Wire types for the swagperf server (swagperf/server.py). Field names match
 *  the JSON exactly; derived, UI-friendly shapes live in src/domain. */

export type Verdict = 'pass' | 'warn' | 'fail'
export type Severity = 'high' | 'medium' | 'low'

export interface ChildSlice {
  name: string
  dur_ms: number
  count: number | null
  pct_of_step: number | null
}

export interface StepRow {
  id: number
  run_id: number
  step: string
  dur_ms: number
  start_ms: number | null
  budget_ms: number | null
  over_budget: number
  children: ChildSlice[]
}

export interface Finding {
  title: string
  runtime?: string
  severity: Severity
  kind?: string
  evidence: string
  architectural_risk?: string | null
  recommendation?: string
}

export interface Analysis {
  verdict: Verdict
  headline: string
  findings: Finding[]
  /** What the analyst looked at and set aside. The model writes plain strings. */
  dismissed?: (string | { title: string; reason?: string })[]
  _model?: string
  _backend?: 'cli' | 'api'
  _heuristic?: boolean
}

/** An AI summary of a run (F-023): the model's reading, stored beside the run's
 *  verdict and never replacing it. */
export interface RunSummary extends Analysis {
  /** Three to five plain sentences. */
  summary?: string
  /** The model's words on the run against its pinned benchmark (F-024). */
  benchmark_comparison?: string | null
  /** The comparison it was written from, kept as it was then (the pin can move). */
  _benchmark?: BenchmarkSnapshot | null
  /** Numbers in the text that the run's data doesn't contain. */
  _unverified?: string[]
  _id: number
  _created: string
  /** A newer verdict (re-extraction) came after it. */
  _stale: boolean
}

/** A run's summary as /api/history lists it; the body is /api/summary. */
export interface SummaryMeta {
  model: string | null
  created: string
  headline: string | null
  stale: boolean
}

export interface BenchmarkSnapshot extends ComparePayload {
  run: RunMeta & { version?: string | null }
  base: RunMeta & { version?: string | null }
  pinned_note?: string | null
}

export interface Breach {
  metric: string
  value: number
  budget: number
  over_by_pct: number
}

export interface FrameStats {
  total: number
  slow: number
  janky: number
  slow_pct: number | null
  janky_pct: number | null
  avg_ms: number | null
  max_ms: number | null
  thermal_drift_pct: number | null
  /** Why frames are unmeasured, when they are ("not measured on the iOS Simulator"). */
  note?: string
}

export interface MemoryStats {
  rss?: { peak_mb: number; min_mb: number; growth_mb: number; source?: string }
  hermes_heap?: { peak_mb: number; min_mb: number; growth_mb: number }
}

/** Where a run was measured, merged server-side from what adb read at
 *  capture time, what the trace records, and the run's own columns. A field
 *  nothing recorded is absent, never guessed. */
export interface RunDetails {
  device: Partial<{
    manufacturer: string
    brand: string
    model: string
    market_name: string
    codename: string
    product: string
    android_release: string
    sdk: number
    security_patch: string
    build_id: string
    build_type: string
    fingerprint: string
    soc: string
    hardware: string
    abi: string
    kernel: string
    cpu_cores: number
    ram_gb: number
    screen: string
    density_dpi: number
    refresh_hz: number
    serial: string
    /** iOS: set on runs from the iOS lane. */
    platform: 'android' | 'ios'
    os_version: string
    simulator: boolean
    udid: string
  }>
  app: Partial<{
    package: string
    name: string
    version_name: string
    version_code: number
    min_sdk: number
    target_sdk: number
    debuggable: boolean
    installer: string
    first_install: string
    last_update: string
    git_sha: string
    /** iOS: "release" or "debug", and the JS bundle's form. */
    build_type: string
    js_bundle: string | null
  }>
  state: Partial<{
    battery_pct: number
    battery_temp_c: number
    charging: string
    thermal_status: string
    /** A simulator run's Mac: its CPU was the run's CPU. */
    host_power: string
    host_battery_pct: number
    host_thermal_warning: boolean
    host_load_1m: number
    xcode: string
  }>
  /** The Mac a simulator run executed on. */
  host?: Partial<{ model: string; chip: string; ram_gb: number; macos: string }>
  /** When `state` was read: "before capture" or "end of session". */
  state_moment?: string | null
  trace: Partial<{ path: string; size_mb: number; duration_s: number; perfetto_version: string; xctrace_version: string; utc_offset_min: number; uuid: string }>
  /** Which sources contributed: "capture" (adb at capture time), "from_trace". */
  sources: string[]
  /** On the laptop: the hosted copy's answer when the run was recorded there. */
  recorded?: RecordedTo | null
  trace_error?: string | null
}

export interface Run {
  id: number
  ts: string
  label: string | null
  git_sha: string | null
  app_version: string | null
  device: string | null
  path_kind: string
  trace_path: string | null
  app_pkg: string | null
  app_name: string | null
  app_role: 'own' | 'competitor' | 'reference' | null
  derived: number
  /** Which lane recorded it. Simulator runs compare only with each other. */
  platform: Platform
  simulator: boolean
  /** Hangs after the first frame, JS errors, and whether the app died (stability.py). */
  hang_count: number | null
  longest_hang_ms: number | null
  js_errors: number | null
  crashed: number | null
  /** ANRs and crashes in the run (F-028). Null before F-028, and where the trace didn't measure them. */
  anr_count?: number | null
  crash_count?: number | null
  stability: Stability | null
  ttff_ms: number | null
  slow_pct: number | null
  janky_pct: number | null
  thermal_drift_pct: number | null
  peak_rss_mb: number | null
  rss_growth_mb: number | null
  ttid_budget_ms: number | null
  /** Why there is no startup North Star target, when there is none (a simulator run, a derived run of our own app: B-010). */
  ttid_target_reason?: string | null
  steps: StepRow[]
  breaches: Breach[]
  violations: { step: string; detail: string }[]
  frames: FrameStats | null
  memory: MemoryStats | null
  analysis: Analysis | null
  /** Who wrote the verdict: "heuristic" (the rules) or a model's name. */
  analysis_meta?: { model: string | null; created: string } | null
  summary?: SummaryMeta | null
  meta: RunDetails
  /** The hosted copy's recording of the run; absent on the laptop. */
  state?: RecordingState | null
  /** Why measuring failed, when it did. */
  failure?: string | null
  recorded_by_name?: string | null
  recorded_by_email?: string | null
  recorded_at?: string | null
  /** The measuring code's version the run's numbers came from. */
  measurement_version?: string | null
  excluded_by?: string | null
  excluded_at?: string | null
  excluded_reason?: string | null
}

/** Where a laptop run was recorded: the hosted copy's id for it, and its address. */
export interface RecordedTo {
  hosted_id: number
  url: string
  at: string
  /** The hosted copy already had this trace. */
  duplicate: boolean
}

/** A recorded run on the hosted copy: waiting to be measured, measured, or failed. */
export type RecordingState = 'processing' | 'measured' | 'failed'

export type Platform = 'android' | 'ios'

/** A main-thread stall: microhang 100-250 ms, hang 250 ms or more (Apple's terms). */
export interface HangEvent {
  start_ms: number
  dur_ms: number
  kind: 'hang' | 'microhang'
  screen: string | null
}

export interface ResolvedFrame {
  fn: string | null
  file: string | null
  line: number | null
  col: number | null
  in_app: boolean
  resolved: boolean
  raw: string
}

export interface JsErrorEvent {
  id: string
  start_ms: number
  name: string
  source: 'global' | 'promise' | 'boundary' | 'manual'
  fatal: boolean
  screen: string | null
  message: string | null
  stack: string | null
  component_stack: string | null
  has_record: boolean
  /** From /api/stability only: the stack resolved against the build's source map. */
  frames?: ResolvedFrame[] | null
  symbolicated?: boolean
  fingerprint?: string
}

export interface AnrEvent {
  id: string
  start_ms: number
  /** The trace processor's type, e.g. INPUT_DISPATCHING_TIMEOUT. */
  type: string
  /** The type in plain words. */
  type_label: string
  /** The system's reason line. */
  subject: string | null
  /** The timeout behind it, in ms, when known. */
  dur_ms: number | null
  screen: string | null
  /** The longest main-thread slice in the window before the ANR. */
  main_thread: { name: string; dur_ms: number } | null
}

export interface CrashEvent {
  /** Null on iOS, where the recording says only that the process crashed. */
  start_ms: number | null
  kind: 'java' | 'native' | 'ios' | 'unknown'
  /** The exception class or signal name. */
  signature: string
  message: string | null
  /** The whole crash log: stack or tombstone. */
  log: string | null
  screen: string | null
  pid: number | null
}

export interface Stability {
  hangs: {
    count: number
    microhangs: number
    longest_ms: number | null
    total_ms: number
    rate_s_per_hr: number | null
    session_s: number
    startup: { count: number; microhangs: number; longest_ms: number | null }
    per_screen: Record<string, { count: number; longest_ms: number }>
    events: HangEvent[]
    source: string
  }
  errors: {
    js: number
    js_fatal: number
    by_name: Record<string, number>
    by_source: Record<string, number>
    per_screen: Record<string, number>
    events: JsErrorEvent[]
    /** From /api/stability only: the map the stacks were resolved against. */
    source_map?: string | null
  }
  /** Absent for runs recorded before F-028. */
  anrs?: {
    measured: boolean
    count: number | null
    by_type: Record<string, number>
    per_screen: Record<string, number>
    events: AnrEvent[]
  }
  crash: { crashed: boolean; reason: string | null; measured?: boolean; count?: number | null; events?: CrashEvent[] }
}

export interface Benchmark {
  scope: string
  run_id: number
  platform?: Platform
  note: string | null
  set_at: string
  label: string | null
  ts: string
  device: string | null
  path_kind: string | null
  app_version: string | null
  app_pkg: string | null
}

export type GlobalBudgets = Record<
  | 'time_to_first_camera_frame_ms'
  | 'slow_frame_pct'
  | 'janky_frame_pct'
  | 'peak_rss_mb'
  | 'rss_growth_mb'
  | 'thermal_drift_pct',
  number
>

export interface HistoryPayload {
  runs: Run[]
  step_budgets: Record<string, number>
  global_budgets: GlobalBudgets
  risk_map: Record<string, string>
  benchmarks: Benchmark[]
  metric_direction: Record<string, 'lower' | 'higher'>
  signed_metrics: string[]
  startup_model: {
    critical_path: Record<string, string[]>
    deferred_steps: string[]
    step_runtime: Record<string, string>
    /** What each step covers, in plain words (swagperf/budgets.py STEP_DESCRIPTIONS). */
    step_descriptions: Record<string, string>
  }
}

export interface DevicePackage {
  pkg: string
  name: string
  role: string
  installed: boolean
  instrumented: boolean
  in_catalogue: boolean
  version?: string
  /** iOS: the installed build, which decides whether it can be captured. */
  build?: { build_type: 'release' | 'debug'; version_name?: string; version_code?: string; js_bundle?: string | null }
}

export interface Simulator {
  udid: string
  name: string
  state: string
  os_version: string | null
}

export type DevicePayload =
  | { connected: false; error?: string; platform?: Platform; simulators?: Simulator[] }
  | {
      connected: true
      platform?: Platform
      /** iOS: the booted simulator. */
      udid?: string
      simulator?: boolean
      simulators?: Simulator[]
      serial: string
      model: string
      release: string
      sdk?: string
      packages: DevicePackage[]
      health?: { battery_pct: number | null; battery_temp_c: number | null; perfetto_version: string | null }
      devices?: string[]
      /** What can run on the device now: one profiler at a time. */
      profilers?: {
        flashlight_runner: RunnerStatus
        /** Other tools using the kernel trace buffer, by name. */
        other_profilers: string[]
        perfetto_recording: boolean
      }
      [k: string]: unknown
    }

export interface JobLogLine {
  t: number
  text: string
}

export interface Job<R = Record<string, unknown>> {
  id: string
  kind?: string
  state: 'queued' | 'running' | 'done' | 'error'
  log: JobLogLine[]
  error?: string
  result?: R
  /** The AI-summary job a capture started when its switch was on (F-023). */
  summary_job?: string
}

export interface ManualStatus {
  device: boolean
  serial?: string
  recording: boolean
}

export interface LiveEvent {
  kind: 'screen' | 'action' | 'nav' | 'step'
  name: string
  at_ms: number
  duration_ms: number | null
  open_ended: boolean
  screen_kind?: string
  screen_kind_label?: string
  parent?: string | null
  step?: string | null
}

export interface LivePayload {
  recording: boolean
  events: LiveEvent[]
  counts: Partial<Record<LiveEvent['kind'], number>>
  current_screen?: string | null
  current_screen_kind?: string | null
  total?: number
  truncated?: boolean
  note?: string
  mode?: string
  read_mb?: number
  remote_mb?: number | null
  poll_s?: number
}

export interface JankSplit {
  frames: number
  late: number
  app: number
  system: number
  dropped: number
  buffer_stuffing: number
  other: number
  app_jank_pct: number | null
  late_pct: number | null
}

export interface ScreenVisit {
  route: string
  kind: string
  kind_label: string
  parent: string | null
  step: string | null
  start_ms: number
  duration_ms: number
  open_ended: boolean
  cpu_ms: number | null
  cpu_pct_of_wall: number | null
  rss: { min_mb: number; peak_mb: number; delta_mb: number } | null
  frames: number
  slow_frames: number
  slow_frame_pct: number | null
  depth: number
  stack: string[]
  beneath: string[]
}

export interface ScreenSummary {
  route: string
  kind: string
  kind_label: string
  parent: string | null
  step: string | null
  visits: number
  total_ms: number
  /** null when the trace has no scheduler data (unmeasured). */
  total_cpu_ms: number | null
  worst_ms: number
  frames: number
  slow_frames: number
  slow_frame_pct: number | null
  peak_rss_mb: number | null
  max_rss_delta_mb: number | null
  depths: number[]
  depth_label: string | null
  jank: JankSplit | null
  visit_list: (Pick<ScreenVisit, 'start_ms' | 'duration_ms' | 'cpu_ms' | 'cpu_pct_of_wall' | 'open_ended' | 'depth' | 'stack' | 'beneath' | 'slow_frame_pct'> & {
    index: number
    peak_rss_mb: number | null
    rss_delta_mb: number | null
    outlier: Record<string, boolean>
  })[]
  stats: Record<string, { mean: number | null; stdev: number | null; min: number | null; max: number | null }>
}

export interface StackDepthRow {
  depth: number
  visits: number
  total_ms: number
  /** null when the trace has no scheduler data (unmeasured). */
  total_cpu_ms: number | null
  mean_cpu_pct: number | null
  peak_rss_mb: number | null
  routes: [string, number][]
  beneath: [string, number][]
}

export interface Transition {
  transition: string
  from: string | null
  to: string | null
  count: number
  median_ms: number | null
  max_ms: number | null
  total_ms: number | null
}

export interface ActionRow {
  action: string
  count: number
  total_ms: number | null
  max_ms: number | null
  mean_ms: number | null
}

export type ScreensPayload =
  | { instrumented: false; note?: string; screens: []; screen_summary: []; actions: []; navigations: [] }
  | {
      instrumented: true
      screens: ScreenVisit[]
      screen_summary: ScreenSummary[]
      stack_summary: StackDepthRow[]
      max_depth: number
      timeline: { rss: [number, number][]; cpu: [number, number][]; cpu_measured?: boolean; bucket_ms: number }
      actions: ActionRow[]
      action_events: { at_ms: number; action: string; screen: string | null }[]
      navigations: Transition[]
    }

export interface StressSession {
  id: number
  seq: number
  run_id: number | null
  state: string
  error: string | null
  ttid_ms: number | null
  slow_pct?: number | null
  peak_rss_mb?: number | null
  run_label?: string | null
  run_ts?: string | null
}

export interface SpreadStats {
  n: number
  min: number
  max: number
  mean: number
  median: number
  p90: number
  stdev: number
  spread_pct: number
}

export interface StressTest {
  platform?: Platform
  id: number
  ts: string
  app_pkg: string | null
  device: string | null
  label: string | null
  sessions_requested: number
  cold: number
  duration_ms: number | null
  state: string
  error: string | null
  finished: string | null
  completed?: number
  failed?: number
  sessions?: StressSession[]
  stats?: Record<string, SpreadStats | null>
}

export type DiffVerdict = 'better' | 'worse' | 'same'

export interface CompareMetric {
  metric: string
  value: number | null
  base_value: number | null
  delta: number | null
  delta_pct: number | null
  direction: 'lower' | 'higher'
  signed: boolean
  verdict: DiffVerdict | null
}

export interface CompareStep {
  step: string
  dur_ms: number | null
  base_dur_ms: number | null
  budget_ms: number | null
  /** Set when the step exists in only one of the two runs. */
  only_in: 'run' | 'base' | null
  delta_ms: number | null
  delta_pct: number | null
  verdict: DiffVerdict | null
  children: { name: string; dur_ms: number | null; base_dur_ms: number | null; delta_ms: number | null; delta_pct: number | null }[]
}

export interface RunMeta {
  id: number
  ts: string
  label: string | null
  git_sha: string | null
  app_version: string | null
  device: string | null
  path_kind: string
}

export interface ComparePayload {
  run: RunMeta
  base: RunMeta
  /** Same startup path: a cold start is not comparable with a warm one. */
  comparable: boolean
  same_device: boolean
  metrics: CompareMetric[]
  steps: CompareStep[]
  summary: Record<DiffVerdict, number>
}

// ---------------------------------------------------------------- Trend (F-026)
/** One version on one device: the median of its runs, or a gap. */
export interface TrendPoint {
  version: string
  value: number | null
  n: number
  run_ids: number[]
}

export interface TrendSeries {
  device: string
  /** A top-line metric key (ttff_ms, janky_pct, ...) or a launch step (step:...). */
  metric: string
  /** Set only when a device has both kinds of startup (derived and instrumented). */
  kind: 'derived' | 'instrumented' | null
  /** What startup measured on this line: time to initial display or to first camera frame. */
  startup_metric: string | null
  /** Its North Star target, when one applies. */
  target: number | null
  points: TrendPoint[]
}

export interface TrendPayload {
  app: string | null
  path: string
  platform: Platform
  /** Oldest first: by build number, else by version name. */
  versions: { key: string; name: string | null; build: number | string | null; label: string; runs: number }[]
  /** Runs with no app version recorded; not plotted. */
  unversioned: number
  /** Most runs first. */
  devices: { name: string; label: string; simulator: boolean; runs: number }[]
  /** Launch steps in the order they happen. */
  steps: string[]
  series: TrendSeries[]
  /** Each device's pinned benchmark (never a simulator's). */
  benchmarks: Record<string, { run_id: number; device: string | null; derived: boolean; version: string | null; values: Record<string, number> }>
  /** Why a derived startup has no North Star target (B-010). */
  startup_target_reason?: string | null
}

// ---------------------------------------------------------------- Flashlight

/** Whether Flashlight can run on the machine serving the dashboard. */
export type RunnerStatus = { ready: true; version: string } | { ready: false; reason: string }

export interface AuditMetrics {
  cpu_pct: number | null
  fps: number | null
  ram_mb: number | null
  runtime_ms: number | null
  high_cpu_s: number | null
}

export interface ThreadCpu {
  name: string
  cpu_pct: number | null
  /** What the thread is, in plain words, when its name says (swagperf/threads.py). */
  description?: string
}

/** The threads a hybrid Compose + React Native app is read by. */
export interface KeyThreads {
  ui: ThreadCpu | null
  render: ThreadCpu | null
  js: ThreadCpu | null
  native_modules: ThreadCpu | null
}

export interface RangeStat {
  minMaxRange: [number, number]
  deviationRange: [number, number]
  variationCoefficient: number
}

export interface AuditIteration extends Partial<AuditMetrics> {
  index: number
  status: 'SUCCESS' | 'FAILURE'
  retried: boolean
  key_threads: KeyThreads | null
}

/** One point of the average iteration, 500 ms apart. */
export interface AuditPoint {
  t_ms: number
  cpu_pct: number | null
  ui_pct: number | null
  js_pct: number | null
  ram_mb: number | null
  fps: number | null
}

/** Everything Flashlight's reporter says about an audit (flashlight/summary.js). */
export interface AuditSummary {
  flashlight_version: string
  title: string
  status: string
  iterations_run: number
  successful: number
  failed: number
  failure: string | null
  refresh_rate: number | null
  score: number | null
  metrics: AuditMetrics | null
  key_threads: KeyThreads | null
  threads: ThreadCpu[]
  stats: { cpu: RangeStat; fps?: RangeStat; ram?: RangeStat; runtime: RangeStat } | null
  iterations: AuditIteration[]
  series: AuditPoint[]
}

export interface Audit {
  id: number
  ts: string
  app_pkg: string
  app_name: string
  app_role: string | null
  device: string | null
  label: string | null
  iterations: number
  duration_ms: number
  state: 'running' | 'done' | 'error' | 'interrupted'
  error: string | null
  finished: string | null
  results_path: string | null
  flashlight_version: string | null
  score: number | null
  cpu_pct: number | null
  ram_mb: number | null
  fps: number | null
  meta: Record<string, unknown> | null
  /** In a list, only the headline parts; the detail call has all of it. */
  summary: Partial<AuditSummary> | null
}

/** App size (swagperf/appsize.py): one reading per installed build of an app
 *  on one phone. Install size is the APK files on the phone; parts are their
 *  stored bytes, so they add up to it. */
export interface SizeReading {
  id: number
  first_seen: string
  platform: Platform
  app_pkg: string
  device: string | null
  version_name: string | null
  version_code: number | null
  install_bytes: number
  js_bytes: number | null
  js_hermes: boolean | null
  hbc_source_hash: string | null
}

export interface SizeHistoryRow extends SizeReading {
  previous_id: number | null
  /** Change against the build before it on this phone; null for the first. */
  delta_bytes: number | null
  js_delta_bytes: number | null
  parts: Record<string, number>
}

export interface SizeHistory {
  app_pkg: string
  platform: Platform
  device: string | null
  devices: string[]
  /** Newest first. */
  readings: SizeHistoryRow[]
}

export type SizeStatus = 'first' | 'new' | 'removed' | 'grew' | 'shrank' | 'same'

export interface SizeChange {
  name: string
  bytes: number
  prev: number | null
  delta: number | null
  pct: number | null
  status: SizeStatus
}

export interface SizeDetail {
  reading: SizeReading
  previous: SizeReading | null
  summary: { delta_bytes: number | null; js_delta_bytes: number | null; previous_id: number | null }
  files: SizeChange[]
  parts: SizeChange[]
  entries: SizeChange[]
  bundle: { entry: string; bytes: number; hermes: boolean; hbc_source_hash: string | null } | null
  /** Null when the bundle has no archived map (or is not Hermes). */
  js: {
    map: string
    packages: SizeChange[]
    files: { source: string; package: string; bytes: number }[]
    unattributed: { name: string; bytes: number }[]
    attributed_bytes: number
    previous_has_map: boolean
  } | null
}
