from rest_framework import serializers
from invoicing.models import Customer
from .models import (
    HospitalPatient, InsuranceProvider, InsurancePlan, HospitalService,
    InsuranceTariff, HospitalBill, HospitalBillItem, InsuranceClaim,
)
from decimal import Decimal


class PatientSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="customer.name")
    email = serializers.EmailField(source="customer.email", required=False, allow_blank=True)
    phone = serializers.CharField(source="customer.phone", required=False, allow_blank=True)
    customer_address = serializers.CharField(source="customer.address", required=False, allow_blank=True)

    class Meta:
        model = HospitalPatient
        fields = (
            "id", "company", "patient_number", "name", "email", "phone",
            "customer_address", "date_of_birth", "sex", "address",
            "emergency_contact", "insurance_plan", "policy_number",
            "member_number", "policy_expiry", "is_active", "created_at",
        )
        read_only_fields = ("id", "created_at")

    def create(self, validated_data):
        customer_data = validated_data.pop("customer")
        customer = Customer.objects.create(company=validated_data["company"], **customer_data)
        return HospitalPatient.objects.create(customer=customer, **validated_data)

    def update(self, instance, validated_data):
        customer_data = validated_data.pop("customer", {})
        for field, value in customer_data.items():
            setattr(instance.customer, field, value)
        if customer_data:
            instance.customer.save()
        return super().update(instance, validated_data)

    def validate(self, attrs):
        company = attrs.get("company", getattr(self.instance, "company", None))
        plan = attrs.get("insurance_plan", getattr(self.instance, "insurance_plan", None))
        if plan and company and plan.company_id != company.id:
            raise serializers.ValidationError({"insurance_plan": "Insurance plan belongs to another organization."})
        return attrs


class ProviderSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.name", read_only=True)

    class Meta:
        model = InsuranceProvider
        fields = ("id", "company", "name", "customer", "customer_name", "claims_email", "claims_phone", "contract_reference", "notes", "is_active", "created_at")
        read_only_fields = ("id", "customer", "customer_name", "created_at")

    def create(self, validated_data):
        customer = Customer.objects.create(
            company=validated_data["company"],
            name=validated_data["name"],
            email=validated_data.get("claims_email", ""),
            phone=validated_data.get("claims_phone", ""),
        )
        return InsuranceProvider.objects.create(customer=customer, **validated_data)


class InsurancePlanSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="provider.name", read_only=True)

    class Meta:
        model = InsurancePlan
        fields = ("id", "company", "provider", "provider_name", "name", "policy_type", "default_coverage_percent", "requires_preauthorization", "is_active", "created_at")
        read_only_fields = ("id", "provider_name", "created_at")

    def validate_provider(self, provider):
        company = self.initial_data.get("company")
        if company and str(provider.company_id) != str(company):
            raise serializers.ValidationError("Provider belongs to another organization.")
        return provider


class HospitalServiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = HospitalService
        fields = ("id", "company", "code", "name", "category", "description", "default_currency", "standard_price", "is_active", "created_at")
        read_only_fields = ("id", "created_at")


class TariffSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(source="provider.name", read_only=True)
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    service_name = serializers.CharField(source="service.name", read_only=True)

    class Meta:
        model = InsuranceTariff
        fields = ("id", "company", "provider", "provider_name", "plan", "plan_name", "service", "service_name", "currency", "negotiated_price", "effective_from", "effective_to", "is_active")
        read_only_fields = ("id", "provider_name", "plan_name", "service_name")

    def validate(self, attrs):
        company = attrs.get("company", getattr(self.instance, "company", None))
        provider = attrs.get("provider", getattr(self.instance, "provider", None))
        plan = attrs.get("plan", getattr(self.instance, "plan", None))
        service = attrs.get("service", getattr(self.instance, "service", None))
        if provider and company and provider.company_id != company.id:
            raise serializers.ValidationError({"provider": "Provider belongs to another organization."})
        if plan and (plan.company_id != company.id or plan.provider_id != provider.id):
            raise serializers.ValidationError({"plan": "Plan must belong to the selected provider and organization."})
        if service and company and service.company_id != company.id:
            raise serializers.ValidationError({"service": "Service belongs to another organization."})
        effective_from = attrs.get("effective_from", getattr(self.instance, "effective_from", None))
        effective_to = attrs.get("effective_to", getattr(self.instance, "effective_to", None))
        if effective_from and effective_to and effective_to < effective_from:
            raise serializers.ValidationError({"effective_to": "Tariff end date cannot be before its start date."})
        return attrs


