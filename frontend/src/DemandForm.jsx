import { useEffect, useState } from 'react'

const API = '/api'

const EMPTY = { department: '', date: '', hour: '', expected_customers: '', cages_waiting: '' }

const FIELD_LABELS = {
  department: 'Department',
  date: 'Date',
  hour: 'Hour',
  expected_customers: 'Expected customers',
  cages_waiting: 'Cages waiting',
}

// Turn DRF's {"field": ["msg"], "non_field_errors": ["msg"]} into readable lines.
function formatErrors(data) {
  if (!data || typeof data !== 'object') return ['Something went wrong.']
  return Object.entries(data).flatMap(([field, msgs]) =>
    [].concat(msgs).map((m) =>
      field === 'non_field_errors' || field === 'detail' ? m : `${FIELD_LABELS[field] ?? field}: ${m}`,
    ),
  )
}

function DemandForm() {
  const [departments, setDepartments] = useState([])
  const [departmentsError, setDepartmentsError] = useState(null)
  const [form, setForm] = useState(EMPTY)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState(null) // { type: 'success' | 'error', lines: [...] }

  useEffect(() => {
    fetch(`${API}/departments/`)
      .then((res) => {
        if (!res.ok) throw new Error(`Server responded ${res.status}`)
        return res.json()
      })
      .then(setDepartments)
      .catch((err) => setDepartmentsError(err.message))
  }, [])

  const update = (field) => (e) => setForm({ ...form, [field]: e.target.value })

  const handleSubmit = async (e) => {
    e.preventDefault()
    setSaving(true)
    setMessage(null)
    try {
      const res = await fetch(`${API}/demand/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          department: Number(form.department),
          date: form.date,
          hour: Number(form.hour),
          expected_customers: Number(form.expected_customers),
          cages_waiting: Number(form.cages_waiting),
        }),
      })
      const data = await res.json().catch(() => null)
      if (res.ok) {
        const departmentName = departments.find((d) => d.id === data.department)?.name ?? data.department
        setMessage({
          type: 'success',
          lines: [`Saved: ${departmentName}, ${data.date} at ${String(data.hour).padStart(2, '0')}:00.`],
        })
        setForm({ ...EMPTY, department: form.department, date: form.date }) // keep department + date for quick entry
      } else {
        setMessage({ type: 'error', lines: formatErrors(data) })
      }
    } catch (err) {
      setMessage({ type: 'error', lines: [`Could not reach the server: ${err.message}`] })
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="card">
      <h2>Enter demand</h2>
      {departmentsError && <p className="status error">Could not load departments: {departmentsError}</p>}
      <form className="demand-form" onSubmit={handleSubmit}>
        <label>
          Department
          <select value={form.department} onChange={update('department')} required>
            <option value="">Select a department…</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Date
          <input type="date" value={form.date} onChange={update('date')} required />
        </label>
        <label>
          Hour (0–23)
          <input type="number" min="0" max="23" step="1" value={form.hour} onChange={update('hour')} required />
        </label>
        <label>
          Expected customers
          <input
            type="number"
            min="0"
            step="1"
            value={form.expected_customers}
            onChange={update('expected_customers')}
            required
          />
        </label>
        <label>
          Cages waiting
          <input type="number" min="0" step="1" value={form.cages_waiting} onChange={update('cages_waiting')} required />
        </label>
        <button type="submit" disabled={saving}>
          {saving ? 'Saving…' : 'Save'}
        </button>
      </form>
      {message && (
        <div className={`status ${message.type}`} role="status">
          {message.lines.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      )}
    </section>
  )
}

export default DemandForm
