async function call(path, options) {
  const r = await fetch(path, options)
  if (!r.ok) {
    let message = `The server answered ${r.status}.`
    try {
      const body = await r.json()
      if (typeof body.detail === 'string') message = body.detail
    } catch { /* not JSON */ }
    throw new Error(message)
  }
  return r.json()
}

export const getStatus = () => call('/api/status')
export const getItems = (s) => call(`/api/sources/${s}/items`)
export const getRejections = (s) => call(`/api/sources/${s}/rejections?limit=200`)
export const getFeed = (s) => call(`/api/sources/${s}/feed?lines=60`)
export const runAll = () => call('/api/run', { method: 'POST' })
export const checkRecord = (source, record) => call('/api/check', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ source, record }),
})

export function money(amount, currency = 'INR') {
  const n = Number(amount)
  if (Number.isNaN(n)) return `${amount} ${currency}`
  return new Intl.NumberFormat('en-IN', { style: 'currency', currency, maximumFractionDigits: 2 }).format(n)
}

export function ago(iso) {
  if (!iso) return 'never'
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000)
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return `${Math.round(s / 86400)} days ago`
}

export const getSandbox = (s) => call(`/api/sources/${s}/sandbox`)
export const sendSandbox = (source, rows, previous) => call('/api/sandbox', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ source, rows, previous }),
})
