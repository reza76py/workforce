import datetime

from django.db import transaction
from rest_framework import mixins, viewsets
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .planning import build_forecasts, capture_actuals, distribute_people_by_cage, staff_departments_by_cage
from .refeeding import fetch_cage_details_by_aisle, normalise_aisle
from .models import Aisle, CageForecast, Demand, Department, Employee
from .serializers import CageForecastSerializer, DemandSerializer, ForecastHistorySerializer, DepartmentSerializer, EmployeeSerializer


class EmployeeViewSet(viewsets.ModelViewSet):
    """/api/employees/ — list, create, update (PUT/PATCH) and delete employees."""

    queryset = Employee.objects.all().order_by('name')
    serializer_class = EmployeeSerializer


class DepartmentViewSet(viewsets.ModelViewSet):
    """/api/departments/ — list, create {name, color}, PATCH (rename/recolour) and DELETE.

    DELETE removes the department's aisle assignments (those aisles become unassigned) and
    its cage forecasts. If it also has demand, task or shift-assignment rows, those would be
    deleted too, so the API answers 409 with the counts unless called with ?force=true.
    """

    queryset = Department.objects.all().order_by('name')
    serializer_class = DepartmentSerializer

    def destroy(self, request, *args, **kwargs):
        dept = self.get_object()
        at_risk = {
            'demand': dept.demand_set.count(),
            'tasks': dept.task_set.count(),
            'shift_assignments': dept.assignment_set.count(),
        }
        at_risk = {k: v for k, v in at_risk.items() if v}
        if at_risk and request.query_params.get('force') != 'true':
            return Response(
                {'detail': f'{dept.name} still has related records that would be deleted too.', 'related': at_risk},
                status=409,
            )
        with transaction.atomic():
            Aisle.objects.filter(department=dept).delete()  # aisles go back to unassigned
            dept.delete()  # cascades forecasts (and, when forced, demand/tasks/assignments)
        return Response(status=204)


class DemandViewSet(mixins.CreateModelMixin, viewsets.GenericViewSet):
    """POST /api/demand/ — create one Demand row."""

    queryset = Demand.objects.all()
    serializer_class = DemandSerializer


@api_view(['GET'])
def plan_view(request):
    """GET /api/plan/?people=5&date=2026-11-29 — split people across departments by cage minutes.

    date is optional (defaults to today). Feeding outages return 200 with status 'feeding_unavailable'.
    """
    try:
        people = int(request.query_params.get('people', ''))
        if people < 0:
            raise ValueError
    except ValueError:
        return Response({'people': ['Required: a whole number, 0 or more.']}, status=400)

    raw_date = request.query_params.get('date')
    try:
        date = datetime.date.fromisoformat(raw_date) if raw_date else datetime.date.today()
    except ValueError:
        return Response({'date': ['Use YYYY-MM-DD.']}, status=400)

    return Response(distribute_people_by_cage(people, date))


def _aisle_sort_key(aisle):
    return (0, int(aisle), '') if aisle.isdigit() else (1, 0, aisle)


@api_view(['GET'])
def cages_view(request):
    """GET /api/cages/ — live unfinished cages per aisle from the refeeding app.

    Always 200 so the UI can show an offline state: status is 'ok' or 'offline'.
    """
    try:
        by_aisle = fetch_cage_details_by_aisle(raise_errors=True)
    except Exception as exc:  # RefeedingError or anything unexpected: report, don't crash
        return Response({'status': 'offline', 'message': str(exc), 'aisles': [], 'total_minutes': 0})

    aisles = [{'aisle': a, **by_aisle[a]} for a in sorted(by_aisle, key=_aisle_sort_key)]
    return Response({
        'status': 'ok',
        'message': '',
        'aisles': aisles,
        'total_minutes': sum(a['minutes'] for a in aisles),
    })


def _aisle_json(aisle_number, aisle_row):
    dept = aisle_row.department
    return {'aisle': aisle_number, 'department_id': dept.id, 'department_name': dept.name, 'color': dept.color}


@api_view(['GET'])
def aisles_view(request):
    """GET /api/aisles/ — aisles assigned to a department, e.g. [{aisle: "8", department_id, ...}]."""
    rows = Aisle.objects.select_related('department')
    result = [_aisle_json(normalise_aisle(a.name), a) for a in rows if normalise_aisle(a.name)]
    return Response(sorted(result, key=lambda r: _aisle_sort_key(r['aisle'])))


