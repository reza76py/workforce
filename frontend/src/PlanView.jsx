import { useCallback, useEffect, useState } from 'react'
import { LaneCages } from './CageIcon.jsx'
import './PlanView.css'

const API = '/api'
const REFRESH_MS = 60_000

// Fixed store layout (left to right in the wide view).
const TOP_ROW = [7, 6, 5, 4, 3, 2]
const BOTTOM_ROW = [8, 9, 10, 11, 12, 13, 14, 15, 16]

// Fresh = green (120), 36h = yellow (60), 72h+ = red (0).
function ageHue(seconds) {
  return 120 * (1 - Math.min(1, seconds / (72 * 3600)))
}

function laneStyle(cage) {
  if (!cage) return undefined
  const hue = ageHue(cage.oldest_age_seconds ?? 0)
  return {
    background: `hsla(${hue}, 60%, 45%, 0.28)`,
    borderColor: `hsla(${hue}, 60%, 55%, 0.6)`,
    color: `hsl(${hue}, 70%, 78%)`,
  }
}

function formatMinutes(total) {
  const mins = Math.round(total)
  return `${Math.floor(mins / 60)}h ${mins % 60}m`
}

function formatAge(seconds) {
  if (seconds == null) return 'unknown'
  const h = Math.floor(seconds / 3600)
  if (h >= 24) return `${Math.floor(h / 24)}d ${h % 24}h`
  return `${h}h ${Math.floor((seconds % 3600) / 60)}m`
}

// Turn DRF errors like {"name": ["..."]} into one readable line.
async function readError(res) {
  const body = await res.json().catch(() => null)
  if (!body || typeof body !== 'object') return `Server responded ${res.status}`
  return Object.entries(body)
    .map(([field, msgs]) => {
      const text = [].concat(msgs).join(' ')
      return field === 'non_field_errors' || field === 'detail' ? text : `${field}: ${text}`
    })
    .join(' ')
}

// Split a column (in display order) into runs: consecutive aisles of the same
// department become one group; unassigned aisles stay single (department null).
function groupRuns(numbers, assignments) {
  const runs = []
  for (const n of numbers) {
    const deptId = assignments[String(n)]?.department_id ?? null
    const last = runs[runs.length - 1]
    if (deptId != null && last && last.deptId === deptId) last.aisles.push(n)
    else runs.push({ deptId, aisles: [n] })
  }
  return runs
}

// Who RF says is running each cage in this aisle: "member → cage → aisle".
// A cage started with no name shows "no name" rather than a guess.
function CageRunners({ runners, aisle }) {
  return (
    <span className="lane-runners">
      {runners.map((r) => {
        // WF's spelling when RF's name matched an employee; otherwise RF's name as given.
        const name = r.employee_name ?? r.staff_name
        return (
          <span
            key={r.cage_id ?? r.code}
            className={`lane-runner${name ? '' : ' unnamed'}`}
            title={
              name
                ? `${name} is running cage ${r.code} in aisle ${aisle}`
                : `Cage ${r.code} in aisle ${aisle} is running; it was started without a name`
            }
          >
            <PersonIcon />
            <span className="lane-runner-name">{name ?? 'no name'}</span>
            <span className="lane-runner-code">{r.code}</span>
          </span>
        )
      })}
    </span>
  )
}

