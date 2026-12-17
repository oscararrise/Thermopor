from django.core.validators import MinValueValidator
from django.db import migrations, models


def check_rollback(apps, schema_editor):
    records = apps.get_model("erp", "ProductionRecord").objects.using(schema_editor.connection.alias)
    if records.filter(quantity=0).exists():
        raise RuntimeError("Hay turnos corregidos a cero. No se puede restaurar el mínimo de una unidad.")


class Migration(migrations.Migration):
    dependencies = [("erp", "0003_dispatch_delivered_by_dispatch_delivered_date_and_more")]
    operations = [
        migrations.RemoveConstraint(model_name="productionrecord", name="production_valid"),
        migrations.AlterField(
            model_name="productionrecord", name="quantity",
            field=models.PositiveIntegerField(validators=[MinValueValidator(0)]),
        ),
        migrations.AddConstraint(
            model_name="productionrecord",
            constraint=models.CheckConstraint(
                condition=models.Q(quantity__gte=0, shift__in=[1, 2]), name="production_valid"
            ),
        ),
        migrations.RunPython(migrations.RunPython.noop, check_rollback),
    ]
