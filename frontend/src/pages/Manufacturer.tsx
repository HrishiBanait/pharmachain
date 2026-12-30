import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import Inventory from '../components/Inventory'
import ShipForm from '../components/ShipForm'
import type { Holding, IssuedSerials } from '../types'
import { newRequestId, svgDataUri } from '../util'

function Outcome({ ok, error }: { ok: string; error: string }) {
  return (
    <>
      {error && <p role="alert" className="bad">{error}</p>}
      {ok && <p role="status" className="ok">{ok}</p>}
    </>
  )
}

function RegisterProduct() {
  const [f, setF] = useState({ id: '', name: '', strength: '', form: '' })
  const [ok, setOk] = useState('')
  const [error, setError] = useState('')
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((c) => ({ ...c, [k]: e.target.value }))

  async function submit(e: FormEvent) {
    e.preventDefault()
    setOk('')
    setError('')
    try {
      await api('/products', { method: 'POST', body: { request_id: newRequestId(), product_id: f.id.trim(), name: f.name.trim(), strength: f.strength.trim(), dosage_form: f.form.trim() } })
      setOk(`Product ${f.id.trim()} registered.`)
    } catch (err) {
      setError(errorText(err))
    }
  }

  return (
    <form onSubmit={submit} className="card">
      <h2>Register a product</h2>
      <label htmlFor="p-id">New product ID</label>
      <input id="p-id" value={f.id} onChange={set('id')} />
      <label htmlFor="p-name">Medicine name</label>
      <input id="p-name" value={f.name} onChange={set('name')} />
      <label htmlFor="p-strength">Strength</label>
      <input id="p-strength" value={f.strength} onChange={set('strength')} />
      <label htmlFor="p-form">Dosage form</label>
      <input id="p-form" value={f.form} onChange={set('form')} />
      <p><button type="submit">Register product</button></p>
      <Outcome ok={ok} error={error} />
    </form>
  )
}

function RegisterBatch({ onDone }: { onDone: () => void }) {
  const [f, setF] = useState({ id: '', product: '', mfg: '', exp: '', qty: '', doc: '' })
  const [ok, setOk] = useState('')
  const [error, setError] = useState('')
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((c) => ({ ...c, [k]: e.target.value }))

  async function submit(e: FormEvent) {
    e.preventDefault()
    setOk('')
    setError('')

    const quantity = Number(f.qty)

    if (!f.id.trim() || !f.product.trim()) {
      setError('Batch ID and product ID are required.')
      return
    }

    if (!Number.isInteger(quantity) || quantity <= 0) {
      setError('Quantity must be a positive whole number.')
      return
    }

    if (!f.mfg || !f.exp || f.exp <= f.mfg) {
      setError('Expiry date must be after the manufacturing date.')
      return
    }

    if (f.doc.trim() && !/^[0-9a-fA-F]{64}$/.test(f.doc.trim())) {
      setError('Document hash must be a 64-character SHA-256 hash.')
      return
    }

    try {
      await api('/batches', {
        method: 'POST',
        body: {
          request_id: newRequestId(),
          batch_id: f.id.trim(),
          product_id: f.product.trim(),
          mfg_date: f.mfg,
          expiry_date: f.exp,
          initial_qty: quantity,
          doc_hash: f.doc.trim(),
        },
      })

      setOk(`Batch ${f.id.trim()} registered.`)
      onDone()
    } catch (err) {
      setError(errorText(err))
    }
  }

  return (
    <form onSubmit={submit} className="card">
      <h2>Register a batch</h2>
      <label htmlFor="b-id">Batch ID</label>
      <input id="b-id" value={f.id} onChange={set('id')} />
      <label htmlFor="b-product">Batch product ID</label>
      <input id="b-product" value={f.product} onChange={set('product')} />
      <label htmlFor="b-mfg">Manufacturing date</label>
      <input id="b-mfg" type="date" value={f.mfg} onChange={set('mfg')} />
      <label htmlFor="b-exp">Expiry date</label>
      <input id="b-exp" type="date" value={f.exp} onChange={set('exp')} />
      <label htmlFor="b-qty">Quantity</label>
      <input
        id="b-qty"
        type="number"
        min="1"
        step="1"
        value={f.qty}
        onChange={set('qty')}
      />
      <label htmlFor="b-doc">Document SHA-256 (optional)</label>
      <input id="b-doc" value={f.doc} onChange={set('doc')} />
      <p><button type="submit">Register batch</button></p>
      <Outcome ok={ok} error={error} />
    </form>
  )
}

function IssueSerials() {
  const [batch, setBatch] = useState('')
  const [count, setCount] = useState('1')
  const [issued, setIssued] = useState<IssuedSerials | null>(null)
  const [error, setError] = useState('')

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError('')
    setIssued(null)
    try {
      setIssued(await api<IssuedSerials>(`/batches/${encodeURIComponent(batch.trim())}/serials`, { method: 'POST', body: { count: Number(count) } }))
    } catch (err) {
      setError(errorText(err))
    }
  }

  return (
    <form onSubmit={submit} className="card">
      <h2>Issue QR codes for packs</h2>
      <label htmlFor="q-batch">QR batch ID</label>
      <input id="q-batch" value={batch} onChange={(e) => setBatch(e.target.value)} />
      <label htmlFor="q-count">How many packs</label>
      <input id="q-count" type="number" min="1" max="100" value={count} onChange={(e) => setCount(e.target.value)} />
      <p><button type="submit">Generate QR codes</button></p>
      {error && <p role="alert" className="bad">{error}</p>}
      {issued && (
        <ul>
          {issued.serials.map((s) => (
            <li key={s.serial_id}>
              <img src={svgDataUri(s.qr_svg)} alt="QR code" width="120" height="120" />
              <br />
              <code>{s.url}</code>
            </li>
          ))}
        </ul>
      )}
    </form>
  )
}

export default function Manufacturer() {
  const [holdings, setHoldings] = useState<Holding[] | null>(null)
  const [error, setError] = useState('')
  const load = useCallback(() => {
    api<Holding[]>('/inventory')
      .then((d) => {
        setHoldings(d)
        setError('')
      })
      .catch((e) => setError(errorText(e)))
  }, [])
  useEffect(load, [load])

  return (
    <>
      <h1>Manufacturer dashboard</h1>
      <RegisterProduct />
      <RegisterBatch onDone={load} />
      <IssueSerials />
      <h2>Your stock</h2>
      {error && <p role="alert" className="bad">{error}</p>}
      <Inventory items={holdings} />
      <ShipForm role="manufacturer" holdings={holdings} onDone={load} />
    </>
  )
}