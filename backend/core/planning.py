import datetime
import logging
from fractions import Fraction
from zoneinfo import ZoneInfo

from django.db import transaction

from .models import Aisle, CageForecast, Department, Employee
from .refeeding import (
    RefeedingError,
    _parse_time,
    fetch_cage_minutes_by_aisle,
    fetch_cage_report,
    fetch_running_cages,
    normalise_aisle,
)

logger = logging.getLogger(__name__)


def get_available_employees():
    """Return all active employees as a list."""
    return list(Employee.objects.filter(active=True))


def _largest_remainder(count, weights):
    """Split `count` integers across `weights` in proportion, summing exactly to `count`.

    Each share is floor(count * w / total); the leftover units go to the largest
    remainders (ties: bigger weight first, then original order). All-zero weights -> all 0.
    """
    total = sum(weights)
    if count <= 0 or total <= 0:
        return [0] * len(weights)
    quotas = [Fraction(count) * Fraction(w) / Fraction(total) for w in weights]
    shares = [int(q) for q in quotas]  # floor, quotas are >= 0
    order = sorted(range(len(weights)), key=lambda i: (-(quotas[i] - shares[i]), -weights[i], i))
    for i in order[:count - sum(shares)]:
        shares[i] += 1
    return shares


def distribute_people_by_cage(available_count, date):
    """Split `available_count` people across departments by live waiting cage minutes.

    Cage minutes come from the refeeding app (live, so `date` is only echoed back for now).
    Aisle rows map feeding aisle numbers to departments. Never raises for feeding problems:
    returns status 'feeding_unavailable' with every department on 0 people instead.
    """
    departments = list(Department.objects.order_by('name'))
    result = {
        'date': str(date),
        'available_people': available_count,
        'assigned_people': 0,
        'total_cage_minutes': 0,
        'status': 'ok',
        'message': '',
        'departments': [],
        'unmatched_aisles': {},  # feeding aisles with no Aisle row in our DB
    }

    try:
        by_aisle = fetch_cage_minutes_by_aisle(raise_errors=True)
    except Exception as exc:  # RefeedingError or anything unexpected: never crash the caller
        logger.error('Cage distribution: feeding fetch failed: %s', exc)
        result['status'] = 'feeding_unavailable'
        result['message'] = f'Feeding API unavailable: {exc}'
        result['departments'] = [{'department': d.name, 'cage_minutes': 0, 'people': 0} for d in departments]
        return result

    minutes = {d.id: 0 for d in departments}
    matched = set()
    for aisle in Aisle.objects.all():
        key = normalise_aisle(aisle.name)
        if key in by_aisle:
            minutes[aisle.department_id] = minutes.get(aisle.department_id, 0) + by_aisle[key]
            matched.add(key)
    result['unmatched_aisles'] = {k: v for k, v in by_aisle.items() if k not in matched}

    weights = [minutes[d.id] for d in departments]
    people = _largest_remainder(available_count, weights)
    result['departments'] = [
        {'department': d.name, 'cage_minutes': m, 'people': p} for d, m, p in zip(departments, weights, people)
    ]
    result['total_cage_minutes'] = sum(weights)
    result['assigned_people'] = sum(people)

    if not by_aisle:
        result['status'] = 'no_cage_minutes'
        result['message'] = 'No unfinished cages in the feeding app.'
    elif result['total_cage_minutes'] == 0:
        result['status'] = 'no_cage_minutes'
        result['message'] = 'Feeding app has cages, but none are in an aisle mapped to a department (see unmatched_aisles).'
    return result


