import { Navigate } from 'react-router-dom'
import { useAuth } from '../auth'
import Holder from './Holder'
import Manufacturer from './Manufacturer'

export default function Dashboard() {
  const { user, loading } = useAuth()
  if (loading) return <p>Loading…</p>
  if (!user) return <Navigate to="/login" replace state={{ from: '/dashboard' }} />
  if (user.role === 'manufacturer') return <Manufacturer />
  if (user.role === 'auditor') return <Navigate to="/auditor/review" replace />
  return <Holder />
}