@api_view(['POST'])
def assign_aisle_view(request):
    """POST /api/aisles/assign {aisle: "8", department_id: X} — assign (create/update the Aisle row).

    department_id: null unassigns (deletes the Aisle row). Responds with the aisle's new state.
    """
    aisle_number = normalise_aisle(request.data.get('aisle'))
    if not aisle_number.isdigit():
        return Response({'aisle': ['Required: an aisle number like "8".']}, status=400)

    dept_id = request.data.get('department_id', '')
    if dept_id == '':
        return Response({'department_id': ['Required: a department id, or null to unassign.']}, status=400)

    with transaction.atomic():
        # Match existing rows by number, whatever their exact name ("Aisle 8", "8", ...).
        matches = [a for a in Aisle.objects.select_for_update() if normalise_aisle(a.name) == aisle_number]

        if dept_id is None:
            for a in matches:
                a.delete()
            return Response({'aisle': aisle_number, 'department_id': None, 'department_name': None, 'color': None})

        try:
            dept = Department.objects.get(pk=int(dept_id))
        except (TypeError, ValueError, Department.DoesNotExist):
            return Response({'department_id': ['No department with that id.']}, status=400)

        if matches:
            aisle, *extra = matches
            for a in extra:
                a.delete()
            aisle.department = dept
            aisle.save(update_fields=['department'])
        else:
            aisle = Aisle.objects.create(name=f'Aisle {aisle_number}', department=dept, demand_level=Aisle.DemandLevel.MEDIUM)
    return Response(_aisle_json(aisle_number, aisle))


@api_view(['GET'])
def staffing_view(request):
    """GET /api/staffing/?date=YYYY-MM-DD — active employees placed in departments by cage minutes.

    date is optional (defaults to today). Feeding outages return 200 with everyone in 'unassigned'.
    """
    raw_date = request.query_params.get('date')
    try:
        date = datetime.date.fromisoformat(raw_date) if raw_date else datetime.date.today()
    except ValueError:
        return Response({'date': ['Use YYYY-MM-DD.']}, status=400)
    return Response(staff_departments_by_cage(date))


def _date_param(request):
    """?date=YYYY-MM-DD -> date (today if missing). Raises ValueError if malformed."""
    raw = request.query_params.get('date')
    return datetime.date.fromisoformat(raw) if raw else datetime.date.today()


@api_view(['GET'])
def forecasts_view(request):
    """GET /api/forecasts/?date=YYYY-MM-DD — saved cage-finish forecasts for that day (default today)."""
    try:
        date = _date_param(request)
    except ValueError:
        return Response({'date': ['Use YYYY-MM-DD.']}, status=400)
    rows = CageForecast.objects.filter(date=date).select_related('department').order_by('department__name')
    return Response(CageForecastSerializer(rows, many=True).data)


@api_view(['POST'])
def build_forecasts_view(request):
    """POST /api/forecasts/build?date=YYYY-MM-DD — compute and snapshot forecasts (default today).

    Feeding outages still return 200: status 'feeding_unavailable', saved false, old snapshots kept.
    """
    try:
        date = _date_param(request)
    except ValueError:
        return Response({'date': ['Use YYYY-MM-DD.']}, status=400)
    return Response(build_forecasts(date))


@api_view(['POST'])
def capture_actuals_view(request):
    """POST /api/forecasts/actual?date=YYYY-MM-DD — record actual cage-finish times (default today).

    Per department: forecast_finish, actual_finish and gap_minutes (actual - forecast; + = over).
    Feeding outages still return 200: status 'feeding_unavailable', saved false, nothing changed.
    """
    try:
        date = _date_param(request)
    except ValueError:
        return Response({'date': ['Use YYYY-MM-DD.']}, status=400)
    return Response(capture_actuals(date))


@api_view(['GET'])
def forecast_history_view(request):
    """GET /api/forecasts/history?days=30 — CageForecast rows from the last N days (today included).

    Each row has gap_minutes = actual - forecast (null if either is missing).
    Newest date first, then department name.
    """
    try:
        days = int(request.query_params.get('days', 30))
        if not 1 <= days <= 366:
            raise ValueError
    except ValueError:
        return Response({'days': ['A whole number from 1 to 366.']}, status=400)
    today = datetime.date.today()
    since = today - datetime.timedelta(days=days - 1)
    rows = (
        CageForecast.objects.filter(date__gte=since, date__lte=today)
        .select_related('department')
        .order_by('-date', 'department__name')
    )
    return Response(ForecastHistorySerializer(rows, many=True).data)
