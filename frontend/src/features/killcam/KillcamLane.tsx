import { useState } from 'react'
import { Button, CodeBlock, Text } from '@/design'
import s from './KillcamLane.module.css'

/** Killcam serves its dashboard on port 8090 of the phone; `perfetto_init killcam` forwards that port to this machine for
 *  whichever phone is attached. The page's frame loads it straight from there, in the layout built for embedding, so
 *  swagperf's own server forwards nothing. Killcam allows only loopback pages to frame it. */
export const KILLCAM_PORT = 8090
export const KILLCAM_FRAME_URL = `http://127.0.0.1:${KILLCAM_PORT}/?embed=swagperf`

export function KillcamLane() {
  // A frame that could not load shows the browser's own error, which a page cannot read across origins:
  // reloading it, after the forward is up, is the recovery.
  const [loads, setLoads] = useState(0)
  return (
    <div className={s.lane}>
      <iframe key={loads} className={s.frame} src={KILLCAM_FRAME_URL} title="Killcam dashboard of the attached phone" />
      <div className={s.side}>
        <Text variant="eyebrow">Connect the phone</Text>
        <Text variant="body">
          Connect an Android phone or an iPhone by USB, open the app (a Dev, Uat or QA build), then forward its Killcam port:
        </Text>
        <CodeBlock lang="sh" code="perfetto_init killcam" />
        <Text variant="body">
          For an Android phone that runs <code>adb forward tcp:{KILLCAM_PORT} tcp:{KILLCAM_PORT}</code>. For an iPhone it runs{' '}
          <code>
            iproxy {KILLCAM_PORT} {KILLCAM_PORT}
          </code>{' '}
          (install with <code>brew install libimobiledevice</code>).
        </Text>
        <Text variant="body">
          <code>perfetto_init doctor</code> says whether Killcam answers.
        </Text>
        <Button onClick={() => setLoads((n) => n + 1)}>Reload the frame</Button>
      </div>
    </div>
  )
}
