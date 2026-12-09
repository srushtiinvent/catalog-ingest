import { GAP_NOTES, PARTNERS } from './partners.js'

export default function Gaps({ sources, repo }) {
  return (
    <div className="gaps">
      <p className="lead small">
        Partners send fields the catalog has nowhere to put. Instead of silently dropping them, every run counts them,
        so the catalog model can be improved. These come straight from the last run.
      </p>
      <div className="gap-grid">
        {sources.map((s) => {
          const fields = Object.entries(s.last_run?.metrics?.unmapped_fields || {})
          const p = PARTNERS[s.name] || { title: s.name, emoji: '📦', color: 'var(--grape)' }
          return (
            <div className="gap-card" key={s.name} style={{ '--c': p.color }}>
              <b>{p.emoji} {p.title}</b>
              {fields.length === 0 ? <span className="muted">Everything fit.</span> : (
                <ul>
                  {fields.map(([f, n]) => (
                    <li key={f}><code>{f}</code> <span className="n">×{n}</span>{GAP_NOTES[f] ? <em> {GAP_NOTES[f]}</em> : null}</li>
                  ))}
                </ul>
              )}
            </div>
          )
        })}
      </div>
      <p className="muted">
        What I'd change in the catalog model because of this: <a href={`${repo}/blob/main/docs/catalog-model-gaps.md`} target="_blank" rel="noreferrer">docs/catalog-model-gaps.md</a>
      </p>
    </div>
  )
}