class BillItemInputSerializer(serializers.Serializer):
    service = serializers.PrimaryKeyRelatedField(queryset=HospitalService.objects.all())
    quantity = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0, required=False)
    coverage_percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False)


class HospitalBillCreateSerializer(serializers.Serializer):
    company = serializers.IntegerField()
    bill_number = serializers.CharField(max_length=50)
    patient = serializers.PrimaryKeyRelatedField(queryset=HospitalPatient.objects.select_related("company", "insurance_plan__provider", "customer"))
    invoice_date = serializers.DateField()
    due_date = serializers.DateField()
    currency = serializers.ChoiceField(choices=("USD", "LRD"))
    insurance_plan = serializers.PrimaryKeyRelatedField(queryset=InsurancePlan.objects.select_related("provider", "provider__customer"), required=False, allow_null=True)
    items = BillItemInputSerializer(many=True, allow_empty=False)
    notes = serializers.CharField(required=False, allow_blank=True)

    def validate(self, attrs):
        company_id = attrs["company"]
        if attrs["patient"].company_id != company_id:
            raise serializers.ValidationError({"patient": "Patient belongs to another organization."})
        plan = attrs["insurance_plan"]
        if plan.company_id != company_id:
            raise serializers.ValidationError({"insurance_plan": "Insurance plan belongs to another organization."})
        if attrs["due_date"] < attrs["invoice_date"]:
            raise serializers.ValidationError({"due_date": "Due date cannot be before invoice date."})
        for item in attrs["items"]:
            if item["service"].company_id != company_id:
                raise serializers.ValidationError({"items": "A selected service belongs to another organization."})
        return attrs


class BillItemSerializer(serializers.ModelSerializer):
    service_name = serializers.CharField(source="service.name", read_only=True)

    class Meta:
        model = HospitalBillItem
        fields = ("id", "service", "service_name", "description", "quantity", "unit_price", "coverage_percent", "gross_amount", "insurer_amount", "patient_amount")


class HospitalBillSerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source="patient.customer.name", read_only=True)
    insurer_name = serializers.CharField(source="insurance_plan.provider.name", read_only=True)
    items = BillItemSerializer(many=True, read_only=True)
    patient_invoice_number = serializers.CharField(source="patient_invoice.invoice_number", read_only=True, allow_null=True)
    insurer_invoice_number = serializers.CharField(source="insurer_invoice.invoice_number", read_only=True, allow_null=True)

    class Meta:
        model = HospitalBill
        fields = ("id", "company", "bill_number", "patient", "patient_name", "insurance_plan", "insurer_name", "invoice_date", "due_date", "currency", "status", "gross_amount", "patient_amount", "insurer_amount", "patient_invoice", "patient_invoice_number", "insurer_invoice", "insurer_invoice_number", "items", "notes", "created_at")
        read_only_fields = fields


class ClaimSerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source="bill.patient.customer.name", read_only=True)
    provider_name = serializers.CharField(source="provider.name", read_only=True)
    invoice_number = serializers.CharField(source="insurer_invoice.invoice_number", read_only=True)
    outstanding_balance = serializers.DecimalField(source="insurer_invoice.balance_due", max_digits=18, decimal_places=2, read_only=True)
    currency = serializers.CharField(source="bill.currency", read_only=True)

    class Meta:
        model = InsuranceClaim
        fields = ("id", "company", "bill", "provider", "provider_name", "patient_name", "insurer_invoice", "invoice_number", "claim_number", "status", "claimed_amount", "approved_amount", "outstanding_balance", "currency", "submitted_at", "decision_date", "rejection_reason", "notes", "created_at")
        read_only_fields = ("id", "company", "bill", "provider", "patient_name", "insurer_invoice", "invoice_number", "claim_number", "claimed_amount", "outstanding_balance", "submitted_at", "created_at")
