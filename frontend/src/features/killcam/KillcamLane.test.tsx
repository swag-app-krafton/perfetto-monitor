import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { KILLCAM_FRAME_URL, KillcamLane } from './KillcamLane'

describe('the Killcam lane page', () => {
  // SPEC-SWAGPAYAPP-0160/AC-14
  it("frames the forwarded phone's dashboard in the embedding layout, from loopback", () => {
    render(<KillcamLane />)
    const frame = screen.getByTitle(/Killcam dashboard/i) as HTMLIFrameElement
    expect(frame.src).toBe('http://127.0.0.1:8090/?embed=swagperf')
    expect(KILLCAM_FRAME_URL).toBe(frame.src)
  })

  it('says how to start the forward for either phone', () => {
    render(<KillcamLane />)
    expect(screen.getByText('perfetto_init killcam')).toBeTruthy()
    expect(screen.getByText(/adb forward tcp:8090 tcp:8090/)).toBeTruthy()
    expect(screen.getByText(/iproxy 8090 8090/)).toBeTruthy()
  })

  it('reloads the frame on request, as a new frame', async () => {
    render(<KillcamLane />)
    const before = screen.getByTitle(/Killcam dashboard/i)
    await userEvent.click(screen.getByRole('button', { name: /reload the frame/i }))
    expect(screen.getByTitle(/Killcam dashboard/i)).not.toBe(before)
  })
})
