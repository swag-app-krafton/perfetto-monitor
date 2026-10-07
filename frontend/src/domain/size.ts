/** App size: formatting and chart rows for the App size page. The numbers
 *  come from swagperf/appsize.py; nothing here judges them. A reviewer decides
 *  whether an increase matters, so changes are marked, never graded. */
import type { SizeChange, SizeHistoryRow, SizeReading } from '@/api/types'
import type { StackRow } from '@/design'

/** Decimal units, as Android's Settings and the Play Store show sizes. */
export function fmtBytes(n: number | null | undefined): string {
  if (n == null) return '–'
  const a = Math.abs(n)
  for (const [unit, div] of [['GB', 1e9], ['MB', 1e6], ['KB', 1e3]] as const) {
    if (a >= div) return `${(n / div).toFixed(2)} ${unit}`
  }
  return `${n} B`
}

/** A percent change signed by the change itself, so a tiny increase never
 *  reads as "−0.0%". Under 0.05% it reads "<0.1%". */
const pctText = (delta: number, pct: number) => `${delta > 0 ? '+' : '−'}${Math.abs(pct) < 0.05 ? '<0.1' : Math.abs(pct).toFixed(1)}%`

const signedBytes = (d: number) => `${d > 0 ? '+' : '−'}${fmtBytes(Math.abs(d))}`

/** "▲ +1.20 MB (+1.1%)", "new", "removed (was 5.00 KB)", "no change", or "–"
 *  for a first build, which has nothing to be compared with. */
export function changeText(r: Pick<SizeChange, 'status' | 'delta' | 'pct' | 'prev'>): string {
  switch (r.status) {
    case 'first':
      return '–'
    case 'new':
      return 'new'
    case 'removed':
      return `removed (was ${fmtBytes(r.prev)})`
    case 'same':
      return 'no change'
    default: {
      const d = r.delta ?? 0
      const pct = r.pct == null ? '' : ` (${pctText(d, r.pct)})`
      return `${d > 0 ? '▲' : '▼'} ${signedBytes(d)}${pct}`
    }
  }
}

/** The change of a total against the build before it, for a reading that
 *  has no SizeChange row (install size, JS bundle). */
export function totalChange(cur: number | null, delta: number | null): Pick<SizeChange, 'status' | 'delta' | 'pct' | 'prev'> {
  if (delta == null || cur == null) return { status: 'first', delta: null, pct: null, prev: null }
  const prev = cur - delta
  return {
    status: delta > 0 ? 'grew' : delta < 0 ? 'shrank' : 'same',
    delta,
    pct: prev ? (100 * delta) / prev : null,
    prev,
  }
}

/** The groups the install-size bars are drawn in: three categorical colours
 *  and the rest (assets, resources, manifest, signing, zip directory)
 *  uncoloured, which StackedBars draws as "Other". Three, not four: the
 *  dataviz validator puts --c4 too close to --c2 to tell apart (T-006). The
 *  Parts table names every part, assets included. */
export const PART_GROUPS: { key: string; label: string; color?: string }[] = [
  { key: 'native', label: 'Native code (all ABIs)', color: 'var(--c1)' },
  { key: 'dex', label: 'Dex', color: 'var(--c2)' },
  { key: 'js bundle', label: 'JS bundle', color: 'var(--c3)' },
  { key: 'rest', label: 'Assets, resources and other' },
]

export const PART_COLORS: Record<string, string> = Object.fromEntries(PART_GROUPS.filter((g) => g.color).map((g) => [g.key, g.color!]))

export function groupParts(parts: Record<string, number>): Record<string, number> {
  const out: Record<string, number> = {}
  for (const [name, bytes] of Object.entries(parts)) {
    const key = name.startsWith('native:') ? 'native' : name === 'dex' || name === 'js bundle' ? name : 'rest'
    out[key] = (out[key] ?? 0) + bytes
  }
  return out
}

export const versionLabel = (r: Pick<SizeReading, 'version_name' | 'version_code'>) =>
  r.version_name == null && r.version_code == null ? 'unknown version' : `${r.version_name ?? '?'} (${r.version_code ?? '?'})`

/** One stacked bar per build, newest first; the selected build is bold.
 *  Labelled by version name only: the label column is narrow. */
export function stackRows(readings: SizeHistoryRow[], selected: number | null): StackRow[] {
  return readings.map((r) => {
    const g = groupParts(r.parts)
    return {
      id: String(r.id),
      label: r.version_name ?? versionLabel(r),
      bold: r.id === selected,
      segments: PART_GROUPS.filter((pg) => g[pg.key]).map((pg) => ({
        key: pg.key,
        value: g[pg.key]!,
        title: `${pg.label}: ${fmtBytes(g[pg.key]!)}`,
      })),
      total: r.install_bytes,
      // The change is in the Builds table: here it would wrap the narrow total column.
      totalText: fmtBytes(r.install_bytes),
    }
  })
}
