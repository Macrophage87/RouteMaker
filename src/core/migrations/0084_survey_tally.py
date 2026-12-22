# Keep finished survey spots on the device: the account keeps only the count.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Count, Q


def to_counts(apps, schema_editor):
    done = apps.get_model("core", "SurveyDone")
    tally = apps.get_model("core", "SurveyTally")
    rows = done.objects.values("user_id").annotate(
        answered=Count("id"), counted=Count("id", filter=Q(counted=True))
    )
    tally.objects.bulk_create(
        tally(user_id=r["user_id"], answered=r["answered"], counted=r["counted"]) for r in rows
    )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0083_network_figure_views"),
    ]

    operations = [
        migrations.CreateModel(
            name="SurveyTally",
            fields=[
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        primary_key=True,
                        related_name="+",
                        serialize=False,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                ("answered", models.PositiveIntegerField(default=0)),
                ("counted", models.PositiveIntegerField(default=0)),
            ],
            options={"db_table": "survey_tally"},
        ),
        migrations.RunPython(to_counts, migrations.RunPython.noop),
        migrations.DeleteModel(name="SurveyDone"),
    ]
