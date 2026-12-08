# WF ⇄ RF Integration Contract

**Single source of truth for how the two apps talk. Keep this file IDENTICAL in both repos.**
Any change to an endpoint, field, or behaviour below must be updated here in **both** repos in the same change.

- **RF** = Refeeding / Feeding tracker — `https://refeeding.rezteche.com` (repo: `Bun_Refeeding_Tracker`)
- **WF** = Workforce / Staff planner — `https://staffplan.rezteche.com` (repo: `workforce`)
- Both are Django + DRF. All dates are **store-local Australia/Brisbane**; "today" = Brisbane today.

Last updated: 2026-12-04.

---

## Direction 1 — RF consumes WF (staff placement)

RF reads WF to show departments + staff on its floor plan and in the Clock name-picker.

**Client:** `backend/tracker/wf_client.py` in RF. Base URL from env `WF_BASE_URL`, default `https://staffplan.rezteche.com`. 60-second cache. Fails soft (returns None / empty) if WF is down — RF never crashes when WF is unavailable.

WF endpoints RF calls (all **public GET, no auth**):

| Endpoint | Returns |
|---|---|
| `GET /api/departments/` | `[{ id, name, color }]` — all departments |
| `GET /api/aisles/` | `[{ aisle, department_id, department_name, color }]` — aisle→department mapping. Only assigned aisles appear; a missing aisle has no department. |
| `GET /api/staffing/?date=YYYY-MM-DD` | `{ date, status: "ok"\|"feeding_unavailable", message, total_cage_minutes, departments: [{ department_id, department, color, cage_minutes, people: [{id,name}] }], unassigned: [{id,name}], running_cages: [{ cage_id, code, aisle, staff_name, department_id, employee_id, employee_name }], running_available }` (date optional, default today) |

Notes:
- WF places staff **per department, not per aisle**. `departments[].people` is the allocation by workload, except that a rostered person matched to a running cage (see `running_cages`) is placed only in that cage's department, which then needs one fewer from the rest of the roster; unmatched runners don't change it.
- `running_cages` is live from RF (`/api/graph/running/`, see Direction 2): one entry per running cage, with RF's `staff_name` (null if the cage was started without a name), the cage's `aisle` number and its `department_id` (null if the aisle isn't assigned). `employee_id`/`employee_name` are set when `staff_name` matches exactly one employee rostered that day (case and spacing ignored); otherwise null. WF's floor plan shows a matched person at that cage's aisle instead of in their department group.
- `running_available` is false when RF's running list couldn't be read (then `running_cages` is `[]`).
- `status == "feeding_unavailable"` means WF couldn't reach RF for cage minutes, so everyone is in `unassigned` (and `running_cages` is `[]`).

RF endpoint that merges the above for its own frontend: `GET /api/staffplan/?date=` (auth required, any signed-in role) → departments + people + `aisles` mapping + `status`.

---

## Direction 2 — WF consumes RF (live cage workload)

WF reads RF to get live cage minutes per aisle (to place staff by workload), which cages are running, and who is running them.

**Client:** `backend/core/refeeding.py` in WF (`fetch_cage_details_by_aisle`, `fetch_running_cages`, `normalise_aisle`). Base URL, username and password from WF's env (`REFEEDING_BASE_URL`, `REFEEDING_USERNAME`, `REFEEDING_PASSWORD`; points at `https://refeeding.rezteche.com`).

**Auth:** Django session login. `GET /api/auth/csrf/` (CSRF token in the JSON body or the `csrftoken` cookie), then `POST /api/auth/login/` `{ username, password }` with `X-CSRFToken`, `Referer` and `Origin` headers. WF keeps the session and logs in again only on 401/403. After a failed login (e.g. RF's 429 throttle) WF waits 60 s before trying again.

RF endpoints WF calls (verified against live RF, 2026-12-04):

| Endpoint | Fields WF reads |
|---|---|
| `GET /api/report/cages/` | list (or DRF-paginated `results`) of `{ cage_id, code, aisle_label, planned_minutes, created_at, start_at, end_at }`. Unfinished = `end_at` empty → minutes, count and oldest age per aisle. Finished ones (`end_at`, UTC) → actual finish times (`capture_actuals`). |
| `GET /api/graph/running/` | list of `{ cage_id, code, aisle_label, created_at, running, staff_name }`. `running: true` cages spin on WF's plan; `staff_name` (may be null) is shown on that cage's aisle and passed on in `/api/staffing/` `running_cages`. Best effort: if this call fails, WF still serves cage minutes and reports no running cages. |

Both responses are cached together for 60 s and shared by every WF endpoint (one RF fetch a minute at most).

If RF is unreachable, WF returns `status: "offline"` and shows the last good data — WF never crashes when RF is down.

---

## Shared conventions

- **Auth:** WF's read endpoints are currently public GET (no token). RF's `/api/staffplan/` needs a signed-in session. If either side locks its API down later, add the key/token here and in both clients.
- **Timezone:** always Brisbane. Pass/parse dates as `YYYY-MM-DD`.
- **Resilience:** each side fails soft when the other is down (RF → empty staff; WF → `offline`), never a 500.
- **Aisle matching:** aisles are matched by **number** ("8"), regardless of label ("Aisle 8" vs "8").

---

## The rule

When you change anything above in one app, update **this file in both repos** in the same commit. If the two copies ever differ, the contract has drifted — fix it before shipping.
