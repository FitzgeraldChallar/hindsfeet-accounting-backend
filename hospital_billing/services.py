from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.utils import timezone
from invoicing.models import Invoice
from invoicing.services import InvoicingService
from .models import HospitalBill, HospitalBillItem, InsuranceClaim, InsuranceTariff


def money(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class HospitalBillingService:
    @staticmethod
    def _tariff_price(*, company, provider, plan, service, currency, on_date):
        tariffs = InsuranceTariff.objects.filter(
            company=company, provider=provider, service=service,
            currency=currency, is_active=True, effective_from__lte=on_date,
        ).filter(
            models_q_effective_to(on_date)
        )
        exact = tariffs.filter(plan=plan).order_by("-effective_from", "-id").first()
        if exact:
            return exact.negotiated_price
        general = tariffs.filter(plan__isnull=True).order_by("-effective_from", "-id").first()
        if general:
            return general.negotiated_price
        if currency != service.default_currency:
            raise ValueError(
                f"No {currency} tariff exists for {service.name} with {provider.name}."
            )
        return service.standard_price

    @staticmethod
    @transaction.atomic
    def create_bill(*, company, patient, bill_number, invoice_date, due_date,
                    currency, items, created_by, insurance_plan=None, notes=""):
        if patient.company_id != company.id:
            raise ValueError("Patient does not belong to this organization.")
        if insurance_plan and insurance_plan.company_id != company.id:
            raise ValueError("Insurance plan does not belong to this organization.")
        if insurance_plan and not insurance_plan.is_active:
            raise ValueError("The selected insurance plan is inactive.")
        if patient.insurance_plan_id and insurance_plan and patient.insurance_plan_id != insurance_plan.id:
            raise ValueError("Selected insurance plan does not match the patient's registered policy.")
        if patient.policy_expiry and patient.policy_expiry < invoice_date and insurance_plan:
            raise ValueError("The patient's insurance policy has expired.")
        if not items:
            raise ValueError("A hospital bill must contain at least one service.")

        bill = HospitalBill.objects.create(
            company=company, patient=patient, bill_number=bill_number,
            insurance_plan=insurance_plan, invoice_date=invoice_date,
            due_date=due_date, currency=currency, notes=notes,
            created_by=created_by,
        )
        gross_total = Decimal("0.00")
        patient_total = Decimal("0.00")
        insurer_total = Decimal("0.00")
        patient_invoice_items = []
        insurer_invoice_items = []

        for item in items:
            service = item["service"]
            if service.company_id != company.id or not service.is_active:
                raise ValueError("Every selected service must be active and belong to this organization.")
            quantity = Decimal(item["quantity"])
            if quantity <= 0:
                raise ValueError("Service quantity must be greater than zero.")

            if insurance_plan:
                price = HospitalBillingService._tariff_price(
                    company=company, provider=insurance_plan.provider,
                    plan=insurance_plan, service=service,
                    currency=currency, on_date=invoice_date,
                )
                coverage = Decimal(item.get("coverage_percent", insurance_plan.default_coverage_percent))
            else:
                if currency != service.default_currency and not item.get("unit_price"):
                    raise ValueError(
                        f"{service.name} has a standard price in {service.default_currency}. "
                        f"Enter a {currency} unit price or configure an insurer tariff."
                    )
                price = Decimal(item.get("unit_price", service.standard_price))
                coverage = Decimal("0.00")

            if "unit_price" in item and item["unit_price"] is not None:
                price = Decimal(item["unit_price"])
            if coverage < 0 or coverage > 100:
                raise ValueError("Coverage percentage must be between 0 and 100.")

            line_gross = money(quantity * price)
            line_insurer = money(line_gross * coverage / Decimal("100"))
            line_patient = line_gross - line_insurer

            HospitalBillItem.objects.create(
                bill=bill, service=service, description=service.name,
                quantity=quantity, unit_price=price, coverage_percent=coverage,
                gross_amount=line_gross, insurer_amount=line_insurer,
                patient_amount=line_patient,
            )
            gross_total += line_gross
            insurer_total += line_insurer
            patient_total += line_patient
            if line_patient > 0:
                patient_invoice_items.append({
                    "description": f"{service.name} (patient responsibility; quantity {quantity})",
                    "quantity": Decimal("1.00"),
                    "unit_price": line_patient,
                })
            if line_insurer > 0:
                insurer_invoice_items.append({
                    "description": f"{service.name} (insurance share; quantity {quantity})",
                    "quantity": Decimal("1.00"),
                    "unit_price": line_insurer,
                })

        gross_total = money(gross_total)
        if gross_total <= 0:
            raise ValueError("A hospital bill must have a positive total.")
        insurer_total = money(insurer_total)
        patient_total = money(patient_total)
        if money(patient_total + insurer_total) != gross_total:
            raise ValueError("Patient and insurer allocations do not equal the bill total.")

        bill.gross_amount = gross_total
        bill.patient_amount = patient_total
        bill.insurer_amount = insurer_total

        if patient_total > 0:
            patient_invoice = InvoicingService.create_invoice(
                company=company, customer=patient.customer,
                invoice_number=f"HB-{bill.pk}-PAT",
                invoice_date=invoice_date, due_date=due_date,
                created_by=created_by, items=patient_invoice_items,
                currency=currency,
                notes=f"Hospital bill {bill_number} - patient responsibility",
                issue=True,
            )
            bill.patient_invoice = patient_invoice

        if insurer_total > 0:
            insurer_customer = insurance_plan.provider.customer
            insurer_invoice = InvoicingService.create_invoice(
                company=company, customer=insurer_customer,
                invoice_number=f"HB-{bill.pk}-INS",
                invoice_date=invoice_date, due_date=due_date,
                created_by=created_by, items=insurer_invoice_items,
                currency=currency,
                notes=f"Hospital bill {bill_number} - insurance claim",
                issue=True,
            )
            bill.insurer_invoice = insurer_invoice
            InsuranceClaim.objects.create(
                company=company, bill=bill, provider=insurance_plan.provider,
                insurer_invoice=insurer_invoice,
                claim_number=f"CLM-{bill_number}",
                claimed_amount=insurer_total,
            )

        bill.status = HospitalBill.Status.ISSUED
        bill.save()
        return bill

    @staticmethod
    @transaction.atomic
    def update_claim(*, claim, status, approved_amount=None, decision_date=None,
                     rejection_reason="", notes=""):
        allowed = {choice[0] for choice in InsuranceClaim.Status.choices}
        if status not in allowed:
            raise ValueError("Invalid insurance claim status.")
        if status == InsuranceClaim.Status.PAID and claim.insurer_invoice.balance_due > 0:
            raise ValueError("A claim cannot be marked paid while its insurer invoice has an outstanding balance.")
        if approved_amount is not None:
            approved_amount = Decimal(approved_amount)
            if approved_amount < 0 or approved_amount > claim.claimed_amount:
                raise ValueError("Approved amount must be between zero and the claimed amount.")
            claim.approved_amount = approved_amount
        claim.status = status
        claim.decision_date = decision_date or (timezone.localdate() if status in {
            InsuranceClaim.Status.APPROVED,
            InsuranceClaim.Status.PARTIALLY_APPROVED,
            InsuranceClaim.Status.REJECTED,
        } else claim.decision_date)
        claim.rejection_reason = rejection_reason
        claim.notes = notes
        if status == InsuranceClaim.Status.SUBMITTED and not claim.submitted_at:
            claim.submitted_at = timezone.now()
        claim.save()
        return claim


def models_q_effective_to(on_date):
    from django.db.models import Q
    return Q(effective_to__isnull=True) | Q(effective_to__gte=on_date)
