import { isHosted } from '@/api/client'
import { useExclusionMutations, useHistory, useRecordToHosted } from '@/api/hooks'
import type { Run, RunDetails } from '@/api/types'
import { Badge, Banner, Button, DescriptionList, Dialog, Row, Spinner, Stack, Text } from '@/design'
import { shortDate } from '@/domain/format'
import { useUi } from './store'
import { Exclusion } from './Exclusion'
import { RecordToHosted } from './RecordToHosted'
import { asText, sections, startLabel } from './runMeta'

export function RunDetailsDialog({ run, meta, loading, open, onClose }: { run: Run; meta: RunDetails; loading: boolean; open: boolean; onClose: () => void }) {
  const showToast = useUi((s) => s.showToast)
  const fromCapture = meta.sources.includes('capture')
  const fromTrace = meta.sources.includes('from_trace') && !meta.trace_error
  return (
    <Dialog open={open} onClose={onClose} title={`Run #${run.id}`} subtitle={`${run.app_name ?? run.app_pkg ?? 'Unknown app'} · ${startLabel(run.path_kind)} · ${shortDate(run.ts, true)}`}>
      <Stack gap={24}>
        <Row gap={8} wrap>
          <Text variant="label">Recorded from</Text>
          {fromCapture && <Badge tone="c1">The device, at capture</Badge>}
          {fromTrace && <Badge tone="c4">The trace</Badge>}
          {!fromCapture && !fromTrace && <Badge>The run only</Badge>}
          {loading && (
            <Row gap={6}>
              <Spinner size={12} />
              <Text variant="caption">Reading the trace…</Text>
            </Row>
          )}
          <Row grow justify="end">
            <Button
              variant="outline"
              onClick={() => {
                void navigator.clipboard?.writeText(asText(run, meta)).catch(() => undefined)
                showToast('Run details copied')
              }}
            >
              Copy details
            </Button>
          </Row>
        </Row>
        {isHosted() ? <RunExclusion run={run} /> : <RunRecord run={run} recorded={meta.recorded} />}
        {!fromCapture && (
          <Banner tone="neutral" title="App version and device state were not recorded for this run">
            It was captured before runs recorded them (or analysed from a trace file).{' '}
            {fromTrace ? 'The device details below come from the trace itself.' : 'Only what the run itself stored is shown.'} Runs captured from now on record
            the app's version and build number, and the device's battery and thermal state.
          </Banner>
        )}
        {meta.trace_error && (
          <Banner tone="warn" title="The trace could not be read for device details">
            {meta.trace_error}
          </Banner>
        )}
        {sections(run, meta).map((sec) => (
          <Stack as="section" key={sec.title} gap={8}>
            <Row gap={8} align="baseline">
              <Text as="h3" variant="heading-sm">
                {sec.title}
              </Text>
              {sec.note && <Text variant="caption">{sec.note}</Text>}
            </Row>
            <DescriptionList items={sec.items} />
          </Stack>
        ))}
      </Stack>
    </Dialog>
  )
}

function RunExclusion({ run }: { run: Run }) {
  const showToast = useUi((s) => s.showToast)
  const history = useHistory()
  const { exclude, restore } = useExclusionMutations()
  const pinned = (history.data?.benchmarks ?? []).some((b) => b.run_id === run.id)
  return (
    <Exclusion
      run={run}
      pinned={pinned}
      busy={exclude.isPending || restore.isPending}
      onExclude={(reason) =>
        exclude.mutate({ runId: run.id, reason }, { onSuccess: () => showToast(`Excluded run #${run.id}`), onError: (e) => showToast(`Could not exclude: ${e.message}`) })
      }
      onRestore={() => restore.mutate(run.id, { onSuccess: () => showToast(`Restored run #${run.id}`), onError: (e) => showToast(`Could not restore: ${e.message}`) })}
    />
  )
}

function RunRecord({ run, recorded }: { run: Run; recorded: RunDetails['recorded'] }) {
  const record = useRecordToHosted(run.id)
  return <RecordToHosted runId={run.id} recorded={recorded} busy={record.isPending} error={record.error?.message ?? null} onRecord={() => record.mutate()} />
}
