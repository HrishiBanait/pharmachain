import { useEffect, useState } from 'react'
import { api, errorText } from '../api'
import { RequireRole } from '../auth'
import type { DuplicateRow } from '../types'

function List() {
  const [rows, setRows] = useState<DuplicateRow[] | null>(null)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')

  const load = () =>
    api<DuplicateRow[]>('/serials/duplicates')
      .then(setRows)
      .catch((e) => setError(errorText(e)))

  useEffect(() => {
    void load()
  }, [])

  async function sync() {
    setError('')
    setStatus('')
    try {
      const r = await api<{ recorded: number; failed: number }>('/serials/sync', { method: 'POST' })
      setStatus(`Recorded ${r.recorded} on the ledger, ${r.failed} failed.`)
      await load()
    } catch (e) {
      setError(errorText(e))
    }
  }

  return (
    <>
      <h1>Duplicate scans</h1>
      <p>Packs verified more than once. This can mean a copied code; it is not proof.</p>
      <p><button type="button" onClick={sync}>Sync with ledger</button></p>
      {error && <p role="alert" className="bad">{error}</p>}
      {status && <p role="status" className="ok">{status}</p>}
      {rows?.length === 0 && <p>No duplicate scans.</p>}
      {rows && rows.length > 0 && (
        <div className="table-wrap"><div className="table-wrap"><table>
          <thead><tr><th>Pack</th><th>Batch</th><th>Scans</th><th>First scan</th><th>Last scan</th><th>On ledger</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.serial_ref}><td>{r.serial_ref}</td><td>{r.batch_id}</td><td>{r.scan_count}</td><td>{r.first_scan_ts}</td><td>{r.last_scan_ts}</td><td>{r.recorded_on_chain}</td></tr>
            ))}
          </tbody>
        </table></div></div>
      )}
    </>
  )
}

export default function Duplicates() {
  return (
    <RequireRole role="auditor">
      <List />
    </RequireRole>
  )
}
