import type { RecordedTo } from '@/api/types'
import { Banner, Button, Row, Stack, Text } from '@/design'

/** On the laptop: send a run to the hosted copy, or show the id it was given there. */
export function RecordToHosted({
  runId,
  recorded,
  busy,
  error,
  onRecord,
}: {
  runId: number
  recorded: RecordedTo | null | undefined
  busy: boolean
  error: string | null
  onRecord: () => void
}) {
  if (recorded) {
    return (
      <Row gap={8} align="baseline" wrap>
        <Text variant="label">{recorded.duplicate ? `Already recorded as #${recorded.hosted_id}` : `Recorded as #${recorded.hosted_id}`}</Text>
        <Text variant="caption">on {recorded.url}</Text>
      </Row>
    )
  }
  return (
    <Stack gap={8}>
      <Row gap={8} align="baseline" wrap>
        <Button variant="outline" disabled={busy} onClick={onRecord} title={`Send run #${runId}'s trace to the hosted copy`}>
          {busy ? 'Recording…' : 'Record to the hosted copy'}
        </Button>
        <Text variant="caption">Only runs from testers' devices and test accounts are recorded.</Text>
      </Row>
      {error && (
        <Banner tone="warn" title="Not recorded">
          {error}
        </Banner>
      )}
    </Stack>
  )
}
