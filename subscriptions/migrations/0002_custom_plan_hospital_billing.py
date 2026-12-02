from decimal import Decimal
from django.db import migrations, models


def seed_custom_plan(apps, schema_editor):
    Feature = apps.get_model("subscriptions", "Feature")
    Plan = apps.get_model("subscriptions", "Plan")
    PlanFeature = apps.get_model("subscriptions", "PlanFeature")

    feature, _ = Feature.objects.get_or_create(
        key="hospital_billing",
        defaults={
            "name": "Hospital Billing & Insurance Management",
            "description": "Patient billing, insurer tariffs, claims and insurance receivables.",
            "is_active": True,
        },
    )
    feature.is_active = True
    feature.save(update_fields=["is_active"])

    plan, _ = Plan.objects.get_or_create(
        code="CUSTOM",
        defaults={
            "name": "Custom",
            "monthly_price": Decimal("0.00"),
            "description": "Negotiated pricing and configurable features. Contact Hindsfeet for a tailored subscription.",
            "display_order": 3,
            "is_active": True,
        },
    )
    # A Custom plan starts with the standard core platform features plus
    # Hospital Billing. Additional negotiated features can be enabled by
    # Hindsfeet administrators in Plan Features.
    baseline = {
        "core_accounting", "sales_invoicing", "purchases_expenses",
        "banking", "standard_reports", "multi_currency", "email_support",
        "company_users", "hospital_billing",
    }
    for item in Feature.objects.all():
        PlanFeature.objects.update_or_create(
            plan=plan, feature=item,
            defaults={"enabled": item.key in baseline},
        )


def reverse_custom_plan(apps, schema_editor):
    Plan = apps.get_model("subscriptions", "Plan")
    Feature = apps.get_model("subscriptions", "Feature")
    PlanFeature = apps.get_model("subscriptions", "PlanFeature")
    plan = Plan.objects.filter(code="CUSTOM").first()
    if plan:
        PlanFeature.objects.filter(plan=plan).delete()
        plan.delete()
    Feature.objects.filter(key="hospital_billing").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("subscriptions", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="plan",
            name="code",
            field=models.CharField(
                choices=[
                    ("ESSENTIAL", "Essential"),
                    ("PLUS", "Plus"),
                    ("COMPLETE", "Complete"),
                    ("CUSTOM", "Custom"),
                ],
                max_length=20,
                unique=True,
            ),
        ),
        migrations.RunPython(seed_custom_plan, reverse_custom_plan),
    ]
