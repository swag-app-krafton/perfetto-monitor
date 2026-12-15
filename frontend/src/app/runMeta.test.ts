import { describe, expect, it } from 'vitest'
import type { Run, RunDetails } from '@/api/types'
import { appSummary, asText, deviceSummary, recorder, recordingState, runKind, sections } from './runMeta'

const empty: RunDetails = { device: {}, app: {}, state: {}, trace: {}, sources: [] }
const run = { id: 81, ts: '2026-09-23T07:24:00+00:00', label: 'manual-session', path_kind: 'cold', derived: 1, device: 'V2514', app_pkg: 'com.swag.pay', analysis: null } as unknown as Run

describe('run summaries', () => {
  it('names the kind of run from how it was recorded', () => {
    expect(runKind(run)).toBe('Manual session')
    expect(runKind({ ...run, label: 'stress3-s07' })).toBe('Stress test #3, session 7')
    expect(runKind({ ...run, label: 'cold-capture' })).toBe('Dashboard capture')
    expect(runKind({ ...run, label: 'PR-4821' })).toBe('Label: PR-4821')
  })

  it('summarises the device as recorded, without repeating the maker', () => {
    expect(deviceSummary({ ...empty, device: { manufacturer: 'vivo', model: 'V2514', android_release: '16' } }, null)).toBe('vivo V2514 · Android 16')
    expect(deviceSummary({ ...empty, device: { manufacturer: 'Google', model: 'Google Pixel 8' } }, null)).toBe('Google Pixel 8')
    expect(deviceSummary(empty, 'V2514')).toBe('V2514')
  })

  it('says when the app version was not recorded', () => {
    expect(appSummary({ ...empty, app: { name: 'Swag Pay', version_name: '2.3.1', version_code: 231 } }, null)).toBe('Swag Pay 2.3.1 (231)')
    expect(appSummary(empty, 'Swag Pay')).toBe('Swag Pay · version not recorded')
  })
})

describe('run detail sections', () => {
  it('lists every field, leaving unrecorded ones empty for the list to mark', () => {
    const secs = sections(run, empty)
    expect(secs.map((s) => s.title)).toEqual(['Run', 'App', 'Device', 'Device state', 'Trace'])
    const app = secs.find((s) => s.title === 'App')!
    expect(app.items.find((i) => i.term === 'Build number')!.value).toBeUndefined()
  })

  it('copies only what was recorded', () => {
    const text = asText(run, { ...empty, app: { version_name: '2.3.1', version_code: 231 } })
    expect(text).toContain('Version: 2.3.1')
    expect(text).toContain('Build number: 231')
    expect(text).not.toContain('Git SHA')
  })
})

describe('iOS runs', () => {
  const ios = { ...run, platform: 'ios', simulator: true } as unknown as Run
  const details: RunDetails = {
    ...empty,
    device: { platform: 'ios', model: 'iPhone 17', os_version: '27.0', simulator: true },
    host: { chip: 'Apple M5 Pro', macos: '27.0' },
    state: { host_power: 'ac', host_load_1m: 1.13 },
  }

  it('summarises a simulator run with the Mac it ran on', () => {
    expect(deviceSummary(details, null)).toBe('iPhone 17 · iOS 27.0 · Simulator on Apple M5 Pro')
    expect(deviceSummary({ ...details, device: { platform: 'ios', model: 'iPhone 17 Pro', os_version: '27.0' }, host: {} }, null)).toBe('iPhone 17 Pro · iOS 27.0')
  })

  it("lists the Mac's state for a simulator run", () => {
    const secs = sections(ios, details)
    expect(secs.map((s) => s.title)).toEqual(['Run', 'App', 'Device', 'Device state', 'Mac', 'Trace'])
    const mac = secs.find((s) => s.title === 'Mac')!
    expect(mac.items.find((i) => i.term === 'Chip')!.value).toBe('Apple M5 Pro')
    expect(mac.items.find((i) => i.term === 'Power')!.value).toBe('Mains')
    expect(secs.find((s) => s.title === 'Run')!.items.find((i) => i.term === 'Steps from')!.value).toContain('iOS')
  })
})


describe('a recorded run on the hosted copy', () => {
  // SPEC-PAY-0089/AC-10, AC-12, AC-14
  const hosted = {
    ...run,
    state: 'measured',
    recorded_by_name: 'Asha Rao',
    recorded_by_email: 'asha@example.com',
    recorded_at: '2026-12-15T09:30:00+00:00',
    measurement_version: '3f9a2c1b7d4e',
  } as unknown as Run

  it('names who recorded it and when', () => {
    expect(recorder(hosted)).toBe('Asha Rao <asha@example.com>')
    expect(recorder({ ...hosted, recorded_by_name: null } as unknown as Run)).toBe('asha@example.com')
    expect(recorder(run)).toBeNull()
  })

  it('says a run is still being measured, or why it failed', () => {
    expect(recordingState({ ...hosted, state: 'processing' } as unknown as Run)).toEqual({ word: 'Processing', tone: 'neutral', detail: 'Being measured. Its numbers appear when measuring ends.' })
    expect(recordingState({ ...hosted, state: 'failed', failure: 'The trace was lost before it was measured: record it again.' } as unknown as Run)).toEqual({
      word: 'Failed',
      tone: 'fail',
      detail: 'The trace was lost before it was measured: record it again.',
    })
    expect(recordingState(hosted)).toEqual({ word: 'Measured', tone: 'pass', detail: null })
    expect(recordingState(run)).toBeNull()
  })

  it('lists the recording, with the measurement version, after the run', () => {
    const secs = sections(hosted, empty)
    expect(secs.map((s) => s.title)).toEqual(['Run', 'Recording', 'App', 'Device', 'Device state', 'Trace'])
    const rec = secs.find((s) => s.title === 'Recording')!
    const value = (term: string) => rec.items.find((i) => i.term === term)?.value
    expect(value('Recorded by')).toBe('Asha Rao <asha@example.com>')
    expect(value('State')).toBe('Measured')
    expect(value('Measurement version')).toBe('3f9a2c1b7d4e')
    // SPEC-PAY-0089 D1: the hosted verdict is always the rules', whatever gave the laptop's.
    expect(value('Verdict from')).toBe("The rules. The hosted copy never asks a model, so a verdict a model gave on the laptop is not kept here.")
    const failed = sections({ ...hosted, state: 'failed', failure: 'No steps' } as unknown as Run, empty).find((s) => s.title === 'Recording')!
    expect(failed.items.find((i) => i.term === 'State')!.value).toBe('Failed: No steps')
  })

  it('leaves the recording out for a laptop run', () => {
    expect(sections(run, empty).map((s) => s.title)).not.toContain('Recording')
  })
})
