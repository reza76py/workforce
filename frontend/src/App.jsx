import { useState } from 'react'
import HistoryView from './HistoryView.jsx'
import PlanView from './PlanView.jsx'
import StaffManager from './StaffManager.jsx'
import './App.css'

function StaffPage() {
  return (
    <main className="page staff-page">
      <StaffManager />
    </main>
  )
}

// Floor plan is the main screen; staff management is one click away.
function App() {
  const [page, setPage] = useState('plan')
  return (
    <>
      <nav className="app-nav">
        <button type="button" aria-pressed={page === 'plan'} onClick={() => setPage('plan')}>
          Floor plan
        </button>
        <button type="button" aria-pressed={page === 'staff'} onClick={() => setPage('staff')}>
          Staff
        </button>
        <button type="button" aria-pressed={page === 'history'} onClick={() => setPage('history')}>
          History
        </button>
      </nav>
      {page === 'plan' && <PlanView />}
      {page === 'staff' && <StaffPage />}
      {page === 'history' && (
        <main className="page">
          <HistoryView />
        </main>
      )}
    </>
  )
}

export default App
