from django.db import migrations, models
import django.db.models.deletion


def profiles(apps, schema_editor):
    groups = apps.get_model("auth", "Group").objects.using(schema_editor.connection.alias)
    for name in ("Vendedor", "Producción", "Ventas", "Gerencia"):
        groups.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [("erp", "0004_allow_zero_production_corrections")]
    operations = [
        migrations.CreateModel(
            name="AccountControl",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("must_change", models.BooleanField(default=True)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                              related_name="access_control", to="erp.customuser")),
            ],
        ),
        migrations.RunPython(profiles, migrations.RunPython.noop),
    ]
