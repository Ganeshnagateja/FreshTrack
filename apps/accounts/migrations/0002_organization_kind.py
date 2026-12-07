from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="organization",
            name="kind",
            field=models.CharField(
                choices=[
                    ("restaurant", "Restaurant / food business"),
                    ("ngo", "NGO / community kitchen"),
                ],
                default="restaurant",
                max_length=16,
            ),
        ),
    ]
