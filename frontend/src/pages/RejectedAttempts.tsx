import { useEffect, useState } from 'react'
import { api, errorText } from '../api'
import { RequireRole } from '../auth'
import type { RejectedLog } from '../types'

function Log() {
  const [data, setData] = useState<RejectedLog | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let live = true
    api<RejectedLog>('/audit/rejected')
      .then((d) => live && setData(d))
      .catch((e) => live && setError(errorText(e)))
    return () => {
      live = false
    }
  }, [])

  return (
    <>
      <h1>Rejected attempts</h1>
      {error && <p role="alert" className="bad">{error}</p>}
      {data &&
        (data.chain_ok ? (
          <p className="ok">Audit chain intact ({data.rows.length} entries shown).</p>
        ) : (
          <p role="alert" className="bad">The audit chain failed verification: {data.chain_reason}</p>
        ))}
      {data && (
        <div className="table-wrap"><div className="table-wrap"><table>
          <thead><tr><th>#</th><th>Time</th><th>Organization</th><th>Action</th><th>Reason</th><th>Detail</th></tr></thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.seq}><td>{r.seq}</td><td>{r.ts}</td><td>{r.actor_org}</td><td>{r.action}</td><td>{r.reason_code}</td><td>{r.detail}</td></tr>
            ))}
          </tbody>
        </table></div></div>
      )}
    </>
  )
}

export default function RejectedAttempts() {
  return (
    <RequireRole role="auditor">
      <Log />
    </RequireRole>
  )
}
