# The rating model's estimates sit beside the raters' junctions, marked. The database default lets
# an older ORM, which leaves the column out, still create a row.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0085_closure_winter"),
    ]

    operations = [
        migrations.AddField(
            model_name="junctionrater",
            name="by_model",
            field=models.BooleanField(db_default=False, default=False),
        ),
    ]
