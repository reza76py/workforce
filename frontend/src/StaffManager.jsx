import { useCallback, useEffect, useState } from 'react'

const API = '/api/employees/'

const EXPERIENCE = [
  ['senior', 'Senior'],
  ['medium', 'Medium'],
  ['beginner', 'Beginner'],
]
const LABELS = Object.fromEntries(EXPERIENCE)

// Default shift for a new employee: today (browser's local date), 08:00 to 16:00.
// The operator can change any of these before adding.
const DEFAULT_START = '08:00'
const DEFAULT_END = '16:00'

function localToday() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

// A fresh add-form, computed each time so "today" is still right after midnight.
const newForm = () => ({
  name: '',
  experience_level: 'medium',
  work_day: localToday(),
  start_time: DEFAULT_START,
  end_time: DEFAULT_END,
  active: true,
})

// Turn DRF's {"field": ["msg"]} into readable lines.
async function readErrors(res) {
  const body = await res.json().catch(() => null)
  if (!body || typeof body !== 'object') return [`Server responded ${res.status}`]
  const names = { name: 'Name', experience_level: 'Experience', work_day: 'Day', start_time: 'Start', end_time: 'End' }
  return Object.entries(body).flatMap(([field, msgs]) =>
    [].concat(msgs).map((m) => (field === 'non_field_errors' || field === 'detail' ? m : `${names[field] ?? field}: ${m}`)),
  )
}

// API times come back as "06:00:00"; <input type="time"> and the table use "06:00".
const hhmm = (t) => (t ? t.slice(0, 5) : '')

// "2026-12-01" -> "Tue 1 Dec 2026" (parsed as a local date, so no timezone shift).
function formatDay(day) {
  if (!day) return '—'
  const [y, m, d] = day.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString(undefined, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  })
}

// Empty day/time inputs are sent as null (the fields are optional).
const payload = (f) => ({
  name: f.name.trim(),
  experience_level: f.experience_level,
  work_day: f.work_day || null,
  start_time: f.start_time || null,
  end_time: f.end_time || null,
  active: f.active,
})

// API row -> form values (null -> '' and trimmed times, so inputs stay controlled).
const toForm = (emp) => ({
  ...emp,
  work_day: emp.work_day ?? '',
  start_time: hhmm(emp.start_time),
  end_time: hhmm(emp.end_time),
})

