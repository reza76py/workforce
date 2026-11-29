import { useEffect, useState } from 'react'
import DemandForm from './DemandForm.jsx'
import './App.css'

const API_URL = 'http://127.0.0.1:8000/api/employees/'

const LABELS = {
  senior: 'Senior',
  medium: 'Medium',
  beginner: 'Beginner',
  full_time: 'Full time',
  part_time: 'Part time',
  casual: 'Casual',
}

function App() {
  const [employees, setEmployees] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    fetch(API_URL)
      .then((res) => {
        if (!res.ok) throw new Error(`Server responded ${res.status}`)
        return res.json()
      })
      .then((data) => setEmployees(data))
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [])

  return (
    <main className="page">
      <DemandForm />

      <h1>Employees</h1>

      {loading && <p className="status">Loading employees…</p>}

      {error && (
        <p className="status error">
          Could not load employees: {error}. Is the Django server running on
          port 8000?
        </p>
      )}

      {!loading && !error && employees.length === 0 && (
        <p className="status">No employees yet. Add some in the Django admin.</p>
      )}

      {!loading && !error && employees.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Experience</th>
              <th>Type</th>
              <th>Active</th>
            </tr>
          </thead>
          <tbody>
            {employees.map((e) => (
              <tr key={e.id}>
                <td>{e.name}</td>
                <td>{LABELS[e.experience_level] ?? e.experience_level}</td>
                <td>{LABELS[e.employment_type] ?? e.employment_type}</td>
                <td>{e.active ? 'Yes' : 'No'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  )
}

export default App
