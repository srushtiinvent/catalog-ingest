import { useEffect, useRef, useState } from 'react'
import { checkRecord, getStatus, money } from './api.js'
import { PARTNERS, buildRecord } from './partners.js'

export default function Playground() {
  const names = Object.keys(PARTNERS)
  const [source, setSource] = useState(names[0])
  const p = PARTNERS[source]
  const [values, setValues] = useState(p.fields.map((f) => f.value))
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const seq = useRef(0)
  const [categories, setCategories] = useState({})

  // Each partner's allowed categories come from the server's config, so the page never disagrees with it.
  useEffect(() => {
    getStatus()
      .then((s) => setCategories(Object.fromEntries(s.sources.map((x) => [x.name, x.categories || []]))))
      .catch(() => {})
  }, [])

  function pick(name) {
    setSource(name)
    setValues(PARTNERS[name].fields.map((f) => f.value))
  }

  // Check the row a moment after the visitor stops typing.
  useEffect(() => {
    const n = ++seq.current
    const t = setTimeout(() => {
      checkRecord(source, buildRecord(p.fields, values))
        .then((r) => { if (n === seq.current) { setResult(r); setError('') } })
        .catch((e) => { if (n === seq.current) setError(e.message) })
    }, 250)
    return () => clearTimeout(t)
  }, [source, values])

  const set = (i, v) => setValues(values.map((x, j) => (j === i ? v : x)))
  const breakIt = (b) => {
    const i = p.fields.findIndex((f) => f.path === b.path)
    if (i >= 0) set(i, b.value)
  }
  const item = result?.ok ? result.item : null

  return (
    <div className="play" style={{ '--c': p.color }}>
      <div className="tabs" role="tablist">
        {names.map((n) => (
          <button key={n} role="tab" aria-selected={n === source} className={n === source ? 'on' : ''} onClick={() => pick(n)}
                  style={{ '--c': PARTNERS[n].color }}>
            {PARTNERS[n].emoji} {PARTNERS[n].title} <small>{PARTNERS[n].format}</small>
          </button>
        ))}
      </div>
      <div className="play-body">
        <div className="form">
          <p className="hint">These are <b>{p.title}'s own field names</b>. Each partner calls the same thing something different.</p>
          {p.fields.map((f, i) => (
            <label key={f.path}>
              <span>{f.label}</span>
              <input value={values[i]} maxLength={200} onChange={(e) => set(i, e.target.value)} />
              {f.category && categories[source]?.length ? (
                <div className="cats">
                  <small>Allowed:</small>
                  {categories[source].map((c) => (
                    <button key={c} type="button" className={'cat' + (c === values[i] ? ' on' : '')} onClick={() => set(i, c)}>{c}</button>
                  ))}
                </div>
              ) : null}
            </label>
          ))}
          <div className="breaks">
            <span>Quick ways to break it:</span>
            {p.breaks.map((b) => <button key={b.label} className="mini" onClick={() => breakIt(b)}>{b.label}</button>)}
            <button className="mini reset" onClick={() => pick(source)}>↺ reset</button>
          </div>
        </div>
        <div className="verdict" aria-live="polite">
          {error ? <div className="notice">{error}</div> : null}
          {result ? (
            <div className={`big-stamp ${result.ok ? 'yes' : 'no'}`} key={JSON.stringify(result)}>{result.ok ? 'ACCEPTED' : 'REJECTED'}</div>
          ) : null}
          {item ? (
            <div className="card-out">
              <div className="out-name">{item.name}</div>
              <div className="out-price">{money(item.price.amount, item.price.currency)} <small>{item.price.currency}</small></div>
              <dl>
                <dt>id</dt><dd>{item.item_id}</dd>
                <dt>category</dt><dd>{item.category}</dd>
                <dt>available</dt><dd>{item.available ? 'yes' : 'no'}</dd>
                {item.modifiers.length ? <><dt>add-ons</dt><dd>{item.modifiers.map((m) => `${m.name} +${money(m.price.amount, m.price.currency)}`).join(', ')}</dd></> : null}
              </dl>
              <p className="hint">This is what the clean catalog stores, whatever the partner sent.</p>
            </div>
          ) : null}
          {result && !result.ok ? (
            <div className="card-out bad">
              <div className="why">{result.message}</div>
              <dl><dt>code</dt><dd>{result.code}</dd>{result.field ? <><dt>field</dt><dd>{result.field}</dd></> : null}</dl>
              <p className="hint">In a real run this row goes on the rejection slip with its line number, and the rest of the feed still goes through.</p>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  )
}
