"""Step 1 of 3: the application connection, logins, discovery runs and screens belong to a FEATURE (nullable for now)."""
import django.db.models.deletion
from django.db import migrations, models


def _fk(related_name):
    return models.ForeignKey(null=True, blank=True, db_column="featureId", on_delete=django.db.models.deletion.CASCADE,
                             related_name=related_name, to="db.feature")


class Migration(migrations.Migration):
    dependencies = [("db", "0003_app_connection_and_locators")]

    operations = [
        # the copies in step 2 repeat each path once per feature, so the old per-project rule has to go first
        migrations.RemoveConstraint(model_name="locatorscreen", name="locator_screens_projectId_path_key"),
        migrations.AlterField(model_name="appconnection", name="project",
                              field=models.ForeignKey(db_column="projectId", on_delete=django.db.models.deletion.CASCADE, related_name="app_connections", to="db.project")),
        migrations.AddField(model_name="appconnection", name="feature",
                            field=models.OneToOneField(null=True, blank=True, db_column="featureId", on_delete=django.db.models.deletion.CASCADE,
                                                       related_name="app_connection", to="db.feature")),
        migrations.AddField(model_name="testlogin", name="feature", field=_fk("test_logins")),
        migrations.AddField(model_name="discoveryrun", name="feature", field=_fk("discovery_runs")),
        migrations.AddField(model_name="locatorscreen", name="feature", field=_fk("locator_screens")),
    ]
