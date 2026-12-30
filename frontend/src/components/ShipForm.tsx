import { useState, type FormEvent } from 'react'
import { api, ApiError, errorText } from '../api'
import type { Holding, TransferResult } from '../types'
import { newRequestId, RECIPIENTS } from '../util'

const UNKNOWN_OUTCOME =
  'The ledger did not confirm this transfer. It may or may not have been recorded: check your stock and incoming lists before trying again.'

export default function ShipForm({ role, holdings, onDone }: { role: string; holdings: Holding[] | null; onDone: () => void }) {
  const rule = RECIPIENTS[role]
  const shippable = (holdings ?? []).filter((h) => h.availableQty > 0)
  const [batch, setBatch] = useState('')
  const [to, setTo] = useState('')
  const [qty, setQty] = useState('')
  const [result, setResult] = useState<TransferResult | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (!rule) return null
  const chosenBatch = batch || shippable[0]?.batchId || ''
  const chosenTo = to || rule.orgs[0]

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    setResult(null)
    const n = Number(qty)
    if (!chosenBatch) return setError('You have no stock to ship.')
    if (!Number.isInteger(n) || n <= 0) return setError('Enter a whole number greater than zero.')
    setBusy(true)
    try {
      const r = await api<TransferResult>('/transfers', {
        method: 'POST',
        body: { request_id: newRequestId('rq'), transfer_id: newRequestId('t'), batch_id: chosenBatch, to_org: chosenTo, qty: n, type: rule.type },
      })
      setResult(r)
      setQty('')
      onDone()
    } catch (err) {
      setError(err instanceof ApiError && [500, 502, 503].includes(err.status) ? UNKNOWN_OUTCOME : errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="card">
      <h2>Ship stock</h2>
      {rule.type === 'RETURN' && <p>Pharmacies return stock to the distributor.</p>}
      <label htmlFor="ship-batch">Batch</label>
      <select id="ship-batch" value={chosenBatch} onChange={(e) => setBatch(e.target.value)}>
        {shippable.map((h) => (
          <option key={h.batchId} value={h.batchId}>{h.batchId} ({h.availableQty} available)</option>
        ))}
      </select>
      <label htmlFor="ship-to">Recipient</label>
      <select id="ship-to" value={chosenTo} onChange={(e) => setTo(e.target.value)}>
        {rule.orgs.map((o) => (
          <option key={o} value={o}>{o}</option>
        ))}
      </select>
      <label htmlFor="ship-qty">Quantity</label>
      <input id="ship-qty" type="number" min="1" value={qty} onChange={(e) => setQty(e.target.value)} />
      <p><button type="submit" disabled={busy}>Ship stock</button></p>
      {error && <p role="alert" className="bad">{error}</p>}
      {result && (
        <div role="status" className="ok">
          <p>Transfer {result.transfer.transferId} sent: {result.transfer.qty} units to {result.transfer.toOrg}.</p>
          <p>
            {result.risk.risk_band
              ? `Risk: ${result.risk.risk_band} (score ${result.risk.risk_score === null ? 'n/a' : result.risk.risk_score.toFixed(3)})`
              : 'Risk screening was unavailable for this transfer.'}
          </p>
          {result.flagged_for_review && <p className="warn">Marked for review by an auditor. The transfer went through; the flag is advisory.</p>}
        </div>
      )}
    </form>
  )
}