function Lane({ number, cage, assignment, runners = [], grouped = false, onClick }) {
  const count = cage?.cage_count ?? 0
  const running = cage?.running ?? 0
  const cageText = cage
    ? `${count} cage${count === 1 ? '' : 's'}${running ? ` (${running} running)` : ''}, ${cage.minutes} min, oldest ${formatAge(cage.oldest_age_seconds)}`
    : 'no cages'
  const title = `Aisle ${number}: ${cageText}${assignment ? ` — ${assignment.department_name}` : ''}`
  // Inside a department block the lane keeps its own cage-age fill and text colour;
  // only its individual border is dropped, since the block draws one shared border.
  const tint = laneStyle(cage)
  const style = grouped && tint ? { background: tint.background, color: tint.color } : tint

  // Clickable (assign to the selected department) only when given onClick, i.e. while
  // departments are being edited; otherwise a plain, non-interactive strip.
  const interactive = onClick
    ? {
        role: 'button',
        tabIndex: 0,
        onClick,
        onKeyDown: (e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            onClick()
          }
        },
      }
    : {}

  const strip = (
    <div
      className={`lane ${cage ? 'has-cages' : 'empty'}${grouped ? ' in-group' : ''}`}
      style={style}
      title={title}
      {...interactive}
    >
      <span className="lane-head">
        <span className="lane-label">Aisle {number}</span>
        {runners.length > 0 && <CageRunners runners={runners} aisle={number} />}
      </span>
      {/* Same icons and layout as RF; the first `running` icons spin (RF gives a count, not which cage). */}
      {count > 0 && <LaneCages count={count} running={running} />}
    </div>
  )
  if (grouped) return strip

  return (
    <div className="aisle">
      {strip}
      <div className="shelf" aria-hidden="true" />
    </div>
  )
}

// Simple standing person: head, body, arms, legs. Drawn in currentColor.
function PersonIcon() {
  return (
    <svg className="person-icon" viewBox="0 0 20 24" aria-hidden="true">
      <g fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="10" cy="4.5" r="3" fill="currentColor" stroke="none" />
        <path d="M10 8.5v8M4.5 11.5l5.5-2 5.5 2M10 16.5l-3.5 6M10 16.5l3.5 6" />
      </g>
    </svg>
  )
}

// People assigned to a department, side by side, centred over its block.
function StaffOverlay({ people }) {
  return (
    <div className="staff-overlay">
      {people.map((p) => (
        <div key={p.id} className="staff-person" title={p.name}>
          <PersonIcon />
          <span className="staff-name">{p.name}</span>
        </div>
      ))}
    </div>
  )
}

// A run of consecutive aisles in one department: one connected block whose only
// department marking is a solid border in its colour, then one shelf bar.
// Today's date in the browser's timezone, as YYYY-MM-DD.
function localToday() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

// One line under a department: "cages done ~12:40 · 2 ppl", or why there's no forecast.
function forecastText(f) {
  if (!f) return null
  const ppl = f.people_assigned === 1 ? '1 person' : `${f.people_assigned} ppl`
  if (f.forecast_finish) {
    return f.cage_minutes === 0 ? `no cages waiting · ${ppl}` : `cages done ~${f.forecast_finish} · ${ppl}`
  }
  if (f.cage_minutes === 0) return null
  return f.people_assigned === 0
    ? `no one on cages · ${f.cage_minutes} min waiting`
    : `no start time for today · ${ppl}`
}

// "actual ~13:20 · +40 min over" once an actual finish is captured; null before that.
function actualText(f) {
  if (!f?.actual_finish) return null
  const text = `actual ~${f.actual_finish}`
  if (!f.forecast_finish) return text
  const mins = (hhmm) => {
    const [h, m] = hhmm.split(':').map(Number)
    return h * 60 + m
  }
  const gap = mins(f.actual_finish) - mins(f.forecast_finish)
  if (gap === 0) return `${text} · on time`
  return gap > 0 ? `${text} · +${gap} min over` : `${text} · −${-gap} min under`
}

function DepartmentGroup({ aisles, assignment, byAisle, runnersByAisle, onCageIds, onToggle, people, forecast, active }) {
  const caption = forecastText(forecast)
  const actual = actualText(forecast)
  // People RF shows on a running cage are drawn at that cage's aisle instead; everyone
  // else stays in the department exactly as allocated.
  const offCage = people?.filter((p) => !onCageIds.has(p.id)) ?? []
  return (
    <div className="aisle">
      <div className={`dept-group${people?.length > 0 ? ' has-staff' : ''}`} style={{ borderColor: assignment.color }} title={assignment.department_name}>
        {people?.length > 0 && (
          <>
            {/* Pinned to the block's top-centre, outside the centred icon flow. */}
            <span className="dept-label" style={{ color: assignment.color }}>
              {assignment.department_name}
            </span>
            {offCage.length > 0 && <StaffOverlay people={offCage} />}
          </>
        )}
        {aisles.map((n) => (
          <Lane
            key={n}
            number={n}
            cage={byAisle[String(n)]}
            assignment={assignment}
            runners={runnersByAisle[String(n)]}
            grouped
            onClick={onToggle ? () => onToggle(n) : undefined}
          />
        ))}
      </div>
      {/* Running cages in this department vs people placed here (who runs which cage shows on the aisles). */}
      {active && (
        <p
          className="dept-active"
          style={{ color: assignment.color }}
          title={`${active.running} cage${active.running === 1 ? '' : 's'} running in ${assignment.department_name}; ${active.people} ${active.people === 1 ? 'person' : 'people'} placed here`}
        >
          {active.running} of {active.people} on cages
        </p>
      )}
      {caption && (
        <p className={`dept-forecast${forecast.forecast_finish ? '' : ' none'}`} style={{ color: assignment.color }}>
          {caption}
        </p>
      )}
      {actual && (
        <p className="dept-forecast dept-actual" style={{ color: assignment.color }}>
          {actual}
        </p>
      )}
      <div className="shelf" aria-hidden="true" />
    </div>
  )
}

