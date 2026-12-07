# Riders' reports of snow and ice (core.winter_reports; the owner, 2026-12-06).
import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0073_rerate_draft"),
    ]

    operations = [
        migrations.CreateModel(
            name="WinterReport",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("lon", models.FloatField()),
                ("lat", models.FloatField()),
                ("day", models.DateField(db_index=True)),
                ("level", models.PositiveSmallIntegerField()),
                ("cleared", models.DateField(blank=True, null=True)),
            ],
            options={
                "db_table": "winter_report",
                "indexes": [models.Index(fields=["lat", "lon"], name="winter_report_spot")],
            },
        ),
    ]