def staff_departments_by_cage(date):
    """Distribute the active employees rostered on `date` (work_day == date) by live cage minutes.

    Uses distribute_people_by_cage() for the per-department head counts. Rostered staff
    actually running a cage in RF (staff_name matched to one employee, cage aisle mapped to
    a department) are pinned to that department first; the department then needs that many
    fewer, and the rest of the roster fills the remaining slots (name order; skills later).
    Unmatched runners don't change the allocation.
    Staff with no work_day or a different day are left out entirely (not even 'unassigned').
    Feeding down / no mapped cage minutes -> nobody placed by workload, the rest in 'unassigned'.
    """
    employees = list(Employee.objects.filter(active=True, work_day=date).order_by('name'))
    plan = distribute_people_by_cage(len(employees), date)
    departments = {d.name: d for d in Department.objects.all()}
    running, running_available = _running_cages_with_people(employees, plan['status'])

    # Pin each matched runner to the department of their (first) running cage.
    known_dept_ids = {d.id for d in departments.values()}
    pinned_dept = {}  # employee_id -> department_id
    for cage in running:
        if cage['employee_id'] is not None and cage['department_id'] in known_dept_ids:
            pinned_dept.setdefault(cage['employee_id'], cage['department_id'])

    # Each department's workload share minus its pinned runners; the free pool fills those
    # needs (split in proportion if runners overfill a department, so no one gets too many).
    dept_rows = [departments[row['department']] for row in plan['departments']]
    pinned_count = [sum(1 for d_id in pinned_dept.values() if d_id == dept.id) for dept in dept_rows]
    needs = [max(0, row['people'] - p) for row, p in zip(plan['departments'], pinned_count)]
    free = [e for e in employees if e.id not in pinned_dept]
    free_counts = _largest_remainder(min(len(free), sum(needs)), needs)

    queue = iter(free)
    rows = []
    for row, dept, count in zip(plan['departments'], dept_rows, free_counts):
        pinned = [{'id': e.id, 'name': e.name} for e in employees if pinned_dept.get(e.id) == dept.id]
        # range first: zip stops before pulling an extra employee off the queue.
        people = pinned + [{'id': e.id, 'name': e.name} for _, e in zip(range(count), queue)]
        rows.append({
            'department_id': dept.id,
            'department': dept.name,
            'color': dept.color,
            'cage_minutes': row['cage_minutes'],
            'people': people,
        })

    unassigned = [{'id': e.id, 'name': e.name} for e in queue]

    return {
        'date': plan['date'],
        'status': plan['status'],
        'message': plan['message'],
        'total_cage_minutes': plan['total_cage_minutes'],
        'departments': rows,
        'unassigned': unassigned,
        # Live from RF: who is running which cage, where. Matched runners (employee_id set,
        # department_id known) are already placed in that department above.
        'running_cages': running,
        'running_available': running_available,
    }


def _name_key(name):
    """Case- and whitespace-insensitive key for matching RF staff names to employees."""
    return ' '.join(str(name).split()).casefold()


def _running_cages_with_people(employees, status):
    """RF's running cages, each with its department (from the aisle mapping) and the
    matching rostered employee, if any.

    Returns (cages, available). A cage's employee_id is set only when its staff_name matches
    exactly one of `employees` by name (case/spacing ignored); an unknown, ambiguous or
    null name leaves it None, and the cage is still listed with RF's name as given.
    available is False when RF's running list couldn't be read (cages is then []).
    """
    if status == 'feeding_unavailable':  # the feed just failed: don't hit RF again
        return [], False
    try:
        cages = fetch_running_cages()
    except RefeedingError as exc:
        logger.warning('Running cages unavailable for staffing: %s', exc)
        return [], False
    if cages is None:
        return [], False

    dept_by_aisle = {}
    for aisle in Aisle.objects.all():
        number = normalise_aisle(aisle.name)
        if number:
            dept_by_aisle[number] = aisle.department_id

    by_name = {}
    for e in employees:
        by_name.setdefault(_name_key(e.name), []).append(e)

    result = []
    for cage in cages:
        name = cage['staff_name']
        # RF's placeholder for a cage started without a name never matches anyone.
        matches = by_name.get(_name_key(name), []) if name and _name_key(name) != 'no name' else []
        employee = matches[0] if len(matches) == 1 else None
        result.append({
            **cage,
            'department_id': dept_by_aisle.get(cage['aisle']),
            'employee_id': employee.id if employee else None,
            'employee_name': employee.name if employee else None,  # WF spelling of the matched name
        })
    return result, True


def build_forecasts(date):
    """Forecast when each department's waiting cages will be done on `date`, and snapshot it.

    Per department: cage minutes + assigned people come from staff_departments_by_cage().
    earliest_start = earliest start_time among its assigned active staff whose work_day is `date`.
    forecast_finish = earliest_start + (cage_minutes / 60) / people_assigned hours, rounded to the minute.
      people_assigned == 0      -> null ("no one on cages")
      no start time for `date`  -> null (can't place the work in the day)
      cage_minutes == 0         -> earliest_start (nothing to do)
    One CageForecast row per (date, department) is created or updated; actual_finish is never touched.
    Feeding down -> nothing is saved (earlier snapshots stay) and status says why.
    """
    staffing = staff_departments_by_cage(date)
    result = {
        'date': str(date),
        'status': staffing['status'],
        'message': staffing['message'],
        'saved': False,
        'departments': [],
    }
    if staffing['status'] == 'feeding_unavailable':
        result['message'] = f"{staffing['message']} Forecast not saved; earlier snapshots kept."
        return result

    people_ids = [p['id'] for d in staffing['departments'] for p in d['people']]
    starts = dict(
        Employee.objects.filter(id__in=people_ids, active=True, work_day=date, start_time__isnull=False)
        .values_list('id', 'start_time')
    )

    with transaction.atomic():
        for row in staffing['departments']:
            minutes = int(round(row['cage_minutes']))
            people = len(row['people'])
            day_starts = [starts[p['id']] for p in row['people'] if p['id'] in starts]
            earliest = min(day_starts) if day_starts else None

            if people == 0:
                finish, note = None, 'no one on cages'
            elif earliest is None:
                finish, note = None, f'no assigned staff with a start time on {date}'
            elif minutes == 0:
                finish, note = earliest, 'no cages waiting'
            else:
                begin = datetime.datetime.combine(date, earliest)
                end = begin + datetime.timedelta(minutes=minutes / people)
                end = (end + datetime.timedelta(seconds=30)).replace(second=0, microsecond=0)  # nearest minute
                finish = end.time()
                note = 'finishes after midnight' if end.date() > date else ''

            CageForecast.objects.update_or_create(
                date=date,
                department_id=row['department_id'],
                defaults={'cage_minutes': minutes, 'people_assigned': people, 'forecast_finish': finish},
            )
            result['departments'].append({
                'department_id': row['department_id'],
                'department': row['department'],
                'cage_minutes': minutes,
                'people_assigned': people,
                'earliest_start': earliest.strftime('%H:%M') if earliest else None,
                'forecast_finish': finish.strftime('%H:%M') if finish else None,
                'note': note,
            })
    result['saved'] = True
    return result


