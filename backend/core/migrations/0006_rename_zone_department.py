from django.db import migrations, models


class Migration(migrations.Migration):
    """Rename Zone -> Department (and every `zone` FK -> `department`), keeping all rows."""

    dependencies = [
        ('core', '0005_assignment_unique_employee_date_hour'),
    ]

    operations = [
        # Aisle's old free-text `department` column is replaced by the FK below.
        migrations.RemoveField(model_name='aisle', name='department'),
        migrations.RemoveConstraint(model_name='demand', name='unique_zone_date_hour'),
        migrations.RenameModel(old_name='Zone', new_name='Department'),
        migrations.RenameField(model_name='aisle', old_name='zone', new_name='department'),
        migrations.RenameField(model_name='demand', old_name='zone', new_name='department'),
        migrations.RenameField(model_name='task', old_name='zone', new_name='department'),
        migrations.RenameField(model_name='assignment', old_name='zone', new_name='department'),
        migrations.AddConstraint(
            model_name='demand',
            constraint=models.UniqueConstraint(
                fields=('department', 'date', 'hour'), name='unique_department_date_hour'
            ),
        ),
    ]
