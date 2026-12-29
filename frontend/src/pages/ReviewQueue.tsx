import { useEffect, useState } from 'react'
import { api, errorText } from '../api'
import { RequireRole } from '../auth'
import type { Assessment } from '../types'

function Queue() {
  const [items, setItems] = useState<Assessment[] | null>(null)
  const [notes, setNotes] = useState<Record<string, string>>({})
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  useEffect(() => {
    let live = true
    api<Assessment[]>('/assessments/pending')
      .then((d) => live && setItems(d))
      .catch((e) => live && setError(errorText(e)))
    return () => {
      live = false
    }
  }, [])

  async function decide(id: string, decision: 'CLEARED' | 'ESCALATED') {
    setError('')
    setStatus('')
    try {
      await api(`/assessments/${encodeURIComponent(id)}/review`, { method: 'POST', body: { decision, note: notes[id] ?? '' } })
      setItems((cur) => cur?.filter((a) => a.assessment_id !== id) ?? null)
      setStatus('Review recorded.')
    } catch (e) {
      setError(errorText(e))
    }
  }

  return (
    <>
      <h1>Review queue</h1>
      <p>Transfers the risk model marked for a human look. A flag is advisory: it is not a finding.</p>
      {error && <p role="alert" className="bad">{error}</p>}
      {status && <p role="status" className="ok">{status}</p>}
      {items === null && !error && <p>Loading…</p>}
      {items?.length === 0 && <p>Nothing is waiting for review.</p>}
      {items?.map((a) => (
        <div className="card" key={a.assessment_id}>
          <p>Transfer <strong>{a.transfer_id}</strong> of batch {a.batch_id}: {a.risk_band} risk (score {a.risk_score?.toFixed(3) ?? 'n/a'}, model {a.model_version})</p>
          <p>Reasons: {a.reason_codes.length ? a.reason_codes.join(', ') : 'none listed'}</p>
          <label htmlFor={`note-${a.assessment_id}`}>Note</label>
          <textarea id={`note-${a.assessment_id}`} value={notes[a.assessment_id] ?? ''} maxLength={1000}
            onChange={(e) => setNotes((n) => ({ ...n, [a.assessment_id]: e.target.value }))} />
          <p>
            <button type="button" onClick={() => decide(a.assessment_id, 'CLEARED')}>Clear</button>
            <button type="button" onClick={() => decide(a.assessment_id, 'ESCALATED')}>Escalate</button>
          </p>
        </div>
      ))}
    </>
  )
}

export default function ReviewQueue() {
  return (
    <RequireRole role="auditor">
      <Queue />
    </RequireRole>
  )
}