LOCAL_TZ = ZoneInfo('Australia/Brisbane')  # forecasts are store-local; RF timestamps are UTC


def minutes_between(earlier, later):
    """later - earlier in whole minutes, both times on the same day."""
    day = datetime.date(2000, 1, 1)
    delta = datetime.datetime.combine(day, later) - datetime.datetime.combine(day, earlier)
    return int(round(delta.total_seconds() / 60))


def capture_actuals(date):
    """Record when each department's cages actually finished on `date` (store-local).

    From RF's cage report: cages with end_at, converted UTC -> Australia/Brisbane, kept if the
    local end date is `date`. Each aisle maps to its department; actual_finish = the latest
    local end time (to the minute) among that department's finished cages that day.
    The (date, department) CageForecast row gets actual_finish set (forecast_finish untouched);
    a department with no row yet gets one with just the actual (0 cage minutes / people).
    RF down -> nothing is changed and status/message say why.
    """
    result = {'date': str(date), 'status': 'ok', 'message': '', 'saved': False,
              'departments': [], 'unmatched_aisles': []}
    try:
        cages = fetch_cage_report()
    except RefeedingError as exc:
        result.update(status='feeding_unavailable', message=f'{exc} Nothing changed.')
        return result

    dept_by_aisle = {}
    for aisle in Aisle.objects.select_related('department'):
        number = normalise_aisle(aisle.name)
        if number:
            dept_by_aisle[number] = aisle.department

    latest, counts, unmatched = {}, {}, set()  # department id -> latest local end / cages finished
    for cage in cages:
        if not isinstance(cage, dict):
            continue
        ended = _parse_time(cage.get('end_at'))
        if ended is None:
            continue
        local = ended.astimezone(LOCAL_TZ)
        if local.date() != date:
            continue
        aisle = normalise_aisle(cage.get('aisle_label'))
        dept = dept_by_aisle.get(aisle)
        if dept is None:
            unmatched.add(aisle or '?')
            continue
        if dept.id not in latest or local > latest[dept.id][1]:
            latest[dept.id] = (dept, local)
        counts[dept.id] = counts.get(dept.id, 0) + 1

    result['unmatched_aisles'] = sorted(unmatched, key=lambda a: (not a.isdigit(), int(a) if a.isdigit() else 0, a))
    if not latest:
        result['message'] = f'No finished cages in assigned aisles on {date}. Nothing changed.'
        return result

    with transaction.atomic():
        for dept_id, (dept, local) in sorted(latest.items(), key=lambda kv: kv[1][0].name):
            # Nearest minute, like forecast_finish (clamped so 23:59:45 stays on the same day).
            rounded = local.replace(second=0, microsecond=0)
            if local.second >= 30 and (rounded.hour, rounded.minute) != (23, 59):
                rounded += datetime.timedelta(minutes=1)
            actual = rounded.time().replace(tzinfo=None)
            row, created = CageForecast.objects.get_or_create(
                date=date, department=dept,
                defaults={'cage_minutes': 0, 'people_assigned': 0, 'actual_finish': actual},
            )
            if not created:
                row.actual_finish = actual
                row.save(update_fields=['actual_finish'])
            forecast = row.forecast_finish
            result['departments'].append({
                'department_id': dept.id,
                'department': dept.name,
                'cages_finished': counts[dept_id],
                'forecast_finish': forecast.strftime('%H:%M') if forecast else None,
                'actual_finish': actual.strftime('%H:%M'),
                'gap_minutes': minutes_between(forecast, actual) if forecast else None,
                'created_row': created,
            })
    result['saved'] = True
    return result
