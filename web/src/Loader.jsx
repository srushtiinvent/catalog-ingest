import { useEffect, useState } from 'react'

// Same look as the static loader in index.html, so the hand-over from HTML to React is seamless.
const MESSAGES = [
  'Unpacking the crates…',
  'Reading CSV, JSON and XML…',
  'Cleaning up prices…',
  'Checking every row…',
  'Stocking the shelves…',
]

export default function Loader({ done, slow, failed, onRetry }) {
  const [i, setI] = useState(0)
  useEffect(() => {
    if (done || failed) return
    const t = setInterval(() => setI((n) => (n + 1) % MESSAGES.length), 1400)
    return () => clearInterval(t)
  }, [done, failed])

  return (
    <div className={'loader' + (done ? ' done' : '')} role="status" aria-live="polite" aria-hidden={done}>
      <div className="loader-box">
        <div className="loader-logo" aria-hidden="true">🧺</div>
        <p className="loader-title">Catalog Kitchen</p>
        <div className="loader-belt" aria-hidden="true"><span>🍛</span><span>🛒</span><span>💊</span></div>
        <p className="loader-msg">{failed ? "The kitchen didn't answer." : MESSAGES[i]}</p>
        <p className="loader-note">
          {failed
            ? 'It may still be starting up, or be offline. Give it a moment and try again.'
            : slow
              ? 'The kitchen was napping (free hosting sleeps when nobody visits). Waking it up: this can take up to a minute.'
              : ''}
        </p>
        {failed ? <button className="loader-retry" onClick={onRetry}>↻ Try again</button> : null}
      </div>
    </div>
  )
}
