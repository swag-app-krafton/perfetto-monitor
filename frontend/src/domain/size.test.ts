import { describe, expect, it } from 'vitest'
import type { SizeChange, SizeHistoryRow } from '@/api/types'
import { changeText, fmtBytes, groupParts, PART_GROUPS, stackRows, versionLabel } from './size'

const row = (over: Partial<SizeChange>): SizeChange => ({ name: 'x', bytes: 0, prev: null, delta: null, pct: null, status: 'first', ...over })

const reading = (id: number, install: number, parts: Record<string, number>, over: Partial<SizeHistoryRow> = {}): SizeHistoryRow => ({
  id,
  first_seen: '2026-10-07T10:00:00+00:00',
  platform: 'android',
  app_pkg: 'com.swag.pay',
  device: 'V2514',
  version_name: `1.0.${id}`,
  version_code: id,
  install_bytes: install,
  js_bytes: null,
  js_hermes: null,
  hbc_source_hash: null,
  previous_id: null,
  delta_bytes: null,
  js_delta_bytes: null,
  parts,
  ...over,
})

describe('fmtBytes', () => {
  it('uses decimal units, as Android shows sizes', () => {
    expect(fmtBytes(110_640_000)).toBe('110.64 MB')
    expect(fmtBytes(1_186_192)).toBe('1.19 MB')
    expect(fmtBytes(53_480)).toBe('53.48 KB')
    expect(fmtBytes(99)).toBe('99 B')
    expect(fmtBytes(null)).toBe('–')
  })
})

describe('changeText', () => {
  it('marks an increase and a decrease with their size and percent', () => {
    expect(changeText(row({ status: 'grew', delta: 1_200_000, pct: 1.1 }))).toBe('▲ +1.20 MB (+1.1%)')
    expect(changeText(row({ status: 'shrank', delta: -4000, pct: -2 }))).toBe('▼ −4.00 KB (−2.0%)')
  })
  it('signs a tiny percent by the change, never "−0.0%"', () => {
    expect(changeText(row({ status: 'grew', delta: 320, pct: 0 }))).toBe('▲ +320 B (+<0.1%)')
  })
  it('names new, removed, unchanged and first builds', () => {
    expect(changeText(row({ status: 'new' }))).toBe('new')
    expect(changeText(row({ status: 'removed', prev: 5000 }))).toBe('removed (was 5.00 KB)')
    expect(changeText(row({ status: 'same', delta: 0 }))).toBe('no change')
    expect(changeText(row({ status: 'first' }))).toBe('–')
  })
})

describe('groupParts', () => {
  it('folds every ABI into native, and assets, resources and other into the rest', () => {
    expect(groupParts({ 'native:arm64-v8a': 10, 'native:x86': 5, dex: 3, resources: 2, other: 1, 'js bundle': 4, assets: 6 })).toEqual({
      native: 15,
      dex: 3,
      'js bundle': 4,
      rest: 9,
    })
  })
  it('uses three validated colours and none for the rest (T-006)', () => {
    expect(PART_GROUPS.map((g) => g.key)).toEqual(['native', 'dex', 'js bundle', 'rest'])
    expect(PART_GROUPS.map((g) => g.color).filter(Boolean)).toEqual(['var(--c1)', 'var(--c2)', 'var(--c3)'])
    expect(PART_GROUPS.find((g) => g.key === 'rest')?.color).toBeUndefined()
  })
})

describe('stackRows', () => {
  it('draws one bar per build, newest at the top', () => {
    const rows = stackRows([
      reading(2, 1500, { dex: 1000, 'native:x86': 500 }, { delta_bytes: 500, previous_id: 1 }),
      reading(1, 1000, { dex: 1000 }),
    ], 2)
    expect(rows.map((r) => r.label)).toEqual(['1.0.2', '1.0.1'])
    expect(rows[0]!.bold).toBe(true)
    expect(rows[0]!.totalText).toBe('1.50 KB')
    expect(rows[1]!.totalText).toBe('1.00 KB')
    expect(rows[0]!.segments.map((s) => s.key)).toEqual(['native', 'dex'])
  })
})

describe('versionLabel', () => {
  it('reads name and code, and says when either is missing', () => {
    expect(versionLabel({ version_name: '1.0.1-dryrun', version_code: 1 })).toBe('1.0.1-dryrun (1)')
    expect(versionLabel({ version_name: null, version_code: null })).toBe('unknown version')
  })
})
