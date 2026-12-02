from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone


class CompanyOwnedModel(models.Model):
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE)

    class Meta:
        abstract = True


class InsuranceProvider(CompanyOwnedModel):
    name = models.CharField(max_length=180)
    customer = models.OneToOneField(
        "invoicing.Customer", on_delete=models.PROTECT,
        related_name="hospital_insurance_provider",
    )
    claims_email = models.EmailField(blank=True)
    claims_phone = models.CharField(max_length=40, blank=True)
    contract_reference = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=("company", "name"), name="uniq_hosp_insurer_name"),
        ]

    def __str__(self):
        return self.name


class InsurancePlan(CompanyOwnedModel):
    provider = models.ForeignKey(InsuranceProvider, on_delete=models.PROTECT, related_name="plans")
    name = models.CharField(max_length=150)
    policy_type = models.CharField(max_length=80, blank=True)
    default_coverage_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("80.00"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    requires_preauthorization = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("provider__name", "name")
        constraints = [
            models.UniqueConstraint(fields=("company", "provider", "name"), name="uniq_hosp_insurance_plan"),
        ]

    def __str__(self):
        return f"{self.provider.name} - {self.name}"


class HospitalPatient(CompanyOwnedModel):
    patient_number = models.CharField(max_length=40)
    customer = models.OneToOneField(
        "invoicing.Customer", on_delete=models.PROTECT,
        related_name="hospital_patient",
    )
    date_of_birth = models.DateField(null=True, blank=True)
    sex = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    emergency_contact = models.CharField(max_length=180, blank=True)
    insurance_plan = models.ForeignKey(
        InsurancePlan, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="patients",
    )
    policy_number = models.CharField(max_length=100, blank=True)
    member_number = models.CharField(max_length=100, blank=True)
    policy_expiry = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("patient_number",)
        constraints = [
            models.UniqueConstraint(fields=("company", "patient_number"), name="uniq_hosp_patient_number"),
        ]

    @property
    def full_name(self):
        return self.customer.name

    def __str__(self):
        return f"{self.patient_number} - {self.customer.name}"


class HospitalService(CompanyOwnedModel):
    class Category(models.TextChoices):
        CONSULTATION = "CONSULTATION", "Consultation"
        LABORATORY = "LABORATORY", "Laboratory"
        IMAGING = "IMAGING", "Imaging"
        PROCEDURE = "PROCEDURE", "Procedure"
        MEDICATION = "MEDICATION", "Medication"
        OTHER = "OTHER", "Other"

    code = models.CharField(max_length=40)
    name = models.CharField(max_length=180)
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.OTHER)
    description = models.TextField(blank=True)
    default_currency = models.CharField(max_length=3, choices=(("USD", "USD"), ("LRD", "LRD")), default="USD")
    standard_price = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(0)])
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("category", "name")
        constraints = [
            models.UniqueConstraint(fields=("company", "code"), name="uniq_hosp_service_code"),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class InsuranceTariff(CompanyOwnedModel):
    provider = models.ForeignKey(InsuranceProvider, on_delete=models.CASCADE, related_name="tariffs")
    plan = models.ForeignKey(InsurancePlan, on_delete=models.CASCADE, null=True, blank=True, related_name="tariffs")
    service = models.ForeignKey(HospitalService, on_delete=models.CASCADE, related_name="insurance_tariffs")
    currency = models.CharField(max_length=3, choices=(("USD", "USD"), ("LRD", "LRD")))
    negotiated_price = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    effective_from = models.DateField(default=timezone.localdate)
    effective_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("provider__name", "service__name", "-effective_from")
        indexes = [models.Index(fields=("company", "provider", "service", "currency", "is_active"), name="hosp_ins_tariff_idx")]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.provider_id and self.provider.company_id != self.company_id:
            raise ValidationError("Insurance provider must belong to this organization.")
        if self.plan_id and (self.plan.company_id != self.company_id or self.plan.provider_id != self.provider_id):
            raise ValidationError("Insurance plan must belong to the selected provider and organization.")
        if self.service_id and self.service.company_id != self.company_id:
            raise ValidationError("Service must belong to this organization.")
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValidationError("Tariff end date cannot be before its start date.")


class HospitalBill(CompanyOwnedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        ISSUED = "ISSUED", "Issued"
        VOIDED = "VOIDED", "Voided"

    bill_number = models.CharField(max_length=50)
    patient = models.ForeignKey(HospitalPatient, on_delete=models.PROTECT, related_name="bills")
    insurance_plan = models.ForeignKey(InsurancePlan, on_delete=models.PROTECT, null=True, blank=True, related_name="bills")
    invoice_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    currency = models.CharField(max_length=3, choices=(("USD", "USD"), ("LRD", "LRD")))
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    gross_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    patient_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    insurer_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    patient_invoice = models.ForeignKey("invoicing.Invoice", on_delete=models.PROTECT, null=True, blank=True, related_name="hospital_patient_bills")
    insurer_invoice = models.ForeignKey("invoicing.Invoice", on_delete=models.PROTECT, null=True, blank=True, related_name="hospital_insurer_bills")
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hospital_bills_created")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-invoice_date", "-id")
        constraints = [
            models.UniqueConstraint(fields=("company", "bill_number"), name="uniq_hosp_bill_number"),
        ]

    def __str__(self):
        return self.bill_number


class HospitalBillItem(models.Model):
    bill = models.ForeignKey(HospitalBill, on_delete=models.CASCADE, related_name="items")
    service = models.ForeignKey(HospitalService, on_delete=models.PROTECT)
    description = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("1.00"), validators=[MinValueValidator(Decimal("0.01"))])
    unit_price = models.DecimalField(max_digits=18, decimal_places=2, validators=[MinValueValidator(0)])
    coverage_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(0), MaxValueValidator(100)])
    gross_amount = models.DecimalField(max_digits=18, decimal_places=2)
    insurer_amount = models.DecimalField(max_digits=18, decimal_places=2)
    patient_amount = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        ordering = ("id",)


class InsuranceClaim(CompanyOwnedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"
        PARTIALLY_APPROVED = "PARTIALLY_APPROVED", "Partially approved"
        REJECTED = "REJECTED", "Rejected"
        PAID = "PAID", "Paid"

    bill = models.OneToOneField(HospitalBill, on_delete=models.PROTECT, related_name="claim")
    provider = models.ForeignKey(InsuranceProvider, on_delete=models.PROTECT, related_name="claims")
    insurer_invoice = models.ForeignKey("invoicing.Invoice", on_delete=models.PROTECT, related_name="hospital_claims")
    claim_number = models.CharField(max_length=60)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.DRAFT)
    claimed_amount = models.DecimalField(max_digits=18, decimal_places=2)
    approved_amount = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    decision_date = models.DateField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=("company", "claim_number"), name="uniq_hosp_claim_number"),
        ]

    def __str__(self):
        return self.claim_number
