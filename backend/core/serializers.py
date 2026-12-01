from rest_framework import serializers

from .models import CageForecast, Demand, Department, Employee
from .planning import minutes_between


class EmployeeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Employee
        fields = ['id', 'name', 'experience_level', 'work_day', 'start_time', 'end_time', 'active']

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Name cannot be blank.')
        return value


class DepartmentSerializer(serializers.ModelSerializer):
    # Optional on create from the floor plan (only name + colour are asked for there).
    base_staff = serializers.IntegerField(min_value=0, default=1, write_only=True)

    class Meta:
        model = Department
        fields = ['id', 'name', 'color', 'base_staff']


class DemandSerializer(serializers.ModelSerializer):
    # hour 0–23 is enforced by the model's validators; counts can't be negative.
    expected_customers = serializers.IntegerField(min_value=0)
    cages_waiting = serializers.IntegerField(min_value=0)

    class Meta:
        model = Demand
        fields = ['id', 'department', 'date', 'hour', 'expected_customers', 'cages_waiting', 'source']
        read_only_fields = ['source']  # always manager_entered (model default) for this form
        # Replace DRF's generic unique-together message with a clearer one (see validate()).
        validators = []

    def validate(self, attrs):
        if Demand.objects.filter(department=attrs['department'], date=attrs['date'], hour=attrs['hour']).exists():
            raise serializers.ValidationError(
                f"Demand for {attrs['department']} on {attrs['date']} at {attrs['hour']:02d}:00 already exists."
            )
        return attrs


class CageForecastSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source='department.name', read_only=True)
    color = serializers.CharField(source='department.color', read_only=True)
    forecast_finish = serializers.TimeField(format='%H:%M', read_only=True)
    actual_finish = serializers.TimeField(format='%H:%M', read_only=True)

    class Meta:
        model = CageForecast
        fields = [
            'id', 'date', 'department', 'department_name', 'color', 'cage_minutes',
            'people_assigned', 'forecast_finish', 'actual_finish', 'created_at',
        ]


class ForecastHistorySerializer(CageForecastSerializer):
    """A CageForecast row plus gap_minutes = actual - forecast (null if either is missing)."""

    gap_minutes = serializers.SerializerMethodField()

    class Meta(CageForecastSerializer.Meta):
        fields = [
            'id', 'date', 'department', 'department_name', 'color', 'cage_minutes',
            'people_assigned', 'forecast_finish', 'actual_finish', 'gap_minutes',
        ]

    def get_gap_minutes(self, row):
        if row.forecast_finish is None or row.actual_finish is None:
            return None
        return minutes_between(row.forecast_finish, row.actual_finish)
