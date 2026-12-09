import { useEffect, useRef, useState } from 'react'
import { getSandbox, money, sendSandbox } from './api.js'
import { SHORT } from './Lane.jsx'
import { IDEAS, PARTNERS } from './partners.js'

// "Be the partner": edit a partner's feed as a table, send it, and see what the real pipeline does with it.
// Everything here is the visitor's own copy: the server runs it against a throwaway catalog and stores nothing.

const MAX_ROWS = 100
let nextKey = 1
const keyed = (cells) => ({ k: nextKey++, cells })


function show(field, v, currency) {
  if (field === 'price') return money(v, currency)
  if (field === 'available') return v ? 'in stock' : 'sold out'
  if (field === 'modifiers') return v.length ? v.join(', ') : 'none'
  return String(v)
}

export default function Partner() {
  const names = Object.keys(PARTNERS)
  const [source, setSource] = useState(names[0])
  const [columns, setColumns] = useState([])
  const [rows, setRows] = useState([])
  const [sent, setSent] = useState({})          // k -> cells, as of the last feed the catalog accepted
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const load = useRef(0)
  const tableRef = useRef(null)
  const [flash, setFlash] = useState(null)

  useEffect(() => {
    if (flash == null) return
    tableRef.current?.querySelector(`[data-k="${flash}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
    const t = setTimeout(() => setFlash(null), 1200)
    return () => clearTimeout(t)
  }, [flash])
  const p = PARTNERS[source]

  function start(name) {
    const n = ++load.current
    setSource(name); setResult(null); setError(''); setRows([]); setColumns([])
    getSandbox(name)
      .then((d) => {
        if (n !== load.current) return
        const r = d.rows.map(keyed)
        setColumns(d.columns); setRows(r); setSent(Object.fromEntries(r.map((x) => [x.k, x.cells])))
      })
      .catch((e) => { if (n === load.current) setError(e.message) })
  }
  useEffect(() => start(names[0]), [])

  const setCell = (k, path, v) => setRows(rows.map((r) => (r.k === k ? { ...r, cells: { ...r.cells, [path]: v } } : r)))
  const remove = (k) => setRows(rows.filter((r) => r.k !== k))
  const add = (cells) => {
    if (rows.length >= MAX_ROWS) return
    const row = keyed(cells || Object.fromEntries(columns.map((c) => [c.path, ''])))
    setRows([...rows, row])
    setFlash(row.k)
  }
  function idea(i) {
    const hit = i.match && rows.find((r) => r.cells[i.match[0]] === i.match[1])
    if (i.op === 'add') add({ ...i.row })
    else if (hit && i.op === 'set') { setCell(hit.k, i.field, i.value); setFlash(hit.k) }
    else if (hit && i.op === 'remove') remove(hit.k)
  }

  const edited = (r, path) => !(r.k in sent) || sent[r.k][path] !== r.cells[path]
  const removedCount = Object.keys(sent).filter((k) => !rows.some((r) => String(r.k) === k)).length
  const pending = rows.filter((r) => columns.some((c) => edited(r, c.path))).length + removedCount

  async function send() {
    setBusy(true); setError('')
    try {
      const previous = Object.values(sent)
      const r = await sendSandbox(source, rows.map((x) => x.cells), previous)
      setResult(r)
      if (r.status === 'ok') setSent(Object.fromEntries(rows.map((x) => [x.k, x.cells])))
    } catch (e) {
      setError(e.message.includes('Failed to fetch') ? 'The kitchen is waking up or offline. Try again in a few seconds.' : e.message)
    } finally {
      setBusy(false)
    }
  }

  const c = result?.counts
  const changed = result && (result.inserted.length + result.updated.length + result.removed.length) > 0

  return (
    <div className="partner" style={{ '--c': p.color }}>
      <div className="tabs" role="tablist">
        {names.map((n) => (
          <button key={n} role="tab" aria-selected={n === source} className={n === source ? 'on' : ''} onClick={() => start(n)}
                  style={{ '--c': PARTNERS[n].color }}>
            {PARTNERS[n].emoji} {PARTNERS[n].title} <small>{PARTNERS[n].format}</small>
          </button>
        ))}
      </div>

      <div className="sb-body">
        <p className="hint">
          You're <b>{p.title}</b> now. Change your {p.kind.toLowerCase()}'s catalog, then send the feed.
          This is <b>your own copy</b>: the shared catalog above doesn't change.
        </p>
        <div className="ideas">
          <span>Try:</span>
          {(IDEAS[source] || []).map((i) => <button key={i.label} className="mini idea" onClick={() => idea(i)}>{i.label}</button>)}
        </div>

        <div className="sb-table-wrap" ref={tableRef}>
          <table className="sb-table">
            <thead>
              <tr>{columns.map((col) => <th key={col.path} title={`catalog field: ${col.key}`}>{col.path}</th>)}<th aria-label="remove" /></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.k} data-k={r.k} className={(r.k in sent ? '' : 'new') + (flash === r.k ? ' flash' : '')}>
                  {columns.map((col) => (
                    <td key={col.path} className={edited(r, col.path) ? 'edited' : ''}>
                      <input value={r.cells[col.path] ?? ''} maxLength={300} aria-label={col.path}
                             onChange={(e) => setCell(r.k, col.path, e.target.value)} />
                    </td>
                  ))}
                  <td><button className="del" title="stop selling this" onClick={() => remove(r.k)}>✕</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {!rows.length && !error ? <p className="muted pad">Loading {p.title}'s feed…</p> : null}
        </div>

        <div className="sb-actions">
          <button className="mini add" onClick={() => add()} disabled={rows.length >= MAX_ROWS}>➕ Add item</button>
          <button className="mini reset" onClick={() => start(source)}>↺ Start over</button>
          <span className="pending">{pending ? `${pending} change${pending === 1 ? '' : 's'} not sent yet` : 'no unsent changes'}</span>
          <button className="send" onClick={send} disabled={busy || !rows.length}>{busy ? 'Sending…' : '📤 Send feed'}</button>
        </div>
        {error ? <div className="notice">{error}</div> : null}
      </div>

      {result ? (
        <div className="sb-result" aria-live="polite">
          <div className={'big-stamp ' + (result.status === 'ok' ? (changed ? 'yes' : 'same') : 'no')}>
            {result.status === 'ok' ? (changed ? 'Catalog updated' : 'No changes') : 'Blocked'}
          </div>
          {result.status !== 'ok' ? (
            <p className="sb-why"><b>{result.error}</b>. Too much of the feed was broken, so nothing was written:
              customers keep seeing the last good menu. Fix the rows and send again.</p>
          ) : !changed ? (
            <p className="sb-why">Sending the same feed twice changes nothing. That's on purpose: re-runs are always safe.</p>
          ) : null}
          {c ? (
            <div className="sb-tiles">
              <div><b className="n">{c.inserted}</b><span>new</span></div>
              <div><b className="n">{c.updated}</b><span>changed</span></div>
              <div><b className="n">{c.removed}</b><span>removed</span></div>
              <div><b className="n">{c.unchanged}</b><span>unchanged</span></div>
              <div className="bad"><b className="n">{result.rejected.length}</b><span>held back</span></div>
            </div>
          ) : null}
          <div className="sb-lists">
            {result.inserted.length ? (
              <div><h4>🆕 Added</h4>{result.inserted.map((i) => (
                <div key={i.item_id} className="line">{i.name} <span className="n">{money(i.price, i.currency)}</span>{i.available ? '' : <em> sold out</em>}</div>
              ))}</div>
            ) : null}
            {result.updated.length ? (
              <div><h4>✏️ Changed</h4>{result.updated.map((i) => (
                <div key={i.item_id} className="line"><b>{i.name}</b>{i.changes.map((d) => (
                  <span key={d.field} className="diff"> {d.field === 'available' ? 'stock' : d.field}: <s>{show(d.field, d.before, i.currency)}</s> → <b>{show(d.field, d.after, i.currency)}</b></span>
                ))}</div>
              ))}</div>
            ) : null}
            {result.removed.length ? (
              <div><h4>🗑️ Removed</h4>{result.removed.map((i) => <div key={i.item_id} className="line">{i.name}</div>)}</div>
            ) : null}
            {result.rejected.length ? (
              <div className="held"><h4>❌ Held back</h4>
                {result.rejected.filter((r) => r.new).map((r, n) => <Held key={n} r={r} mine />)}
                {result.rejected.some((r) => !r.new) ? (
                  <details>
                    <summary>{result.rejected.filter((r) => !r.new).length} rows that were already broken in {p.title}'s feed</summary>
                    {result.rejected.filter((r) => !r.new).map((r, n) => <Held key={n} r={r} />)}
                  </details>
                ) : null}
              </div>
            ) : null}
          </div>
        </div>
      ) : (
        <div className="sb-result empty">
          <p>Make a change, then press <b>📤 Send feed</b>. You'll see exactly what happened to the catalog:
            what's new, what changed, what was removed, and which rows were held back and why.</p>
        </div>
      )}
    </div>
  )
}

function Held({ r, mine }) {
  return (
    <div className="line" title={r.message}>
      <span className="loc">{r.location}</span> <b>{r.label || '?'}</b> <em>{SHORT[r.code] || r.code}</em>
      {mine ? <span className="mine">your edit</span> : null}
      <small>{r.message}</small>
    </div>
  )
}
