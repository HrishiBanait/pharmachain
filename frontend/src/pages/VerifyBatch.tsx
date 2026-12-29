import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api, ApiError } from '../api'
import type { BatchView } from '../types'

type State = { kind: 'loading' } | { kind: 'ok'; data: BatchView } | { kind: 'missing' } | { kind: 'error' }

export default function VerifyBatch() {
  const { batch = '' } = useParams()
  const [state, setState] = useState<State>({ kind: 'loading' })

  useEffect(() => {
    let live = true
    api<BatchView>(`/verify/${encodeURIComponent(batch)}`, { auth: false })
      .then((data) => live && setState({ kind: 'ok', data }))
      .catch((e) => live && setState(e instanceof ApiError && e.status === 404 ? { kind: 'missing' } : { kind: 'error' }))
    return () => {
      live = false
    }
  }, [batch])

  if (state.kind === 'loading') return <p>Loading…</p>
  if (state.kind === 'missing') return <p role="alert" className="bad">Batch {batch} is not registered.</p>
  if (state.kind === 'error') return <p role="alert" className="bad">Verification is unavailable right now. Try again later.</p>
  const { product, batch: b, expired, has_flagged_transfers } = state.data
  return (
    <>
      <h1>Batch {b.batchId}</h1>
      <div className="card">
        <h2>{product.medicineName}</h2>
        <p>{product.strength}, {product.dosageForm}</p>
        <p>Status: {b.status}. Expires {b.expiryDate}.</p>
        {expired && <p role="alert" className="bad">This batch is past its expiry date.</p>}
        {b.status !== 'ACTIVE' && <p role="alert" className="warn">This batch is {b.status.toLowerCase()}: do not dispense it.</p>}
        {has_flagged_transfers && <p className="warn">One or more transfers of this batch are marked for review. This is a prompt to look closer, not a finding.</p>}
      </div>
    </>
  )
}
