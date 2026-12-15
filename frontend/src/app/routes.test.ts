import { describe, expect, it } from 'vitest'
import { lanePath, toLane } from './profiler'
import { isHosted } from '@/api/client'
import { homeOf, MOVED_PATHS, SCREENS, screenByPath, screensFor, screensOf } from './routes'

describe('lanes', () => {
  it('gives the iOS lane the trace screens under /ios, without manual sessions or app size', () => {
    const ios = screensFor('ios')
    expect(ios.map((x) => x.page)).toEqual(screensFor('perfetto').filter((x) => x.id !== 'manual' && x.id !== 'size').map((x) => x.id))
    expect(ios.every((x) => x.path.startsWith('/ios/'))).toBe(true)
    expect(homeOf('ios')).toBe('/ios/overview')
    expect(screenByPath('/ios/memory').profiler).toBe('ios')
    expect(screenByPath('/memory').profiler).toBe('perfetto')
  })

  it('keeps links in the lane in view', () => {
    expect(lanePath('ios', '/steps?focus=step:pre_main')).toBe('/ios/steps?focus=step:pre_main')
    expect(lanePath('ios', '/ios/history')).toBe('/ios/history')
    expect(lanePath('ios', '/flashlight/audits')).toBe('/flashlight/audits')
    expect(lanePath('perfetto', '/history')).toBe('/history')
    expect(toLane('/ios/memory', 'perfetto')).toBe('/memory')
    expect(toLane('/memory', 'ios')).toBe('/ios/memory')
  })
})

describe('crashes & ANRs', () => {
  it('replaces Stability in both trace lanes', () => {
    expect(screenByPath('/crashes')).toMatchObject({ id: 'crashes', label: 'Crashes & ANRs', profiler: 'perfetto' })
    expect(screenByPath('/ios/crashes')).toMatchObject({ page: 'crashes', profiler: 'ios' })
    expect(SCREENS.some((x) => x.path.endsWith('/stability'))).toBe(false)
  })

  it('sends old Stability links to a screen that exists', () => {
    expect(MOVED_PATHS).toEqual({ '/stability': '/crashes', '/ios/stability': '/ios/crashes' })
    for (const to of Object.values(MOVED_PATHS)) expect(SCREENS.some((x) => x.path === to)).toBe(true)
  })
})

describe('hangs moved to Frame pacing', () => {
  it('says so where readers look for them', () => {
    expect(screenByPath('/frames').hint).toMatch(/hangs/i)
    expect(screenByPath('/ios/frames').hint).toMatch(/hangs/i)
    expect(screenByPath('/crashes').hint).toMatch(/hangs are on Frame pacing/i)
  })
})

describe('the hosted copy (SPEC-PAY-0089/AC-5)', () => {
  it('is told by its build', () => {
    expect(isHosted({ VITE_SWAGPERF_MODE: 'hosted' })).toBe(true)
    expect(isHosted({})).toBe(false)
  })

  it('shows and routes no screen that starts a capture, stress run, manual session or audit', () => {
    const ids = screensOf(true).map((x) => x.id)
    for (const id of ['capture', 'manual', 'audit-run', 'ios-capture']) expect(ids).not.toContain(id)
    expect(screensOf(true).some((x) => x.group === 'RUN')).toBe(false)
  })

  it('still shows recorded stress runs and audits, among the data', () => {
    const hosted = screensOf(true)
    expect(hosted.find((x) => x.id === 'stress')?.group).toBe('DATA')
    expect(hosted.map((x) => x.id)).toEqual(expect.arrayContaining(['history', 'audits', 'ios-stress']))
  })

  it('leaves the laptop as it is', () => {
    expect(screensOf(false)).toEqual(SCREENS)
  })
})
