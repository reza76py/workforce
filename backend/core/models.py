from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models


class Speed(models.TextChoices):
    FAST = 'fast', 'Fast'
    MEDIUM = 'medium', 'Medium'
    SLOW = 'slow', 'Slow'


class Employee(models.Model):
    class ExperienceLevel(models.TextChoices):
        SENIOR = 'senior', 'Senior'
        MEDIUM = 'medium', 'Medium'
        BEGINNER = 'beginner', 'Beginner'

    name = models.CharField(max_length=100)
    experience_level = models.CharField(max_length=10, choices=ExperienceLevel.choices)
    # The shift this person works; all optional until rostering uses them.
    work_day = models.DateField(null=True, blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Skill(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class EmployeeSkill(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    skill = models.ForeignKey(Skill, on_delete=models.CASCADE)
    allowed = models.BooleanField()
    customer_speed = models.CharField(max_length=10, choices=Speed.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['employee', 'skill'], name='unique_employee_skill'),
        ]

    def __str__(self):
        return f'{self.employee} - {self.skill}'


class EmployeeTaskSpeed(models.Model):
    class TaskType(models.TextChoices):
        CAGE = 'cage', 'Cage'
        RECOVERY = 'recovery', 'Recovery'
        GAP = 'gap', 'Gap'
        TROLLEY = 'trolley', 'Trolley'

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    task_type = models.CharField(max_length=10, choices=TaskType.choices)
    speed = models.CharField(max_length=10, choices=Speed.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['employee', 'task_type'], name='unique_employee_task_type'),
        ]

    def __str__(self):
        return f'{self.employee} - {self.task_type}'


hex_color = RegexValidator(r'^#[0-9a-fA-F]{6}$', 'Use a hex colour like #4f8cff.')


class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)
    base_staff = models.IntegerField()
    color = models.CharField(max_length=7, default='#4f8cff', validators=[hex_color])

    def __str__(self):
        return self.name


class Aisle(models.Model):
    class DemandLevel(models.TextChoices):
        VERY_BUSY = 'very_busy', 'Very busy'
        MEDIUM = 'medium', 'Medium'
        QUIET = 'quiet', 'Quiet'

    name = models.CharField(max_length=100, unique=True)
    department = models.ForeignKey(Department, on_delete=models.CASCADE)
    demand_level = models.CharField(max_length=10, choices=DemandLevel.choices)

    def __str__(self):
        return self.name


class Demand(models.Model):
    class Source(models.TextChoices):
        MANAGER_ENTERED = 'manager_entered', 'Manager entered'
        ML_PREDICTED = 'ml_predicted', 'ML predicted'
        ESTIMATED = 'estimated', 'Estimated'

    department = models.ForeignKey(Department, on_delete=models.CASCADE)
    date = models.DateField()
    hour = models.IntegerField(validators=[MinValueValidator(0), MaxValueValidator(23)])
    expected_customers = models.IntegerField()
    cages_waiting = models.IntegerField()
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANAGER_ENTERED)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['department', 'date', 'hour'], name='unique_department_date_hour'),
        ]

    def __str__(self):
        return f'{self.department} {self.date} {self.hour:02d}:00'


class Task(models.Model):
    class TaskType(models.TextChoices):
        RECOVERY = 'recovery', 'Recovery'
        GAP = 'gap', 'Gap'
        TROLLEY = 'trolley', 'Trolley'

    class Source(models.TextChoices):
        MANAGER_ENTERED = 'manager_entered', 'Manager entered'
        ESTIMATED = 'estimated', 'Estimated'
        ML_PREDICTED = 'ml_predicted', 'ML predicted'

    # Blank department means the task is store-wide.
    department = models.ForeignKey(Department, on_delete=models.CASCADE, null=True, blank=True)
    date = models.DateField()
    task_type = models.CharField(max_length=10, choices=TaskType.choices)
    minutes_required = models.IntegerField()
    # Blank deadline_hour means no deadline.
    deadline_hour = models.IntegerField(
        null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(23)]
    )
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANAGER_ENTERED)

    def __str__(self):
        department = self.department or 'Store-wide'
        return f'{department} {self.task_type} {self.date} ({self.minutes_required} min)'


class Assignment(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    department = models.ForeignKey(Department, on_delete=models.CASCADE)
    date = models.DateField()
    hour = models.IntegerField(validators=[MinValueValidator(0), MaxValueValidator(23)])
    reason = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['employee', 'date', 'hour'], name='unique_employee_date_hour'),
        ]

    def __str__(self):
        return f'{self.employee} -> {self.department} {self.date} {self.hour:02d}:00'


class CageForecast(models.Model):
    """Snapshot of when a department's waiting cages should be done on a given day."""

    date = models.DateField()
    department = models.ForeignKey(Department, on_delete=models.CASCADE)
    cage_minutes = models.IntegerField()  # waiting cage minutes when the forecast was built
    people_assigned = models.IntegerField()
    # Null = no one assigned to cages (or no start time known), so no finish can be forecast.
    forecast_finish = models.TimeField(null=True, blank=True)
    actual_finish = models.TimeField(null=True, blank=True)  # filled in later
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['date', 'department'], name='unique_forecast_date_department'),
        ]

    def __str__(self):
        return f'{self.department} {self.date}: finish {self.forecast_finish or "-"}'
