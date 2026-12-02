from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("companies", "0007_alter_company_logo")]

    operations = [
        migrations.AlterField(
            model_name="company",
            name="business_type",
            field=models.CharField(
                choices=[
                    ("HOLDING", "Holding / Parent Company"),
                    ("RETAIL", "Retail / Trading"),
                    ("GAS_STATION", "Gas Station"),
                    ("PROFESSIONAL_SERVICES", "Professional Services"),
                    ("HR_CONSULTING", "HR / Consulting"),
                    ("HEALTHCARE", "Laboratory / Healthcare"),
                    ("HOSPITAL", "Hospital"),
                    ("OTHER", "Other"),
                ],
                default="OTHER",
                max_length=40,
            ),
        ),
    ]
