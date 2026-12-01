from django.contrib import admin

from .models import (
    Aisle,
    Assignment,
    CageForecast,
    Demand,
    Department,
    Employee,
    EmployeeSkill,
    EmployeeTaskSpeed,
    Skill,
    Task,
)

admin.site.register(Employee)
admin.site.register(Skill)
admin.site.register(EmployeeSkill)
admin.site.register(EmployeeTaskSpeed)
admin.site.register(Department)
admin.site.register(Aisle)
admin.site.register(Demand)
admin.site.register(Task)
admin.site.register(Assignment)
admin.site.register(CageForecast)
