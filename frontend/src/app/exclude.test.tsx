// SPEC-PAY-0089/AC-13: exclude a run with a reason, restore it, and never pin or
// exclude across the pinned benchmark.
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { Run } from '@/api/types'
import { Exclusion } from './Exclusion'
import { pinBlock } from './runMeta'

const run = { id: 81, ts: '2026-12-15T09:30:00+00:00', label: null, path_kind: 'cold', recorded_at: '2026-12-15T09:30:00+00:00', state: 'measured' } as unknown as Run
const excluded = { ...run, excluded_by: 'Asha Rao <asha@example.com>', excluded_at: '2026-12-15T10:00:00+00:00', excluded_reason: 'Phone was on charge' } as unknown as Run

function setup(r: Run, pinned = false) {
  const onExclude = vi.fn()
  const onRestore = vi.fn()
  render(<Exclusion run={r} pinned={pinned} busy={false} onExclude={onExclude} onRestore={onRestore} />)
  return { onExclude, onRestore }
}

describe('Exclude and restore', () => {
  it('asks for a reason before excluding', async () => {
    const { onExclude } = setup(run)
    await userEvent.click(screen.getByRole('button', { name: 'Exclude' }))
    const confirm = screen.getByRole('button', { name: 'Exclude run #81' })
    expect(confirm).toBeDisabled()
    await userEvent.type(screen.getByRole('textbox', { name: 'Why exclude it' }), '  Phone was on charge ')
    await userEvent.click(confirm)
    expect(onExclude).toHaveBeenCalledWith('Phone was on charge')
  })

  it('will not exclude the pinned benchmark', () => {
    setup(run, true)
    expect(screen.getByRole('button', { name: 'Exclude' })).toBeDisabled()
    expect(screen.getByText(/unpin it first/)).toBeInTheDocument()
  })

  it('marks an excluded run with who, why, and a Restore', async () => {
    const { onRestore } = setup(excluded)
    expect(screen.getByText(/Excluded by Asha Rao <asha@example.com>/)).toBeInTheDocument()
    expect(screen.getByText(/Phone was on charge/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Exclude' })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Restore' }))
    expect(onRestore).toHaveBeenCalled()
  })

  it('will not pin an excluded run', () => {
    expect(pinBlock(excluded)).toBe("An excluded run can't be a benchmark: restore it first.")
    expect(pinBlock({ ...run, simulator: true } as Run)).toMatch(/simulator run/)
    expect(pinBlock(run)).toBeNull()
  })
})
