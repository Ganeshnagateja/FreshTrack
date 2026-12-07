from django.db import migrations, models


def mark_existing_synthetic_rows(apps, schema_editor):
    HistoricalRecord = apps.get_model("inventory", "HistoricalRecord")
    HistoricalRecord.objects.filter(
        source="other", notes__startswith="SYNTHETIC DEMO DATA"
    ).update(source="demo")


class Migration(migrations.Migration):
    dependencies = [("inventory", "0005_ai_forecasts")]

    operations = [
        migrations.AlterField(
            model_name="historicalrecord",
            name="source",
            field=models.CharField(
                choices=[
                    ("manual", "Manual entry"),
                    ("csv", "CSV import"),
                    ("pos", "POS export"),
                    ("other", "Other source"),
                    ("demo", "Synthetic demonstration data"),
                ],
                default="manual",
                max_length=10,
            ),
        ),
        migrations.RunPython(mark_existing_synthetic_rows, migrations.RunPython.noop),
    ]
