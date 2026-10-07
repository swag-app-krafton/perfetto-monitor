import { useState } from 'react'
import { useSize, useSizes } from '@/api/hooks'
import type { SizeChange, SizeDetail } from '@/api/types'
import { useUi } from '@/app/store'
import {
  Badge,
  Card,
  EmptyState,
  Grid,
  KpiTile,
  Legend,
  LineChart,
  RowAction,
  Segmented,
  Spinner,
  Stack,
  StackedBars,
  TableCard,
  TableEmptyRow,
  Text,
  numCell,
  selectedRow,
} from '@/design'
import { shortDate } from '@/domain/format'
import { useScope } from '@/domain/scope'
import { changeText, fmtBytes, PART_COLORS, PART_GROUPS, stackRows, totalChange, versionLabel } from '@/domain/size'
import s from './AppSize.module.css'

/** App size: the installed size and JS bundle of each build of the app in the
 *  top bar, on one phone, each marked with its change against the build
 *  before it. Taken automatically with every Android capture. Size has no
 *  thresholds and never changes a run's verdict: the reviewer decides. */
export function AppSizePage() {
  const { scope } = useScope()
  const app = useUi((st) => st.app)
  const [device, setDevice] = useState('')
  const [picked, setPicked] = useState<number | null>(null)
  const q = useSizes(app, device)
  const h = q.data
  const readings = h?.readings ?? []
  const selected = readings.find((r) => r.id === picked) ?? readings[0] ?? null
  const d = useSize(selected?.id ?? null)

  if (!app) return <EmptyState>Loading runs…</EmptyState>
  if (q.isLoading)
    return (
      <EmptyState>
        <Spinner /> &nbsp;Reading size history…
      </EmptyState>
    )
  if (q.error) return <EmptyState title="Could not load app sizes">{q.error.message}</EmptyState>

  const appName = scope?.apps.find((a) => a.pkg === app)?.name ?? app
  if (!h || !readings.length || !selected) {
    return (
      <EmptyState title="No size readings yet">
        {appName} has no size reading. One is taken with every Android capture of an app (dashboard capture, stress test, manual session or
        CLI capture): swagperf reads the installed APK files over adb, once per build.
      </EmptyState>
    )
  }

  const newest = readings[0]!
  const oldestFirst = [...readings].reverse()
  const installCh = totalChange(newest.install_bytes, newest.delta_bytes)
  const jsCh = totalChange(newest.js_bytes, newest.js_delta_bytes)
  const vsPrev = newest.previous_id != null ? `vs ${versionLabel(readings[1] ?? newest)}` : undefined

  return (
    <Stack as="section" gap={20}>
      <Card>
        <Stack gap={12}>
          {h.devices.length > 1 && (
            <Segmented
              label="Phone"
              value={h.device ?? ''}
              onChange={(v) => {
                setDevice(v)
                setPicked(null)
              }}
              options={h.devices.map((x) => ({ value: x, label: x }))}
            />
          )}
          <Text variant="caption" className={s.note}>
            {appName} on {h.device ?? 'an unnamed phone'} · {readings.length} build{readings.length === 1 ? '' : 's'} measured. Install size is the
            APK files on the phone (base and splits); each part is its stored bytes, so the parts add up to it. Sizes are decimal (1 MB = 1,000,000
            bytes), as Android shows them. Each build is compared with the one measured before it on this phone; an increase is marked ▲ and left to
            the reviewer. The JS bundle is the one in the APK: an over-the-air update replaces it at run time.
          </Text>
        </Stack>
      </Card>

      <Grid min={220}>
        <KpiTile
          label="Install size"
          help="Bytes of the APK files on the phone for the newest build: base.apk plus any split APKs. Not user data, cache or compiled ART code."
          value={fmtBytes(newest.install_bytes)}
          delta={installCh.status === 'first' ? null : { value: installCh.delta ?? 0, text: changeText(installCh).replace(/^[▲▼] /, ''), against: vsPrev }}
          trend={oldestFirst.map((r) => r.install_bytes)}
          note="first build measured on this phone"
        />
        <KpiTile
          label="JS bundle"
          help="The bundle shipped in the APK (assets/index.android.bundle), in bytes."
          value={newest.js_bytes == null ? null : fmtBytes(newest.js_bytes)}
          delta={jsCh.status === 'first' ? null : { value: jsCh.delta ?? 0, text: changeText(jsCh).replace(/^[▲▼] /, ''), against: vsPrev }}
          trend={oldestFirst.map((r) => r.js_bytes)}
          note={newest.js_bytes == null ? 'no bundle in the APK (a debug build loads JS from Metro)' : newest.js_hermes ? 'Hermes bytecode' : 'plain JS'}
        />
        <KpiTile label="Builds measured" value={String(readings.length)} note={`newest first seen ${shortDate(newest.first_seen, true)}`} />
      </Grid>

      <Grid min={440}>
        <Card title="Install size per build" hint="Newest first. Hover a segment for its size. The selected build is bold.">
          <Stack gap={12}>
            <StackedBars rows={stackRows(readings, selected.id)} colors={PART_COLORS} unit="bytes" axis={false} />
            <Legend items={PART_GROUPS.map((g) => ({ label: g.label, color: g.color ?? 'var(--tx3)' }))} />
          </Stack>
        </Card>
        <Card title="JS bundle per build" hint="Oldest to newest, in MB.">
          {oldestFirst.some((r) => r.js_bytes != null) ? (
            <LineChart
              label="JS bundle size per build"
              labels={oldestFirst.map(versionLabel)}
              series={[{ name: 'JS bundle', color: 'var(--c3)', values: oldestFirst.map((r) => (r.js_bytes == null ? null : r.js_bytes / 1e6)) }]}
              unit="MB"
              decimals={2}
              height={220}
            />
          ) : (
            <EmptyState>No build of {appName} on this phone ships a JS bundle in its APK.</EmptyState>
          )}
        </Card>
      </Grid>

      <TableCard title="Builds" hint="Every build measured on this phone, newest first. Pick one to see what changed." minWidth={720}>
        <thead>
          <tr>
            <th>Build</th>
            <th>First seen</th>
            <th className={numCell}>Install size</th>
            <th className={numCell}>Change</th>
            <th className={numCell}>JS bundle</th>
            <th className={numCell}>Change</th>
          </tr>
        </thead>
        <tbody>
          {readings.map((r) => (
            <tr key={r.id} className={r.id === selected.id ? selectedRow : undefined} aria-current={r.id === selected.id || undefined}>
              <td>
                <RowAction onClick={() => setPicked(r.id)} aria-label={`Show build ${versionLabel(r)}`}>
                  {versionLabel(r)}
                </RowAction>
              </td>
              <td>{shortDate(r.first_seen, true)}</td>
              <td className={numCell}>{fmtBytes(r.install_bytes)}</td>
              <td className={numCell}>{changeText(totalChange(r.install_bytes, r.delta_bytes))}</td>
              <td className={numCell}>{fmtBytes(r.js_bytes)}</td>
              <td className={numCell}>{changeText(totalChange(r.js_bytes, r.js_delta_bytes))}</td>
            </tr>
          ))}
        </tbody>
      </TableCard>

      {d.isLoading || !d.data ? (
        <EmptyState>
          <Spinner /> &nbsp;Reading build {versionLabel(selected)}…
        </EmptyState>
      ) : (
        <BuildDetail d={d.data} />
      )}
    </Stack>
  )
}

