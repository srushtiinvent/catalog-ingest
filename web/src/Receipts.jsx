import { useState } from 'react'
import { PARTNERS } from './partners.js'

function Line({ r }) {
  const [open, setOpen] = useState(false)
  return (
    <li>
      <button className="r-line" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="r-loc">{r.location}</span>
        <span className="r-msg">{r.label ? <b className="r-label">{r.label}: </b> : null}{r.message}</span>
        <span className="r-code">{r.code}</span>
      </button>
      {open ? <pre className="r-raw">{JSON.stringify(r.raw, null, 2)}</pre> : null}
    </li>
  )
}

export default function Receipts({ sources, detail }) {
  return (
    <div className="receipts">
      {sources.map((s) => {
        const p = PARTNERS[s.name] || { title: s.name }
        const rows = detail[s.name]?.rejections || []
        return (
          <div className="receipt" key={s.name}>
            <div className="r-head">
              <b>REJECTION SLIP</b>
              <span>{p.title} · {s.format.toUpperCase()}</span>
              <small>run {s.last_run?.run_id || '—'}</small>
            </div>
            {rows.length === 0 ? <p className="r-empty">Nothing held back. 🎉</p> : (
              <ul>{rows.map((r, i) => <Line key={i} r={r} />)}</ul>
            )}
            <div className="r-foot">
              <span>{rows.length} row{rows.length === 1 ? '' : 's'} held back</span>
              <span>tap a line to see the raw row</span>
            </div>
          </div>
        )
      })}
    </div>
  )
}
