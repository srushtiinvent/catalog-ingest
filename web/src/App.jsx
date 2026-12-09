import { useEffect, useState } from 'react'
import { ago, getFeed, getItems, getRejections, getStatus, runAll } from './api.js'
import Gaps from './Gaps.jsx'
import Lane from './Lane.jsx'
import Loader from './Loader.jsx'
import Partner from './Partner.jsx'
import Playground from './Playground.jsx'
import Receipts from './Receipts.jsx'

const REPO = 'https://github.com/srushtiinvent/catalog-ingest'

function useTheme() {
  // A new visit always starts light, whatever the system setting. The moon button's choice lasts for this tab only
  // (sessionStorage), so a reload keeps it, loading screen included, but a new visitor or new tab starts light again.
  const [theme, setTheme] = useState(() => document.documentElement.dataset.theme === 'night' ? 'night' : 'day')
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try { sessionStorage.setItem('ck-theme', theme) } catch { /* private mode */ }
  }, [theme])
  return [theme, setTheme]
}

const STEPS = [
  { icon: '📦', title: 'Crates arrive', text: 'Each partner sends its menu in its own format, with its own field names.' },
  { icon: '🧽', title: 'Clean', text: '"₹ 249.00", "Rs. 279" and 27500 paise all become proper prices.' },
  { icon: '🔍', title: 'Check', text: 'Every row is validated. Bad rows get a reason and a line number.' },
  { icon: '🗄️', title: 'Shelve', text: 'Good items go into one catalog. Re-running never makes duplicates.' },
]