function DepartmentBar({ departments, activeId, onSelect, onCreated, onChanged, hint }) {
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [color, setColor] = useState('#4f8cff')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)

  const create = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError(null)
    try {
      const res = await fetch(`${API}/departments/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: name.trim(), color }),
      })
      if (!res.ok) throw new Error(await readError(res))
      onCreated(await res.json())
      setName('')
      setOpen(false)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const cancel = () => {
    setOpen(false)
    setError(null)
  }

  // Inline edit of one chip: { id, name, color } while open.
  const [edit, setEdit] = useState(null)
  const [busyId, setBusyId] = useState(null)

  const startEdit = (d) => {
    setEdit({ id: d.id, name: d.name, color: d.color })
    setError(null)
  }

  const saveEdit = async (e) => {
    e.preventDefault()
    setBusyId(edit.id)
    setError(null)
    try {
      const res = await fetch(`${API}/departments/${edit.id}/`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: edit.name.trim(), color: edit.color }),
      })
      if (res.status === 404) {
        // Deleted elsewhere (another tab or the admin): drop the stale chip.
        setEdit(null)
        setError('That department no longer exists; the list has been refreshed.')
        onChanged(edit.id)
        return
      }
      if (!res.ok) throw new Error(await readError(res))
      setEdit(null)
      onChanged()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusyId(null)
    }
  }

  const remove = async (d) => {
    if (!window.confirm(`Delete department "${d.name}"? Its aisles go back to unassigned and its forecasts are removed.`)) {
      return
    }
    setBusyId(d.id)
    setError(null)
    try {
      let res = await fetch(`${API}/departments/${d.id}/`, { method: 'DELETE' })
      if (res.status === 409) {
        // The department still has demand / task / shift rows: say exactly what would go, ask again.
        const body = await res.json().catch(() => ({}))
        const what = Object.entries(body.related ?? {})
          .map(([k, n]) => `${n} ${k.replace('_', ' ')} row${n === 1 ? '' : 's'}`)
          .join(', ')
        if (!window.confirm(`"${d.name}" also has ${what}. These will be deleted too. Delete anyway?`)) return
        res = await fetch(`${API}/departments/${d.id}/?force=true`, { method: 'DELETE' })
      }
      if (!res.ok && res.status !== 404) throw new Error(await readError(res))
      if (edit?.id === d.id) setEdit(null)
      onChanged(d.id)
    } catch (err) {
      setError(`Could not delete ${d.name}: ${err.message}`)
    } finally {
      setBusyId(null)
    }
  }

  return (
    <section className="dept-bar" aria-label="Departments">
      <div className="dept-chips">
        {departments.map((d) =>
          edit?.id === d.id ? (
            <form key={d.id} className="dept-form" onSubmit={saveEdit}>
              <input
                type="text"
                value={edit.name}
                onChange={(e) => setEdit({ ...edit, name: e.target.value })}
                aria-label="Department name"
                required
                autoFocus
              />
              <input
                type="color"
                value={edit.color}
                onChange={(e) => setEdit({ ...edit, color: e.target.value })}
                aria-label="Colour"
              />
              <button type="submit" disabled={busyId === d.id || !edit.name.trim()}>
                {busyId === d.id ? 'Saving…' : 'Save'}
              </button>
              <button type="button" className="dept-cancel" onClick={() => setEdit(null)}>
                Cancel
              </button>
            </form>
          ) : (
            <span key={d.id} className="dept-item" style={{ '--chip': d.color }}>
              <button
                type="button"
                className="dept-chip"
                aria-pressed={d.id === activeId}
                onClick={() => onSelect(d.id === activeId ? null : d.id)}
              >
                <span className="dept-swatch" aria-hidden="true" />
                {d.name}
              </button>
              <button
                type="button"
                className="dept-icon"
                onClick={() => startEdit(d)}
                disabled={busyId != null}
                title={`Rename or recolour ${d.name}`}
                aria-label={`Edit ${d.name}`}
              >
                ✎
              </button>
              <button
                type="button"
                className="dept-icon danger"
                onClick={() => remove(d)}
                disabled={busyId != null}
                title={`Delete ${d.name}`}
                aria-label={`Delete ${d.name}`}
              >
                ×
              </button>
            </span>
          ),
        )}

        {open ? (
          <form className="dept-form" onSubmit={create}>
            <input
              type="text"
              placeholder="Department name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              autoFocus
            />
            <input type="color" value={color} onChange={(e) => setColor(e.target.value)} aria-label="Colour" />
            <button type="submit" disabled={saving || !name.trim()}>
              {saving ? 'Adding…' : 'Add'}
            </button>
            <button type="button" className="dept-cancel" onClick={cancel}>
              Cancel
            </button>
          </form>
        ) : (
          <button type="button" className="dept-chip dept-new" onClick={() => setOpen(true)}>
            ＋ New department
          </button>
        )}
      </div>
      {(error || hint) && (
        <p className={`dept-hint${error ? ' error' : ''}`} role="status">
          {error || hint}
        </p>
      )}
    </section>
  )
}

function PlanView() {
  const [data, setData] = useState(null) // last good /api/cages/ response
  const [loading, setLoading] = useState(true)
  const [offline, setOffline] = useState(null) // reason string when feeding/backend is unreachable
  const [departments, setDepartments] = useState([])
  const [assignments, setAssignments] = useState({}) // "8" -> {department_id, department_name, color}
  const [activeId, setActiveId] = useState(null)
  const [hint, setHint] = useState(null)
  // Off (default): the full plan, without the department bar (chips + add/edit/remove).
  // On: that bar appears and aisles become clickable to assign. Display only.
  const [editDepts, setEditDepts] = useState(false)
  const [staffing, setStaffing] = useState(null) // last /api/staffing/ response
  const [forecasts, setForecasts] = useState({}) // department id -> saved CageForecast for today
  const [building, setBuilding] = useState(false)
  const [forecastNote, setForecastNote] = useState(null) // { type, text } after a build

  const loadForecasts = useCallback(() => {
    return fetch(`${API}/forecasts/?date=${localToday()}`)
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`Server responded ${res.status}`))))
      .then((rows) => setForecasts(Object.fromEntries(rows.map((f) => [f.department, f]))))
      .catch(() => {})
  }, [])

  const buildForecast = async () => {
    setBuilding(true)
    setForecastNote(null)
    try {
      const res = await fetch(`${API}/forecasts/build?date=${localToday()}`, { method: 'POST' })
      if (!res.ok) throw new Error(`Server responded ${res.status}`)
      const result = await res.json()
      setForecastNote(
        result.saved
          ? { type: 'ok', text: `Forecast saved for ${result.date}.` }
          : { type: 'error', text: result.message || 'Forecast not saved.' },
      )
      await loadForecasts()
    } catch (err) {
      setForecastNote({ type: 'error', text: `Could not build forecast: ${err.message}` })
    } finally {
      setBuilding(false)
    }
  }

  const [capturing, setCapturing] = useState(false)

  const captureActual = async () => {
    setCapturing(true)
    setForecastNote(null)
    try {
      const res = await fetch(`${API}/forecasts/actual?date=${localToday()}`, { method: 'POST' })
      if (!res.ok) throw new Error(`Server responded ${res.status}`)
      const result = await res.json()
      const n = result.departments.length
      setForecastNote(
        result.saved
          ? { type: 'ok', text: `Actual finish captured for ${n} department${n === 1 ? '' : 's'} (${result.date}).` }
          : { type: result.status === 'ok' ? 'ok' : 'error', text: result.message || 'Nothing captured.' },
      )
      await loadForecasts()
    } catch (err) {
      setForecastNote({ type: 'error', text: `Could not capture actual: ${err.message}` })
    } finally {
      setCapturing(false)
    }
  }

  // Keeps the last good placement if the request fails; offline-ness is shown by /api/cages/.
  const loadStaffing = useCallback(() => {
    fetch(`${API}/staffing/`)
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`Server responded ${res.status}`))))
      .then(setStaffing)
      .catch(() => {})
  }, [])

  const load = useCallback(() => {
    // Staffing runs after cages so the backend's short feeding cache serves both (one login).
    fetch(`${API}/cages/`)
      .then((res) => {
        if (!res.ok) throw new Error(`Server responded ${res.status}`)
        return res.json()
      })
      .then((body) => {
        if (body.status === 'ok') {
          setData(body)
          setOffline(null)
        } else {
          setOffline(body.message || 'Feeding app is offline.')
        }
      })
      .catch((err) => setOffline(`Could not reach the server (${err.message}). Is Django running on port 8000?`))
      .finally(() => {
        setLoading(false)
        loadStaffing()
      })
  }, [loadStaffing])

  const loadAssignments = useCallback(() => {
    const getJson = (path) =>
      fetch(`${API}/${path}`).then((res) => {
        if (!res.ok) throw new Error(`Server responded ${res.status}`)
        return res.json()
      })
    Promise.all([getJson('departments/'), getJson('aisles/')])
      .then(([depts, aisles]) => {
        setDepartments(depts)
        setAssignments(Object.fromEntries(aisles.map((a) => [String(a.aisle), a])))
      })
      .catch((err) => setHint(`Could not load departments: ${err.message}`))
  }, [])

  useEffect(() => {
    load()
    loadAssignments()
    loadForecasts()
    const id = setInterval(load, REFRESH_MS)
    return () => clearInterval(id)
  }, [load, loadAssignments, loadForecasts])

  const selectDepartment = (id) => {
    setActiveId(id)
    setHint(null)
  }

  const toggleEditDepts = () => {
    if (editDepts) selectDepartment(null) // leaving edit mode: no department left selected
    setEditDepts(!editDepts)
  }

  const toggleAisle = async (number) => {
    const aisle = String(number)
    if (activeId == null) {
      setHint('Pick a department first.')
      return
    }
    // Clicking an aisle that's already in the active department unassigns it.
    const unassign = assignments[aisle]?.department_id === activeId
    setHint(null)
    try {
      const res = await fetch(`${API}/aisles/assign`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ aisle, department_id: unassign ? null : activeId }),
      })
      if (!res.ok) throw new Error(await readError(res))
      const result = await res.json()
      setAssignments((prev) => {
        const next = { ...prev }
        if (result.department_id == null) delete next[aisle]
        else next[aisle] = result
        return next
      })
      loadStaffing() // department cage minutes changed, so the split may too
    } catch (err) {
      setHint(`Could not update aisle ${aisle}: ${err.message}`)
    }
  }

  const byAisle = Object.fromEntries((data?.aisles ?? []).map((a) => [String(a.aisle), a]))
  // Walk each column in display order, merging same-department runs into one block.
  const leftRuns = groupRuns(BOTTOM_ROW, assignments) // left column: 8 -> 16
  const rightRuns = groupRuns(TOP_ROW, assignments) // right column: 7 -> 2

  // A department split into several blocks shows its people once, on its largest
  // block (ties: the first one, left column first).
  const staffRun = {}
  for (const run of [...leftRuns, ...rightRuns]) {
    if (run.deptId == null) continue
    const best = staffRun[run.deptId]
    if (!best || run.aisles.length > best.aisles.length) staffRun[run.deptId] = run
  }
  const peopleByDept = Object.fromEntries((staffing?.departments ?? []).map((d) => [d.department_id, d.people]))

  // Live from RF via /api/staffing/: running cages with who is on them, grouped by aisle,
  // plus the employees matched to one (shown at that aisle, not in the department group).
  const runnersByAisle = {}
  const onCageIds = new Set()
  for (const c of staffing?.running_cages ?? []) {
    ;(runnersByAisle[c.aisle] ??= []).push(c)
    if (c.employee_id != null) onCageIds.add(c.employee_id)
  }

  // Running cages per department, summed over all its aisles (every block, both columns).
  const runningByDept = {}
  for (const [aisle, a] of Object.entries(assignments)) {
    runningByDept[a.department_id] = (runningByDept[a.department_id] ?? 0) + (byAisle[aisle]?.running ?? 0)
  }
  // "N of M on cages": needs staffing loaded; shown when anyone is placed or anything is running.
  const activeFor = (deptId) => {
    if (!staffing) return null
    const running = runningByDept[deptId] ?? 0
    const people = peopleByDept[deptId]?.length ?? 0
    return running > 0 || people > 0 ? { running, people } : null
  }

  const renderColumn = (runs) =>
    runs.map((run) => {
      const first = run.aisles[0]
      if (run.deptId == null) {
        return (
          <Lane
            key={first}
            number={first}
            cage={byAisle[String(first)]}
            runners={runnersByAisle[String(first)]}
            onClick={editDepts ? () => toggleAisle(first) : undefined}
          />
        )
      }
      return (
        <DepartmentGroup
          key={`g${first}`}
          aisles={run.aisles}
          assignment={assignments[String(first)]}
          byAisle={byAisle}
          runnersByAisle={runnersByAisle}
          onCageIds={onCageIds}
          onToggle={editDepts ? toggleAisle : undefined}
          people={staffRun[run.deptId] === run ? peopleByDept[run.deptId] : null}
          forecast={staffRun[run.deptId] === run ? forecasts[run.deptId] : null}
          active={staffRun[run.deptId] === run ? activeFor(run.deptId) : null}
        />
      )
    })

  return (
    <div className="plan-view">
      <header className="plan-header">
        <h1>Floor plan</h1>
        <div className="plan-actions">
          <button type="button" className="plan-refresh" onClick={buildForecast} disabled={building}>
            {building ? 'Building…' : 'Build forecast'}
          </button>
          <button type="button" className="plan-refresh" onClick={captureActual} disabled={capturing}>
            {capturing ? 'Capturing…' : 'Capture actual'}
          </button>
          <button type="button" className="plan-refresh" onClick={load}>
            Refresh
          </button>
          <button type="button" className="plan-refresh" aria-pressed={editDepts} onClick={toggleEditDepts}>
            {editDepts ? 'Done editing' : 'Edit departments'}
          </button>
        </div>
      </header>

      {forecastNote && (
        <p className={`plan-status${forecastNote.type === 'error' ? ' offline' : ''}`} role="status">
          {forecastNote.text}
        </p>
      )}

      {editDepts && (
        <DepartmentBar
          departments={departments}
          activeId={activeId}
          onSelect={selectDepartment}
          onCreated={(dept) => {
            setDepartments((prev) => [...prev, dept].sort((a, b) => a.name.localeCompare(b.name)))
            selectDepartment(dept.id)
          }}
          onChanged={(deletedId) => {
            if (deletedId != null && deletedId === activeId) selectDepartment(null)
            // Names, colours and aisle ownership may have changed: reload everything that shows them.
            loadAssignments()
            loadStaffing()
            loadForecasts()
          }}
          hint={hint}
        />
      )}

      {loading && !data && <p className="plan-status">Loading live cage data…</p>}

      {offline && (
        <p className="plan-status offline" role="status">
          Offline: {offline}
          {data && ' Showing the last data received.'}
        </p>
      )}

      {/* The plan still shows without cage data (feeding offline), so aisles can be assigned. */}
      {!loading && (
        <>
          <div className="floor">
            <div className="floor-row top">{renderColumn(rightRuns)}</div>
            <div className="floor-row bottom">{renderColumn(leftRuns)}</div>
          </div>
          {data && <p className="plan-total">Total: {formatMinutes(data.total_minutes)}</p>}
        </>
      )}
    </div>
  )
}

export default PlanView
