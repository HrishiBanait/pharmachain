import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api, ApiError } from '../api'
import type { Scan } from '../types'

type State = { kind: 'loading' } | { kind: 'ok'; data: Scan } | { kind: 'missing' } | { kind: 'error' }

export default function ScanPage() {
  const { serial = '' } = useParams()
  const [state, setState] = useState<State>({ kind: 'loading' })
  // A scan is COUNTED by the server, so it must be requested exactly once per page load, even when React
  // re-runs effects in development. The request is kept in a ref (refs survive that simulated remount).
  const request = useRef<{ serial: string; promise: Promise<Scan> } | null>(null)

  useEffect(() => {
    let live = true
    if (request.current?.serial !== serial) {
      request.current = { serial, promise: api<Scan>(`/v/${encodeURIComponent(serial)}`, { auth: false }) }
    }
    request.current.promise
      .then((data) => live && setState({ kind: 'ok', data }))
      .catch((e) => live && setState(e instanceof ApiError && e.status === 404 ? { kind: 'missing' } : { kind: 'error' }))
    return () => {
      live = false
    }
  }, [serial])

  if (state.kind === 'loading') return <p>Checking this pack…</p>
  if (state.kind === 'missing')
    return (
      <>
        <h1>Pack verification</h1>
        <p role="alert" className="bad">This pack is not registered. Do not rely on this code: check the physical pack and report it.</p>
      </>
    )
  if (state.kind === 'error') return <p role="alert" className="bad">Verification is unavailable right now. Try again later.</p>
  const d = state.data
  return (
    <>
      <h1>Pack verification</h1>
      {d.possible_copy ? <p role="alert" className="warn">{d.message}</p> : <p className="ok">{d.message}</p>}
      {d.product && (
        <div className="card">
          <h2>{d.product.medicineName}</h2>
          <p>{d.product.strength}, {d.product.dosageForm}</p>
        </div>
      )}
      {d.batch && (
        <div className="card">
          <p>Batch {d.batch.batchId}: {d.batch.status}, expires {d.batch.expiryDate}</p>
          {d.expired && <p role="alert" className="bad">This batch is past its expiry date.</p>}
        </div>
      )}
      {d.ledger === 'unavailable' && <p>The batch record could not be loaded right now; your scan was still counted.</p>}
      <p>A repeated scan is a prompt to check the pack, not proof of a counterfeit.</p>
    </>
  )
}