export default function App() {
  const [theme, setTheme] = useTheme()
  const [status, setStatus] = useState(null)
  const [detail, setDetail] = useState({})
  const [running, setRunning] = useState(false)
  const [play, setPlay] = useState(1)          // bump to replay the belt animation
  const [runs, setRuns] = useState(0)          // runs started from this page
  const [error, setError] = useState('')

  async function load() {
    const st = await getStatus()
    const entries = await Promise.all(st.sources.map(async (s) => {
      const [items, rej, feed] = await Promise.all([getItems(s.name), getRejections(s.name), getFeed(s.name)])
      return [s.name, { items: items.items, rejections: rej.rejections, feed: feed.text }]
    }))
    setDetail(Object.fromEntries(entries))
    setStatus(st)
  }

  // First load. On free hosting the server may be asleep, so keep retrying for up to 90 s before giving up.
  const [boot, setBoot] = useState({ slow: false, failed: false, attempt: 0 })
  const [ready, setReady] = useState(false)   // data loaded AND the loader has had its minimum time
  useEffect(() => {
    let alive = true
    const started = Date.now()
    const slow = setTimeout(() => alive && setBoot((b) => ({ ...b, slow: true })), 4000)
    const minShow = new Promise((r) => setTimeout(r, 2500))  // long enough to see, even when the server is quick
    async function attempt() {
      try {
        await Promise.all([load(), minShow])
        clearTimeout(slow)
        if (alive) setReady(true)
      } catch {
        if (!alive) return
        if (Date.now() - started < 90000) setTimeout(attempt, 3000)
        else { clearTimeout(slow); setBoot((b) => ({ ...b, failed: true })) }
      }
    }
    attempt()
    return () => { alive = false; clearTimeout(slow) }
  }, [boot.attempt])
  const retry = () => setBoot((b) => ({ slow: true, failed: false, attempt: b.attempt + 1 }))

  async function run() {
    setRunning(true); setError('')
    try {
      await runAll()
      await load()
      setRuns((n) => n + 1)
      setPlay((n) => n + 1)
    } catch (e) {
      setError(e.message)
    } finally {
      setRunning(false)
    }
  }

  const sources = status?.sources || []
  const healthy = sources.filter((s) => s.healthy).length
  const totals = sources.reduce((t, s) => {
    const m = s.last_run?.metrics || {}
    return { read: t.read + (m.rows_read || 0), ok: t.ok + (m.accepted || 0), bad: t.bad + (m.rejected || 0), unchanged: t.unchanged + (m.unchanged || 0) }
  }, { read: 0, ok: 0, bad: 0, unchanged: 0 })
  const lastFinished = sources.map((s) => s.last_run?.finished_at).filter(Boolean).sort().pop()

  return (
    <>
      <Loader done={ready} slow={boot.slow} failed={boot.failed} onRetry={retry} />
      <header className="top">
        <a className="brand" href="#">
          <span className="crate-logo" aria-hidden="true">🧺</span>
          <span>Catalog Kitchen</span>
        </a>
        <div className="top-right">
          {status ? (
            <span className={`pill ${status.ok ? 'good' : 'bad'}`}>
              <i aria-hidden="true" /> {status.ok ? `All ${sources.length} feeds healthy` : `${sources.length - healthy} of ${sources.length} feeds need attention`}
            </span>
          ) : null}
          <button className="ghost" onClick={() => setTheme(theme === 'day' ? 'night' : 'day')} aria-label="Switch theme">
            {theme === 'day' ? '🌙' : '☀️'}
          </button>
        </div>
      </header>

      <main>
        <section className="hero">
          <h1>Messy partner menus in.<br /><span className="hl">One clean catalog</span> out.</h1>
          <p className="lead">
            Three made-up partners, a restaurant, a supermarket and a pharmacy, each send their catalog
            in a different format, full of the kind of mistakes real feeds have. This page runs the real
            Python pipeline on them, live.
          </p>
          <div className="run-row">
            <button className="big" onClick={run} disabled={running}>
              {running ? 'Running…' : runs ? '▶ Run it again' : '▶ Run the pipeline'}
            </button>
            <div className="run-note">
              {lastFinished ? <>Last run {ago(lastFinished)}. </> : null}
              {runs > 0 ? (
                totals.unchanged === totals.ok
                  ? <b className="ok-text">Ran again: all {totals.ok} items unchanged, nothing duplicated.</b>
                  : <b>Done!</b>
              ) : <>Press it as often as you like: running twice never creates duplicates.</>}
            </div>
          </div>
          {error ? <div className="notice" role="alert">{error}</div> : null}
          <div className="totals">
            <div><b className="n">{totals.read}</b><span>rows read</span></div>
            <div className="t-ok"><b className="n">{totals.ok}</b><span>accepted</span></div>
            <div className="t-bad"><b className="n">{totals.bad}</b><span>rejected, with reasons</span></div>
            <div><b className="n">{sources.length}</b><span>formats: CSV, JSON, XML</span></div>
          </div>
        </section>

        <ol className="steps">
          {STEPS.map((s, i) => (
            <li key={s.title}><span className="step-n">{i + 1}</span><span className="step-i" aria-hidden="true">{s.icon}</span><b>{s.title}</b><span>{s.text}</span></li>
          ))}
        </ol>

        <h2 className="section-title"><span>The belt</span><small>each partner's feed, row by row</small></h2>
        {!status && !error ? <div className="loading">Warming up the kitchen…</div> : null}
        <div className="lanes">
          {sources.map((s) => <Lane key={s.name} src={s} d={detail[s.name]} play={play} />)}
        </div>

        <h2 className="section-title"><span>Rejection slips</span><small>what was held back, where, and why</small></h2>
        <Receipts sources={sources} detail={detail} />

        <h2 className="section-title"><span>Try to break it</span><small>edit a row and watch the checks react</small></h2>
        <Playground />

        <h2 className="section-title"><span>Be the partner</span><small>change a menu, send the feed, see what the catalog does</small></h2>
        <Partner />

        <h2 className="section-title"><span>What didn't fit</span><small>partner data the catalog has no place for yet</small></h2>
        <Gaps sources={sources} repo={REPO} />
      </main>

      <footer>
        <span>Built with Python, Pydantic, FastAPI and React · all partners and data are made up</span>
        <span className="links">
          <a href={REPO} target="_blank" rel="noreferrer">GitHub</a>
          <a href="/api/status" target="_blank" rel="noreferrer">/api/status</a>
          <a href="/api/health" target="_blank" rel="noreferrer">/api/health</a>
        </span>
      </footer>
    </>
  )
}
