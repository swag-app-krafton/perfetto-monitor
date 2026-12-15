/** The navigation model. The sidebar, page header and routes are all derived
 *  from this one table, so adding a screen is one entry here plus a component. */

import { isHosted } from '@/api/client'
import type { Profiler } from './store'

export type NavGroup = 'ANALYSE' | 'RUN' | 'DATA'

export interface ScreenDef {
  id: string
  path: string
  label: string
  /** Two-letter code shown in the collapsed rail. */
  code: string
  group: NavGroup
  hint: string
  /** The profiler whose runs the screen shows; the sidebar lists one profiler's screens. */
  profiler: Profiler
  /** The page component, when it differs from `id` (the iOS lane reuses the trace pages). */
  page?: string
  /** Top-bar controls that don't apply to the screen, so it hides them
   *  (Trend spans every version, run and date). */
  ignores?: ('version' | 'run' | 'range')[]
}

const TRACE_SCREENS: ScreenDef[] = [
  { id: 'overview', path: '/overview', label: 'Overview', code: 'OV', group: 'ANALYSE', hint: 'The run in view against the pinned benchmark, or the run before it.', profiler: 'perfetto' },
  { id: 'startup', path: '/startup', label: 'Startup', code: 'ST', group: 'ANALYSE', hint: 'Time to initial display, critical-path composition and the ordering constraint.', profiler: 'perfetto' },
  { id: 'frames', path: '/frames', label: 'Frame pacing', code: 'FP', group: 'ANALYSE', hint: 'Slow and janky frames, hangs, and whether the device throttled.', profiler: 'perfetto' },
  { id: 'memory', path: '/memory', label: 'Memory', code: 'ME', group: 'ANALYSE', hint: 'Peak RAM and growth across the session.', profiler: 'perfetto' },
  { id: 'steps', path: '/steps', label: 'Steps', code: 'SP', group: 'ANALYSE', hint: 'Every startup step against its trailing baseline, with child slices.', profiler: 'perfetto' },
  { id: 'screens', path: '/screens', label: 'Screens', code: 'SC', group: 'ANALYSE', hint: "Per-screen CPU and RAM from the app's own screen markers.", profiler: 'perfetto' },
  { id: 'trend', path: '/trend', label: 'Trend', code: 'TR', group: 'ANALYSE', hint: 'Each metric across app versions, a line per device, with its pinned benchmark dotted.', profiler: 'perfetto', ignores: ['version', 'run', 'range'] },
  { id: 'crashes', path: '/crashes', label: 'Crashes & ANRs', code: 'CR', group: 'ANALYSE', hint: 'JS exceptions, ANRs and crashes: when, on which screen, with the stack or crash log. Hangs are on Frame pacing.', profiler: 'perfetto' },
  { id: 'size', path: '/size', label: 'App size', code: 'AS', group: 'ANALYSE', hint: 'Installed size and JS bundle of each build, by part and by JS package, each marked against the build before it.', profiler: 'perfetto', ignores: ['version', 'run', 'range'] },
  { id: 'capture', path: '/capture', label: 'Capture', code: 'CA', group: 'RUN', hint: 'Profile an app installed on the connected device.', profiler: 'perfetto' },
  { id: 'stress', path: '/stress', label: 'Stress', code: 'SS', group: 'RUN', hint: 'Repeat cold starts to separate a real regression from noise.', profiler: 'perfetto' },
  { id: 'manual', path: '/manual', label: 'Manual', code: 'MA', group: 'RUN', hint: 'Drive the app by hand while it is traced, then analyse.', profiler: 'perfetto' },
  { id: 'compare', path: '/compare', label: 'Compare', code: 'CO', group: 'DATA', hint: 'Diff a run against the pinned benchmark or another run.', profiler: 'perfetto' },
  { id: 'history', path: '/history', label: 'History', code: 'HI', group: 'DATA', hint: 'Every recorded run. Pin a benchmark here.', profiler: 'perfetto' },
]

// Flashlight's own lane.
const FLASHLIGHT_SCREENS: ScreenDef[] = [
  { id: 'audit', path: '/flashlight/audit', label: 'Audit', code: 'AU', group: 'ANALYSE', profiler: 'flashlight', hint: "The audit in view: Flashlight's score, CPU by thread, RAM and FPS across its cold starts." },
  { id: 'audit-run', path: '/flashlight/run', label: 'Run audit', code: 'RA', group: 'RUN', profiler: 'flashlight', hint: "Measure an app's cold start with Flashlight, several times over." },
  { id: 'audits', path: '/flashlight/audits', label: 'Audits', code: 'AL', group: 'DATA', profiler: 'flashlight', hint: "Every Flashlight audit. Flashlight's numbers are its own and are never compared with Perfetto runs." },
]

// The iOS lane: the trace screens again, reading iOS runs (Instruments
// recordings converted to Perfetto traces). Manual sessions are not on iOS yet.
const IOS_HINTS: Record<string, string> = {
  frames: 'Slow and janky frames, and hangs. Frames are not measured on the iOS Simulator, which supports none of Instruments\' frame instruments; hangs are.',
  capture: 'Profile an app installed on the booted iOS Simulator.',
  stress: 'Repeat cold starts on the simulator to separate a real change from noise.',
}
// App size reads installed APKs over adb, so it has no iOS lane either.
const IOS_SCREENS: ScreenDef[] = TRACE_SCREENS.filter((x) => x.id !== 'manual' && x.id !== 'size').map((x) => ({
  ...x,
  id: `ios-${x.id}`,
  path: `/ios${x.path}`,
  profiler: 'ios' as const,
  page: x.id,
  hint: IOS_HINTS[x.id] ?? x.hint,
}))

const ALL_SCREENS: ScreenDef[] = [...TRACE_SCREENS, ...IOS_SCREENS, ...FLASHLIGHT_SCREENS]

// The screens whose only purpose is to start a capture on this machine's devices.
const STARTS_A_CAPTURE = new Set(['capture', 'manual', 'audit-run', 'ios-capture'])

/** The screens of the laptop, or of the hosted copy, which captures nothing: no
 *  screen that starts one, and Stress (its recorded stress runs) among the data. */
export const screensOf = (hosted: boolean): ScreenDef[] =>
  hosted
    ? ALL_SCREENS.filter((x) => !STARTS_A_CAPTURE.has(x.id)).map((x) => (x.group === 'RUN' ? { ...x, group: 'DATA' as const } : x))
    : ALL_SCREENS

export const SCREENS: ScreenDef[] = screensOf(isHosted())

/** Old addresses of moved screens. Copilot answers, analyst findings and
 *  issue files keep linking to them. */
export const MOVED_PATHS: Record<string, string> = { '/stability': '/crashes', '/ios/stability': '/ios/crashes' }

export const GROUPS: NavGroup[] = ['ANALYSE', 'RUN', 'DATA']

export const screenByPath = (pathname: string) =>
  SCREENS.find((s) => pathname === s.path || pathname.startsWith(s.path + '/')) ?? SCREENS[0]!

export const screensFor = (profiler: Profiler) => SCREENS.filter((x) => x.profiler === profiler)

/** Where a profiler opens: its first screen. */
export const homeOf = (profiler: Profiler) => screensFor(profiler)[0]!.path
