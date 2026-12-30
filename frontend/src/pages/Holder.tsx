import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { useAuth } from '../auth'
import Inventory from '../components/Inventory'
import ShipForm from '../components/ShipForm'
import type { Holding, Incoming } from '../types'
import { newRequestId } from '../util'

function ReceiveRow({ item, onDone }: { item: Incoming; onDone: () => void }) {
  const [qty, setQty] = useState(String(item.qty))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    const n = Number(qty)
    if (!Number.isInteger(n) || n < 0 || n > item.qty) return setError(`Enter a whole number from 0 to ${item.qty}.`)
    setBusy(true)
    try {
      await api(`/batches/${encodeURIComponent(item.batchId)}/receive`, {
        method: 'POST',
        body: { request_id: newRequestId('rc'), transfer_id: item.transferId, received_qty: n },
      })
      onDone()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="card">
      <p>
        Shipment <strong>{item.transferId}</strong> of batch {item.batchId} from {item.fromOrg}: {item.qty} units
        {item.flagged && <span className="warn"> Marked for review</span>}
      </p>
      <label htmlFor={`rq-${item.transferId}`}>Received quantity</label>
      <input
        id={`rq-${item.transferId}`}
        type="number"
        min="0"
        step="1"
        value={qty}
        onChange={(e) => setQty(e.target.value)}
      />

      <p>If fewer units arrived, enter the number you actually received; the shortfall is recorded as a discrepancy.</p>
      <p><button type="submit" disabled={busy}>Confirm receipt</button></p>
      {error && <p role="alert" className="bad">{error}</p>}
    </form>
  )
}

export default function Holder() {
  const { user } = useAuth()
  const [incoming, setIncoming] = useState<Incoming[] | null>(null)
  const [holdings, setHoldings] = useState<Holding[] | null>(null)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  const load = useCallback(async () => {
    try {
      const [i, h] = await Promise.all([api<Incoming[]>('/incoming'), api<Holding[]>('/inventory')])
      setIncoming(i)
      setHoldings(h)
      setError('')
    } catch (e) {
      setError(errorText(e))
    }
  }, [])
  useEffect(() => {
    void load()
  }, [load])

  return (
    <>
      <h1>Stock dashboard</h1>
      {error && <p role="alert" className="bad">{error}</p>}
      {status && <p role="status" className="ok">{status}</p>}
      <h2>Incoming shipments</h2>
      {incoming?.length === 0 && <p>No shipments are waiting for you.</p>}
      {incoming?.map((i) => (
        <ReceiveRow
          key={i.transferId}
          item={i}
          onDone={() => {
            setStatus('Receipt recorded.')
            void load()
          }}
        />
      ))}
      <h2>Your stock</h2>
      <Inventory items={holdings} />
      {user && <ShipForm role={user.role} holdings={holdings} onDone={() => void load()} />}
    </>
  )
}