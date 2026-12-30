import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { RequireRole } from '../auth'
import type { AdminUser, OrgRole } from '../types'
import { newRequestId } from '../util'

function AdminPage() {
  const [users, setUsers] = useState<AdminUser[] | null>(null)
  const [orgs, setOrgs] = useState<OrgRole[]>([])
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [form, setForm] = useState({ username: '', org: '', password: '' })
  const [pOrg, setPOrg] = useState('')
  const [pStatus, setPStatus] = useState('ACTIVE')

  const load = useCallback(async () => {
    try {
      const [u, o] = await Promise.all([api<AdminUser[]>('/admin/users'), api<OrgRole[]>('/admin/orgs')])
      setUsers(u)
      setOrgs(o)
    } catch (e) {
      setError(errorText(e))
    }
  }, [])
  useEffect(() => {
    void load()
  }, [load])

  const userOrg = form.org || orgs[0]?.org || ''
  const userRole = orgs.find((o) => o.org === userOrg)?.role ?? ''
  const partOrg = pOrg || orgs[0]?.org || ''
  const partRole = orgs.find((o) => o.org === partOrg)?.role ?? ''

  function reset() {
    setError('')
    setStatus('')
  }

  async function createUser(e: FormEvent) {
    e.preventDefault()
    reset()
    try {
      await api('/admin/users', { method: 'POST', body: { username: form.username.trim(), org: userOrg, role: userRole, password: form.password } })
      setStatus(`User ${form.username.trim()} created.`)
      setForm({ username: '', org: '', password: '' })
      await load()
    } catch (err) {
      setError(errorText(err))
    }
  }

  async function toggle(u: AdminUser) {
    reset()
    try {
      await api(`/admin/users/${encodeURIComponent(u.username)}/active`, { method: 'POST', body: { active: !u.active } })
      setStatus(`${u.username} is now ${u.active ? 'inactive' : 'active'}.`)
      await load()
    } catch (err) {
      setError(errorText(err))
    }
  }

  async function updateParticipant(e: FormEvent) {
    e.preventDefault()
    reset()
    try {
      await api('/admin/participants', { method: 'POST', body: { request_id: newRequestId('pt'), org: partOrg, role: partRole, status: pStatus } })
      setStatus(`Participant ${partOrg} is now ${pStatus}.`)
    } catch (err) {
      setError(errorText(err))
    }
  }

  return (
    <>
      <h1>Participants and users</h1>
      {error && <p role="alert" className="bad">{error}</p>}
      {status && <p role="status" className="ok">{status}</p>}

      <h2>Users</h2>
      {users === null && !error && <p>Loading…</p>}
      {users && (
        <table>
          <thead><tr><th>Username</th><th>Organization</th><th>Role</th><th>Status</th><th></th></tr></thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.username}>
                <td>{u.username}</td><td>{u.org}</td><td>{u.role}</td><td>{u.active ? 'active' : 'inactive'}</td>
                <td>
                  <button type="button" aria-label={`${u.active ? 'Deactivate' : 'Activate'} ${u.username}`} onClick={() => toggle(u)}>
                    {u.active ? 'Deactivate' : 'Activate'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {orgs.length === 0 ? (
        <p>Loading organizations…</p>
      ) : (
        <>
          <form onSubmit={createUser} className="card">
            <h2>Create a user</h2>
            <label htmlFor="u-name">New username</label>
            <input
              id="u-name"
              autoComplete="off"
              value={form.username}
              onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))}
            />

            <label htmlFor="u-org">Organization</label>
            <select
              id="u-org"
              value={userOrg}
              onChange={(e) => setForm((f) => ({ ...f, org: e.target.value }))}
            >
              {orgs.map((o) => (
                <option key={o.org} value={o.org}>{o.org}</option>
              ))}
            </select>

            <p>Role: {userRole}</p>

            <label htmlFor="u-pw">Password</label>
            <input
              id="u-pw"
              type="password"
              autoComplete="new-password"
              value={form.password}
              onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
            />

            <p>At least 12 characters.</p>
            <p><button type="submit">Create user</button></p>
          </form>

          <form onSubmit={updateParticipant} className="card">
            <h2>Participant status on the ledger</h2>
            <p>Suspending or revoking an organization blocks all its new transactions. History is kept.</p>

            <label htmlFor="p-org">Participant organization</label>
            <select
              id="p-org"
              value={partOrg}
              onChange={(e) => setPOrg(e.target.value)}
            >
              {orgs.map((o) => (
                <option key={o.org} value={o.org}>{o.org}</option>
              ))}
            </select>

            <label htmlFor="p-status">Credential status</label>
            <select
              id="p-status"
              value={pStatus}
              onChange={(e) => setPStatus(e.target.value)}
            >
              <option value="ACTIVE">ACTIVE</option>
              <option value="SUSPENDED">SUSPENDED</option>
              <option value="REVOKED">REVOKED</option>
            </select>

            <p><button type="submit">Update participant</button></p>
          </form>
        </>
      )}
    </>
  )
}

export default function Admin() {
  return (
    <RequireRole role="auditor">
      <AdminPage />
    </RequireRole>
  )
}