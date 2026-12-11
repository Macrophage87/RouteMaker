# A report's mark: a digest of the sending page's random token and the row's key, so one page
# reporting one spot twice in a day counts once (core.winter_reports; the owner, 2026-12-09).
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0074_winter_report"),
    ]

    operations = [
        migrations.AddField(
            model_name="winterreport",
            name="mark",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
    ]
