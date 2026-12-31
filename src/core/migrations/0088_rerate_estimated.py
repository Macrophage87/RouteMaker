"""Re-rate drafts of streets only the trained model had rated (core.rerate_agent, v0.56.0)."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("core", "0087_new_lane_drafts")]

    operations = [
        migrations.AlterField(
            model_name="reratedraft",
            name="source",
            field=models.CharField(
                choices=[
                    ("facts_changed", "Facts changed since rated"),
                    ("survey", "Riders' survey answers"),
                    ("new_lane", "New bike lane"),
                    ("estimated", "Only the trained model has rated it"),
                ],
                max_length=16,
            ),
        )
    ]
