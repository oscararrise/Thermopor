from django.db import migrations, models
class Migration(migrations.Migration):
    dependencies=[("erp","0001_initial")]
    operations=[migrations.AddField(model_name="order",name="creation_key",field=models.UUIDField(blank=True,editable=False,null=True,unique=True))]
