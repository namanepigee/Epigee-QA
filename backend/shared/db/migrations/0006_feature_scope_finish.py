"""Step 3 of 3: the feature is required; the project column of these four tables goes (reach the project through the feature)."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("db", "0005_feature_scope_copy")]

    operations = [
        migrations.RemoveField(model_name="appconnection", name="project"),
        migrations.RemoveField(model_name="testlogin", name="project"),
        migrations.RemoveField(model_name="discoveryrun", name="project"),
        migrations.RemoveField(model_name="locatorscreen", name="project"),
        migrations.AlterField(model_name="appconnection", name="feature",
                              field=models.OneToOneField(db_column="featureId", on_delete=django.db.models.deletion.CASCADE, related_name="app_connection", to="db.feature")),
        migrations.AlterField(model_name="testlogin", name="feature",
                              field=models.ForeignKey(db_column="featureId", on_delete=django.db.models.deletion.CASCADE, related_name="test_logins", to="db.feature")),
        migrations.AlterField(model_name="discoveryrun", name="feature",
                              field=models.ForeignKey(db_column="featureId", on_delete=django.db.models.deletion.CASCADE, related_name="discovery_runs", to="db.feature")),
        migrations.AlterField(model_name="locatorscreen", name="feature",
                              field=models.ForeignKey(db_column="featureId", on_delete=django.db.models.deletion.CASCADE, related_name="locator_screens", to="db.feature")),
        migrations.AddConstraint(model_name="locatorscreen",
                                 constraint=models.UniqueConstraint(fields=("feature", "path"), name="locator_screens_featureId_path_key")),
    ]
