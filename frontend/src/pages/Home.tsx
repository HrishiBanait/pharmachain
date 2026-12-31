import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'

const BATCH_RE = /^[A-Za-z0-9._-]{1,64}$/

export default function Home() {
  const [batch, setBatch] = useState('')
  const [error, setError] = useState('')
  const navigate = useNavigate()

  function submit(e: FormEvent) {
    e.preventDefault()
    const id = batch.trim()
    if (!BATCH_RE.test(id)) {
      setError('Use 1 to 64 letters, digits, dots, dashes or underscores.')
      return
    }
    navigate(`/verify/${encodeURIComponent(id)}`)
  }

  return (
    <>
      <h1>Verify a medicine batch</h1>
      <p>Enter a batch id, or scan the QR code on a pack to check that single pack.</p>
      <form onSubmit={submit} className="card narrow">
        <label htmlFor="batch">Batch ID</label>
        <input id="batch" value={batch} onChange={(e) => setBatch(e.target.value)} />
        <p><button type="submit">Verify batch</button></p>
        {error && <p role="alert" className="bad">{error}</p>}
      </form>
    </>
  )
}
