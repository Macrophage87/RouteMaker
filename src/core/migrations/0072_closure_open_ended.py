# An agent closure with no agency last day says so (v0.31.1): "at least through" its day. The
# database default lets an older ORM, which leaves the column out, still create a row.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0071_agent_key_db_default"),
    ]

    operations = [
        migrations.AddField(
            model_name="reviewedclosure",
            name="open_ended",
            field=models.BooleanField(db_default=False, default=False),
        ),
    ]
