import { describe, expect, it } from 'vitest'
import { PROFILERS, lanePath, toLane } from './profiler'
import { homeOf, MOVED_PATHS, SCREENS, screenByPath, screensFor } from './routes'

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

describe('the Killcam lane', () => {
  // SPEC-SWAGPAYAPP-0160/AC-14
  it('is its own lane with one screen, listed in the profiler switch', () => {
    expect(screensFor('killcam').map((x) => x.path)).toEqual(['/killcam'])
    expect(homeOf('killcam')).toBe('/killcam')
    expect(screenByPath('/killcam')).toMatchObject({ id: 'killcam', profiler: 'killcam' })
    expect(PROFILERS.map((x) => x.value)).toContain('killcam')
  })

  it('is not a trace lane: no iOS or Android counterpart, and its links stay put', () => {
    expect(lanePath('ios', '/killcam')).toBe('/killcam')
    expect(screensFor('ios').some((x) => x.path.includes('killcam'))).toBe(false)
    expect(screensFor('perfetto').some((x) => x.path.includes('killcam'))).toBe(false)
  })
})
