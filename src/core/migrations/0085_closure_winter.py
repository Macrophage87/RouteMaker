# A closure that is only for the winter (v0.51.0) has its own sign on the map. The database default
# lets an older ORM, which leaves the column out, still create a row.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0084_survey_tally"),
    ]

    operations = [
        migrations.AddField(
            model_name="reviewedclosure",
            name="winter",
            field=models.BooleanField(db_default=False, default=False),
        ),
    ]
