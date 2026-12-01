import { useEffect, useState } from 'react'

const API = '/api'
const DAYS = 30

// "Tue 1 Dec" from "2026-12-01" (parsed as a local date, not UTC midnight).
function formatDate(iso) {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
}

function gapText(row) {
  if (row.gap_minutes == null) return '—'
  if (row.gap_minutes === 0) return 'on time'
  return row.gap_minutes > 0 ? `+${row.gap_minutes} over` : `−${-row.gap_minutes} under`
}

function gapClass(row) {
  if (row.gap_minutes == null || row.gap_minutes === 0) return ''
  return row.gap_minutes > 0 ? 'over' : 'under'
}

// Forecast vs actual cage-finish per department, newest day first.
function HistoryView() {
  const [rows, setRows] = useState(null) // null = loading
  const [error, setError] = useState(null)

  useEffect(() => {
    fetch(`${API}/forecasts/history?days=${DAYS}`)
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`Server responded ${res.status}`))))
      .then(setRows)
      .catch((err) => {
        setError(`Could not load history: ${err.message}. Is Django running on port 8000?`)
        setRows([])
      })
  }, [])

  return (
    <section className="card history">
      <h2>History</h2>
      <p className="history-sub">Cage-finish forecast vs actual, last {DAYS} days.</p>

      {error && (
        <div className="status error" role="status">
          <p>{error}</p>
        </div>
      )}

      {rows === null && <p className="history-empty">Loading…</p>}

      {rows?.length === 0 && !error && (
        <p className="history-empty">No forecasts recorded yet — build a forecast on the Floor plan.</p>
      )}

      {rows?.length > 0 && (
        <table className="history-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Department</th>
              <th className="num">Cage min</th>
              <th className="num">People</th>
              <th>Forecast</th>
              <th>Actual</th>
              <th>Gap</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="nowrap">{formatDate(r.date)}</td>
                <td>
                  <span className="dept-dot" style={{ background: r.color }} aria-hidden="true" />
                  {r.department_name}
                </td>
                <td className="num">{r.cage_minutes}</td>
                <td className="num">{r.people_assigned}</td>
                <td>{r.forecast_finish ?? '—'}</td>
                <td>{r.actual_finish ?? '—'}</td>
                <td className={`gap ${gapClass(r)}`}>{gapText(r)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

export default HistoryView
