"""Remove what 0004 copied."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("configured_sources", "0004_copy_apis")]

    operations = [
        migrations.AlterField(
            model_name="figuresource",
            name="api",
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="figures",
                to="django_providerkit.apisource",
            ),
        ),
        migrations.RunSQL(
            """
            ALTER TABLE configured_sources_figuresource DROP COLUMN IF EXISTS former_api_id;
            DROP TABLE IF EXISTS django_providerkit_api_apifield,
                django_providerkit_api_apiparameter, django_providerkit_api_apirule,
                django_providerkit_api_apisource;
            """,
            migrations.RunSQL.noop,
        ),
    ]
