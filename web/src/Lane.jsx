import { ago, money } from './api.js'
import { PARTNERS } from './partners.js'

const STAMP = { ok: 'OK', blocked: 'BLOCKED', failed: 'FAILED' }
export const SHORT = {
  missing_field: 'missing', invalid_price: 'bad price', invalid_availability: 'bad stock', invalid_modifier: 'bad add-on',
  currency_mismatch: 'wrong currency', unknown_category: 'odd category', malformed_row: 'broken row', duplicate: 'repeat', duplicate_conflict: 'conflict',
  schema: 'invalid', invalid_currency: 'bad currency',
}

export default function Lane({ src, d, play }) {
  const p = PARTNERS[src.name] || { title: src.name, kind: '', emoji: '📦', color: 'var(--grape)', format: src.format.toUpperCase() }
  const run = src.last_run
  const m = run?.metrics || {}
  const items = d?.items || []
  const rejected = d?.rejections || []
  const read = m.rows_read || 0
  const pct = (n) => (read ? `${(100 * n) / read}%` : '0%')

  return (
    <article className="lane" style={{ '--c': p.color }}>
      <div className="crate">
        <div className="crate-top">
          <span className="crate-emoji" aria-hidden="true">{p.emoji}</span>
          <div>
            <b>{p.title}</b>
            <small>{p.kind}</small>
          </div>
          <span className="fmt">{p.format}</span>
        </div>
        <p className="crate-blurb">{p.blurb}</p>
        <pre className="peek" tabIndex={0} aria-label={`Raw ${p.format} feed from ${p.title}`}>{d?.feed ?? '…'}</pre>
      </div>

      <div className="belt" aria-hidden="true"><span /></div>

      <div className="machine">
        <div className="score">
          <div className={`stamp s-${run?.status || 'none'}`} key={`stamp-${play}`}>{STAMP[run?.status] || 'WAITING'}</div>
          <div className="nums">
            <span><b className="n">{read}</b> read</span>
            <span className="ok-text"><b className="n">{m.accepted ?? 0}</b> in</span>
            <span className="bad-text"><b className="n">{m.rejected ?? 0}</b> out</span>
          </div>
          <div className="bar" role="img" aria-label={`${m.accepted ?? 0} accepted, ${m.rejected ?? 0} rejected of ${read}`}>
            <i className="b-ok" style={{ width: pct(m.accepted || 0) }} />
            <i className="b-bad" style={{ width: pct(m.rejected || 0) }} />
          </div>
          {run?.status === 'ok' ? (
            <div className="writes">
              <span>new <b className="n">{m.inserted}</b></span>
              <span>changed <b className="n">{m.updated}</b></span>
              <span>unchanged <b className="n">{m.unchanged}</b></span>
              <span>removed <b className="n">{m.removed}</b></span>
            </div>
          ) : run?.error ? <div className="notice small">{run.error}</div> : null}
          <div className="when">{run ? `ran ${ago(run.finished_at)} · ${m.duration_ms} ms` : 'not run yet'}</div>
        </div>

        <div className="bins">
          <div className="bin shelf">
            <div className="bin-label">✅ Shelf <span className="n">{items.length}</span></div>
            <div className="chips">
              {items.map((it, i) => (
                <span className="chip good" key={`${play}-${it.item_id}`} style={{ animationDelay: `${i * 45}ms` }}
                      title={`${it.item_id} · ${it.category}${it.available ? '' : ' · out of stock'}`}>
                  {it.name} <em>{money(it.price, it.currency)}</em>{it.available ? null : <s> sold out</s>}
                </span>
              ))}
            </div>
          </div>
          <div className="bin trash">
            <div className="bin-label">❌ Held back <span className="n">{rejected.length}</span></div>
            <div className="chips">
              {rejected.map((r, i) => (
                <span className="chip bad" key={`${play}-${r.location}-${i}`} style={{ animationDelay: `${(items.length + i) * 45}ms` }} title={r.message}>
                  <span className="loc">{r.location}</span>{r.label ? <b className="lbl">{r.label}</b> : null}<em>{SHORT[r.code] || r.code}</em>
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>
    </article>
  )
}
