# The re-rate agent's drafts (core.rerate_agent; brainstorm item 11, the owner, 2026-12-03).
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0072_closure_open_ended"),
    ]

    operations = [
        migrations.CreateModel(
            name="RerateDraft",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("key", models.CharField(max_length=120, unique=True)),
                (
                    "source",
                    models.CharField(
                        choices=[
                            ("facts_changed", "Facts changed since rated"),
                            ("survey", "Riders' survey answers"),
                        ],
                        max_length=16,
                    ),
                ),
                ("osm_way_id", models.BigIntegerField(db_index=True)),
                ("ways", models.JSONField(default=list)),
                ("name", models.CharField(blank=True, default="", max_length=200)),
                ("old_step", models.FloatField(blank=True, null=True)),
                ("old_adjustment", models.CharField(blank=True, default="", max_length=120)),
                ("asked", models.TextField(blank=True, default="")),
                ("facts", models.JSONField(blank=True, default=dict)),
                ("level", models.CharField(max_length=8)),
                ("confidence", models.CharField(blank=True, default="", max_length=8)),
                ("why", models.TextField(blank=True, default="")),
                ("skeptic_level", models.CharField(blank=True, default="", max_length=8)),
                ("skeptic_why", models.TextField(blank=True, default="")),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("agreed", "Rater and skeptic agree"),
                            ("disputed", "The skeptic disagrees"),
                            ("exported", "Written to an override file"),
                            ("superseded", "A newer draft answers the road"),
                        ],
                        max_length=10,
                    ),
                ),
                ("cost_usd", models.FloatField(default=0)),
                ("created", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("exported_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={"db_table": "rerate_draft", "ordering": ("-created",)},
        ),
    ]
