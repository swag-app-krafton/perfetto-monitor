import { useState } from 'react'
import type { Run } from '@/api/types'
import { Banner, Button, Row, Stack, Text, TextAreaField } from '@/design'
import { shortDate } from '@/domain/format'

/** On the hosted copy: leave a run out of baselines and trends, with a reason,
 *  or put it back. The pinned benchmark is never excluded. */
export function Exclusion({
  run,
  pinned,
  busy,
  onExclude,
  onRestore,
}: {
  run: Run
  pinned: boolean
  busy: boolean
  onExclude: (reason: string) => void
  onRestore: () => void
}) {
  const [asking, setAsking] = useState(false)
  const [reason, setReason] = useState('')
  if (run.excluded_at) {
    return (
      <Banner tone="neutral" title="Left out of baselines and trends">
        <Stack gap={8}>
          <Text variant="body">
            Excluded by {run.excluded_by ?? 'someone'} on {shortDate(run.excluded_at, true)}: {run.excluded_reason}
          </Text>
          <Row>
            <Button variant="outline" disabled={busy} onClick={onRestore}>
              Restore
            </Button>
          </Row>
        </Stack>
      </Banner>
    )
  }
  if (!asking) {
    return (
      <Row gap={8} align="baseline">
        <Button variant="outline" disabled={pinned || busy} onClick={() => setAsking(true)}>
          Exclude
        </Button>
        <Text variant="caption">
          {pinned ? 'It is the pinned benchmark: unpin it first.' : 'Leaves the run out of baselines and trends. It can be restored.'}
        </Text>
      </Row>
    )
  }
  const why = reason.trim()
  return (
    <Stack gap={8}>
      <TextAreaField label="Why exclude it" placeholder="Why exclude it (required)" value={reason} onChange={(e) => setReason(e.target.value)} rows={2} />
      <Row gap={8}>
        <Button variant="primary" disabled={!why || busy} onClick={() => onExclude(why)}>
          Exclude run #{run.id}
        </Button>
        <Button variant="quiet" onClick={() => setAsking(false)}>
          Cancel
        </Button>
      </Row>
    </Stack>
  )
}
