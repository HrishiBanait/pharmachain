import { Link, Route, Routes } from 'react-router-dom'
import { useAuth } from './auth'
import Admin from './pages/Admin'
import Dashboard from './pages/Dashboard'
import Duplicates from './pages/Duplicates'
import History from './pages/History'
import Home from './pages/Home'
import Login from './pages/Login'
import RejectedAttempts from './pages/RejectedAttempts'
import ReviewQueue from './pages/ReviewQueue'
import ScanPage from './pages/ScanPage'
import VerifyBatch from './pages/VerifyBatch'

function Header() {
  const { user, logout } = useAuth()
  return (
    <header className="bar">
      <Link to="/" className="brand">PharmaChain</Link>
      <nav>
        {user && user.role !== 'auditor' && <Link to="/dashboard">My dashboard</Link>}
        {user && <Link to="/history">Batch history</Link>}
        {user?.role === 'auditor' && (
          <>
            <Link to="/auditor/review">Review queue</Link>
            <Link to="/auditor/rejected">Rejected attempts</Link>
            <Link to="/auditor/duplicates">Duplicate scans</Link>
            <Link to="/admin">Administration</Link>
          </>
        )}
        {user ? (
          <>
            <span>Signed in as {user.org} ({user.role})</span>
            <button type="button" onClick={logout}>Sign out</button>
          </>
        ) : (
          <Link to="/login">Sign in</Link>
        )}
      </nav>
    </header>
  )
}

export default function App() {
  return (
    <>
      <Header />
      <main>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/login" element={<Login />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/verify/:batch" element={<VerifyBatch />} />
          <Route path="/v/:serial" element={<ScanPage />} />
          <Route path="/auditor/review" element={<ReviewQueue />} />
          <Route path="/auditor/rejected" element={<RejectedAttempts />} />
          <Route path="/auditor/duplicates" element={<Duplicates />} />
          <Route path="/history" element={<History />} />
          <Route path="/history/:batch" element={<History />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="*" element={<p role="alert">Page not found.</p>} />
        </Routes>
      </main>
    </>
  )
}