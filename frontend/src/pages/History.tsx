import { useEffect, useState, type FormEvent } from 'react'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { api, ApiError } from '../api'
import { useAuth } from '../auth'
import { buildTimeline, type HistoryView, type TimelineEvent } from '../history'

type State =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'ok'; events: TimelineEvent[] }
  | { kind: 'forbidden' }
  | { kind: 'missing' }
  | { kind: 'error' }

const BATCH_RE = /^[A-Za-z0-9._-]{1,64}$/

export default function History() {
  const { batch } = useParams()
  const { user, loading } = useAuth()
  const navigate = useNavigate()
  const [entry, setEntry] = useState('')
  const [formError, setFormError] = useState('')
  const [state, setState] = useState<State>({ kind: 'idle' })

  useEffect(() => {
    if (!batch || !user) return
    let live = true
    setState({ kind: 'loading' })
    api<HistoryView>(`/batches/${encodeURIComponent(batch)}/history`)
      .then((h) => live && setState({ kind: 'ok', events: buildTimeline(h) }))
      .catch((e) => {
        if (!live) return
        if (e instanceof ApiError && e.status === 403) setState({ kind: 'forbidden' })
        else if (e instanceof ApiError && e.status === 404) setState({ kind: 'missing' })
        else setState({ kind: 'error' })
      })
    return () => {
      live = false
    }
  }, [batch, user])

  if (loading) return <p>Loading…</p>
  if (!user) return <Navigate to="/login" replace state={{ from: batch ? `/history/${batch}` : '/history' }} />

  function submit(e: FormEvent) {
    e.preventDefault()
    const id = entry.trim()
    if (!BATCH_RE.test(id)) return setFormError('Use 1 to 64 letters, digits, dots, dashes or underscores.')
    setFormError('')
    navigate(`/history/${encodeURIComponent(id)}`)
  }

  return (
    <>
      <h1>Batch history</h1>
      <form onSubmit={submit}>
        <label htmlFor="history-batch">Batch ID</label>
        <input id="history-batch" value={entry} onChange={(e) => setEntry(e.target.value)} />
        <p><button type="submit">Show history</button></p>
        {formError && <p role="alert" className="bad">{formError}</p>}
      </form>
      {state.kind === 'loading' && <p>Loading history…</p>}
      {state.kind === 'forbidden' && <p role="alert" className="bad">You have no custody relationship with this batch, so its history is not available to you.</p>}
      {state.kind === 'missing' && <p role="alert" className="bad">Batch {batch} is not registered.</p>}
      {state.kind === 'error' && <p role="alert" className="bad">The history is unavailable right now. Try again later.</p>}
      {state.kind === 'ok' && (
        <>
          <h2>Batch {batch}</h2>
          {state.events.length === 0 ? (
            <p>No recorded events.</p>
          ) : (
            <ol>
              {state.events.map((ev, i) => (
                <li key={i} className={ev.flagged ? 'warn' : undefined}>
                  <strong>{ev.ts}</strong> {ev.text}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </>
  )
}
