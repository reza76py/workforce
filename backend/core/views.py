from rest_framework import mixins, viewsets

from .models import Demand, Employee, Zone
from .serializers import DemandSerializer, EmployeeSerializer, ZoneSerializer


class EmployeeViewSet(viewsets.ReadOnlyModelViewSet):
    """GET /api/employees/ — list all employees (read-only)."""

    queryset = Employee.objects.all().order_by('name')
    serializer_class = EmployeeSerializer


class ZoneViewSet(viewsets.ReadOnlyModelViewSet):
    """GET /api/zones/ — list all zones (read-only)."""

    queryset = Zone.objects.all().order_by('name')
    serializer_class = ZoneSerializer


class DemandViewSet(mixins.CreateModelMixin, viewsets.GenericViewSet):
    """POST /api/demand/ — create one Demand row."""

    queryset = Demand.objects.all()
    serializer_class = DemandSerializer
