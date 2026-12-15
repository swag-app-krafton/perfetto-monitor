// SPEC-PAY-0089/AC-17, AC-19, AC-20: from the laptop's Run details, record a run to
// the hosted copy, saying only testers' runs are recorded; once done, its hosted id.
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RecordToHosted } from './RecordToHosted'

function setup(props: Partial<Parameters<typeof RecordToHosted>[0]> = {}) {
  const onRecord = vi.fn()
  render(<RecordToHosted runId={81} recorded={null} busy={false} error={null} onRecord={onRecord} {...props} />)
  return { onRecord }
}

describe('Record to the hosted copy', () => {
  it("offers to record, saying only testers' runs are recorded", async () => {
    const { onRecord } = setup()
    expect(screen.getByText("Only runs from testers' devices and test accounts are recorded.")).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Record to the hosted copy' }))
    expect(onRecord).toHaveBeenCalled()
  })

  it('shows the hosted id once recorded, and offers no second recording', () => {
    setup({ recorded: { hosted_id: 412, url: 'https://internal.example/swagperf', at: '2026-12-15T09:30:00+00:00', duplicate: false } })
    expect(screen.getByText('Recorded as #412')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Record to the hosted copy' })).toBeNull()
  })

  it('says when the hosted copy already had it', () => {
    setup({ recorded: { hosted_id: 77, url: 'https://internal.example/swagperf', at: '2026-12-15T09:30:00+00:00', duplicate: true } })
    expect(screen.getByText('Already recorded as #77')).toBeInTheDocument()
  })

  it('shows why nothing was sent', () => {
    setup({ error: 'not signed in to the hosted copy (swagperf login); nothing was sent' })
    expect(screen.getByText(/swagperf login/)).toBeInTheDocument()
  })

  it('waits while sending', () => {
    setup({ busy: true })
    expect(screen.getByRole('button', { name: /Recording/ })).toBeDisabled()
  })
})