function StatusBadge({ r }: { r: SizeChange }) {
  if (r.status === 'new') return <Badge tone="c4">new</Badge>
  if (r.status === 'removed') return <Badge>removed</Badge>
  return null
}

function ChangeTable({ title, hint, rows, nameLabel, empty, extra }: { title: string; hint: string; rows: SizeChange[]; nameLabel: string; empty: string; extra?: { name: string; bytes: number }[] }) {
  return (
    <TableCard title={title} hint={hint} minWidth={560}>
      <thead>
        <tr>
          <th>{nameLabel}</th>
          <th className={numCell}>Size</th>
          <th className={numCell}>Previous build</th>
          <th className={numCell}>Change</th>
        </tr>
      </thead>
      <tbody>
        {!rows.length && <TableEmptyRow colSpan={4}>{empty}</TableEmptyRow>}
        {rows.map((r) => (
          <tr key={r.name}>
            <td>
              <Text variant="body" tone="primary" breakAnywhere>
                {r.name}
              </Text>{' '}
              <StatusBadge r={r} />
            </td>
            <td className={numCell}>{fmtBytes(r.status === 'removed' ? null : r.bytes)}</td>
            <td className={numCell}>{fmtBytes(r.prev)}</td>
            <td className={numCell}>{changeText(r)}</td>
          </tr>
        ))}
        {extra?.map((u) => (
          <tr key={u.name}>
            <td>
              <Text variant="body" tone="secondary">
                {u.name} (not in the map, not given to a package)
              </Text>
            </td>
            <td className={numCell}>{fmtBytes(u.bytes)}</td>
            <td className={numCell}>–</td>
            <td className={numCell}>–</td>
          </tr>
        ))}
      </tbody>
    </TableCard>
  )
}

/** One build against the build before it: parts, JS packages, large files. */
function BuildDetail({ d }: { d: SizeDetail }) {
  const r = d.reading
  const against = d.previous ? `against ${versionLabel(d.previous)}` : 'the first build measured on this phone, so nothing is compared'
  const changedEntries = d.previous ? d.entries.filter((e) => e.status !== 'same') : d.entries.slice(0, 25)
  return (
    <Stack gap={20}>
      <Text variant="heading-sm" as="h2">
        Build {versionLabel(r)}, {against}
      </Text>
      <Grid min={520}>
        <ChangeTable
          title="Parts"
          hint="Stored bytes of each part of the APK files. Native code is per ABI: a universal APK carries every ABI, a Play install only the phone's."
          nameLabel="Part"
          rows={d.parts}
          empty="No parts."
        />
        {d.js ? (
          <ChangeTable
            title="JS packages"
            hint={`Hermes bytecode per package, from the composed map ${d.js.map}.${d.previous && !d.js.previous_has_map ? ' The previous build has no archived map, so packages are not compared.' : ''}`}
            nameLabel="Package"
            rows={d.js.packages}
            empty="The map attributes no bytecode."
            extra={d.js.unattributed}
          />
        ) : (
          <Card title="JS packages">
            <EmptyState align="start">
              {!d.bundle
                ? 'This build has no JS bundle in its APK.'
                : d.bundle.hermes
                  ? `No source map is archived for this bundle (hbc-${d.bundle.hbc_source_hash}), so its ${fmtBytes(d.bundle.bytes)} cannot be split by package. Register it with \`swagperf maps fetch --tag <tag>\` or \`swagperf maps add\`; the split appears without a new capture.`
                  : 'The bundle is plain JS, not Hermes bytecode; only its total is measured.'}
            </EmptyState>
          </Card>
        )}
      </Grid>
      <ChangeTable
        title={d.previous ? 'Large files that changed' : 'Largest files'}
        hint={`Files of 64 KB or more in the APKs, by stored bytes.${d.previous ? ' Only the ones that are new, removed or changed size.' : ' The 25 largest.'}`}
        nameLabel="File"
        rows={changedEntries}
        empty="No file of 64 KB or more changed."
      />
    </Stack>
  )
}
