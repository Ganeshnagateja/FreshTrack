from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0008_purchase_commitments_and_donation_feedback")]

    operations = [
        migrations.AddField(
            model_name="donationfeedback",
            name="taste_rating",
            field=models.PositiveSmallIntegerField(default=3),
            preserve_default=False,
        ),
        migrations.AddConstraint(
            model_name="donationfeedback",
            constraint=models.CheckConstraint(
                condition=models.Q(("taste_rating__gte", 1), ("taste_rating__lte", 5)),
                name="feedback_taste_rating_1_5",
            ),
        ),
    ]