// Shared inputs for the add form and the inline edit row.
function EmployeeFields({ value, onChange, Wrap }) {
  const set = (field) => (e) =>
    onChange({ ...value, [field]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  return (
    <>
      <Wrap label="Name">
        <input type="text" value={value.name} onChange={set('name')} required />
      </Wrap>
      <Wrap label="Experience">
        <select value={value.experience_level} onChange={set('experience_level')}>
          {EXPERIENCE.map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
      </Wrap>
      <Wrap label="Day">
        <input type="date" value={value.work_day} onChange={set('work_day')} />
      </Wrap>
      <Wrap label="Start working">
        <input type="time" value={value.start_time} onChange={set('start_time')} />
      </Wrap>
      <Wrap label="Ending working">
        <input type="time" value={value.end_time} onChange={set('end_time')} />
      </Wrap>
      <Wrap label="Active" inline>
        <input type="checkbox" checked={value.active} onChange={set('active')} />
      </Wrap>
    </>
  )
}

const FormLabel = ({ label, inline, children }) => (
  <label className={inline ? 'inline' : undefined}>
    {inline ? children : label}
    {inline ? label : children}
  </label>
)
const Cell = ({ label, children }) => <td data-label={label}>{children}</td>

function StaffManager() {
  const [employees, setEmployees] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const [form, setForm] = useState(newForm)
  const [adding, setAdding] = useState(false)
  const [editId, setEditId] = useState(null)
  const [draft, setDraft] = useState(null)
  const [busyId, setBusyId] = useState(null)
  const [message, setMessage] = useState(null) // { type: 'success' | 'error', lines: [...] }

  const load = useCallback(() => {
    return fetch(API)
      .then((res) => {
        if (!res.ok) throw new Error(`Server responded ${res.status}`)
        return res.json()
      })
      .then((data) => {
        setEmployees(data)
        setLoadError(null)
      })
      .catch((err) => setLoadError(err.message))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const add = async (e) => {
    e.preventDefault()
    setAdding(true)
    setMessage(null)
    try {
      const res = await fetch(API, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload(form)),
      })
      if (!res.ok) return setMessage({ type: 'error', lines: await readErrors(res) })
      const created = await res.json()
      setForm(newForm())
      setMessage({ type: 'success', lines: [`Added ${created.name}.`] })
      await load()
    } catch (err) {
      setMessage({ type: 'error', lines: [`Could not reach the server: ${err.message}`] })
    } finally {
      setAdding(false)
    }
  }

  const startEdit = (emp) => {
    setEditId(emp.id)
    setDraft(toForm(emp))
    setMessage(null)
  }

  const cancelEdit = () => {
    setEditId(null)
    setDraft(null)
  }

  const save = async (e) => {
    e.preventDefault()
    setBusyId(editId)
    setMessage(null)
    try {
      const res = await fetch(`${API}${editId}/`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload(draft)),
      })
      if (!res.ok) return setMessage({ type: 'error', lines: await readErrors(res) })
      const updated = await res.json()
      setEmployees((prev) => prev.map((x) => (x.id === updated.id ? updated : x)))
      setMessage({ type: 'success', lines: [`Saved ${updated.name}.`] })
      cancelEdit()
    } catch (err) {
      setMessage({ type: 'error', lines: [`Could not reach the server: ${err.message}`] })
    } finally {
      setBusyId(null)
    }
  }

  // Ids ticked for bulk delete. Only ids still in the list count (rows can vanish on reload).
  const [selected, setSelected] = useState(() => new Set())
  const [deleting, setDeleting] = useState(false)
  const selectedIds = employees.filter((e) => selected.has(e.id)).map((e) => e.id)
  const allSelected = employees.length > 0 && selectedIds.length === employees.length

  const toggle = (id) =>
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  const toggleAll = () => setSelected(allSelected ? new Set() : new Set(employees.map((e) => e.id)))

  // One DELETE /api/employees/{id}/ per ticked employee, one at a time (SQLite in dev can
  // reject simultaneous writes). A 404 means it's already gone, which counts as deleted.
  const removeSelected = async () => {
    const targets = employees.filter((e) => selected.has(e.id))
    const n = targets.length
    if (n === 0) return
    const ok = window.confirm(
      `Delete ${n} selected? This also removes their skills, task speeds and shift assignments. ` +
        'To keep their history, untick Active instead.',
    )
    if (!ok) return
    setDeleting(true)
    setMessage(null)
    const deleted = []
    const failed = []
    for (const emp of targets) {
      try {
        const res = await fetch(`${API}${emp.id}/`, { method: 'DELETE' })
        if (res.ok || res.status === 404) deleted.push(emp)
        else failed.push(`${emp.name}: ${(await readErrors(res)).join(' ')}`)
      } catch (err) {
        failed.push(`${emp.name}: could not reach the server (${err.message})`)
      }
    }
    const gone = new Set(deleted.map((e) => e.id))
    setEmployees((prev) => prev.filter((x) => !gone.has(x.id)))
    setSelected((prev) => new Set([...prev].filter((id) => !gone.has(id)))) // failures stay ticked
    if (gone.has(editId)) cancelEdit()
    const done = deleted.length ? [`Deleted ${deleted.length}: ${deleted.map((e) => e.name).join(', ')}.`] : []
    setMessage(
      failed.length
        ? { type: 'error', lines: [...done, `Could not delete ${failed.length}:`, ...failed] }
        : { type: 'success', lines: done },
    )
    setDeleting(false)
  }

  return (
    <section className="card staff">
      <h2>Staff</h2>

      <form className="demand-form staff-add" onSubmit={add}>
        <EmployeeFields value={form} onChange={setForm} Wrap={FormLabel} />
        <button type="submit" disabled={adding}>
          {adding ? 'Adding…' : 'Add employee'}
        </button>
      </form>

      {message && (
        <div className={`status ${message.type}`} role="status">
          {message.lines.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      )}

      {loading && <p className="status">Loading employees…</p>}
      {loadError && (
        <p className="status error">
          Could not load employees: {loadError}. Is the Django server running on port 8000?{' '}
          <button type="button" className="link-button" onClick={load}>
            Retry
          </button>
        </p>
      )}
      {!loading && !loadError && employees.length === 0 && (
        <p className="status">No employees yet. Add one above.</p>
      )}

      {employees.length > 0 && (
        <form onSubmit={save}>
          <div className="staff-bulk row-actions">
            <button
              type="button"
              className="danger"
              onClick={removeSelected}
              disabled={selectedIds.length === 0 || deleting || busyId != null}
            >
              {deleting ? 'Deleting…' : `Delete selected (${selectedIds.length})`}
            </button>
          </div>
          <table className="staff-table">
            <thead>
              <tr>
                <th className="select-cell">
                  <input
                    type="checkbox"
                    aria-label="Select all employees"
                    checked={allSelected}
                    ref={(el) => {
                      if (el) el.indeterminate = selectedIds.length > 0 && !allSelected
                    }}
                    onChange={toggleAll}
                    disabled={deleting}
                  />
                </th>
                <th>Name</th>
                <th>Experience</th>
                <th>Day</th>
                <th>Start</th>
                <th>End</th>
                <th>Active</th>
                <th>Edit</th>
              </tr>
            </thead>
            <tbody>
              {employees.map((emp) =>
                emp.id === editId ? (
                  <tr key={emp.id} className="editing">
                    <td className="select-cell">
                      <input
                        type="checkbox"
                        aria-label={`Select ${emp.name}`}
                        checked={selected.has(emp.id)}
                        onChange={() => toggle(emp.id)}
                        disabled={deleting}
                      />
                    </td>
                    <EmployeeFields value={draft} onChange={setDraft} Wrap={Cell} />
                    <td className="row-actions">
                      <button type="submit" disabled={busyId === emp.id}>
                        {busyId === emp.id ? 'Saving…' : 'Save'}
                      </button>
                      <button type="button" className="secondary" onClick={cancelEdit}>
                        Cancel
                      </button>
                    </td>
                  </tr>
                ) : (
                  <tr key={emp.id} className={emp.active ? undefined : 'inactive'}>
                    <td className="select-cell">
                      <input
                        type="checkbox"
                        aria-label={`Select ${emp.name}`}
                        checked={selected.has(emp.id)}
                        onChange={() => toggle(emp.id)}
                        disabled={deleting}
                      />
                    </td>
                    <td>{emp.name}</td>
                    <td>{LABELS[emp.experience_level] ?? emp.experience_level}</td>
                    <td>{formatDay(emp.work_day)}</td>
                    <td>{hhmm(emp.start_time) || '—'}</td>
                    <td>{hhmm(emp.end_time) || '—'}</td>
                    <td>{emp.active ? 'Yes' : 'No'}</td>
                    <td className="row-actions">
                      <button type="button" className="secondary" onClick={() => startEdit(emp)} disabled={busyId != null}>
                        Edit
                      </button>
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </form>
      )}
    </section>
  )
}

export default StaffManager
