from rest_framework import serializers

from .models import Demand, Employee, Zone


class EmployeeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Employee
        fields = ['id', 'name', 'experience_level', 'employment_type', 'active']


class ZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = Zone
        fields = ['id', 'name']


class DemandSerializer(serializers.ModelSerializer):
    # hour 0–23 is enforced by the model's validators; counts can't be negative.
    expected_customers = serializers.IntegerField(min_value=0)
    cages_waiting = serializers.IntegerField(min_value=0)

    class Meta:
        model = Demand
        fields = ['id', 'zone', 'date', 'hour', 'expected_customers', 'cages_waiting', 'source']
        read_only_fields = ['source']  # always manager_entered (model default) for this form
        # Replace DRF's generic unique-together message with a clearer one (see validate()).
        validators = []

    def validate(self, attrs):
        if Demand.objects.filter(zone=attrs['zone'], date=attrs['date'], hour=attrs['hour']).exists():
            raise serializers.ValidationError(
                f"Demand for {attrs['zone']} on {attrs['date']} at {attrs['hour']:02d}:00 already exists."
            )
        return attrs
