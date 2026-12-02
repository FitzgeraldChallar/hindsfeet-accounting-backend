from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.models import CompanyMembership
from invoicing.models import CustomerPayment, Invoice
from invoicing.services import InvoicingService
from banking.models import BankAccount

from .models import (
    HospitalPatient, InsuranceProvider, InsurancePlan, HospitalService,
    InsuranceTariff, HospitalBill, InsuranceClaim,
)
from .permissions import HospitalBillingAccess
from .serializers import (
    PatientSerializer, ProviderSerializer, InsurancePlanSerializer,
    HospitalServiceSerializer, TariffSerializer, HospitalBillCreateSerializer,
    HospitalBillSerializer, ClaimSerializer,
)
from .services import HospitalBillingService


class CompanyScopedListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated, HospitalBillingAccess]
    company_field = "company"

    def get_company_id(self):
        return self.request.query_params.get("company") or self.request.data.get("company")

    def perform_create(self, serializer):
        company = self.request.hospital_company
        submitted_company = serializer.validated_data.get("company")
        if submitted_company and submitted_company.id != company.id:
            raise PermissionDenied("The selected organization does not match the authorized organization.")
        serializer.save(company=company)


class PatientListCreateView(CompanyScopedListCreateView):
    serializer_class = PatientSerializer

    def get_queryset(self):
        return HospitalPatient.objects.select_related("company", "customer", "insurance_plan").filter(company_id=self.get_company_id())


class ProviderListCreateView(CompanyScopedListCreateView):
    serializer_class = ProviderSerializer

    def get_queryset(self):
        return InsuranceProvider.objects.select_related("company", "customer").filter(company_id=self.get_company_id())


class InsurancePlanListCreateView(CompanyScopedListCreateView):
    serializer_class = InsurancePlanSerializer

    def get_queryset(self):
        return InsurancePlan.objects.select_related("provider").filter(company_id=self.get_company_id())


class HospitalServiceListCreateView(CompanyScopedListCreateView):
    serializer_class = HospitalServiceSerializer

    def get_queryset(self):
        return HospitalService.objects.filter(company_id=self.get_company_id())


class TariffListCreateView(CompanyScopedListCreateView):
    serializer_class = TariffSerializer

    def get_queryset(self):
        qs = InsuranceTariff.objects.select_related("provider", "plan", "service").filter(company_id=self.get_company_id())
        currency = self.request.query_params.get("currency")
        if currency:
            qs = qs.filter(currency=currency.upper())
        return qs


class BillListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated, HospitalBillingAccess]
    serializer_class = HospitalBillSerializer

    def get_queryset(self):
        company_id = self.request.query_params.get("company")
        currency = self.request.query_params.get("currency")
        qs = HospitalBill.objects.select_related(
            "patient__customer", "insurance_plan__provider",
            "patient_invoice", "insurer_invoice",
        ).prefetch_related("items__service").filter(company_id=company_id)
        if currency:
            qs = qs.filter(currency=currency.upper())
        return qs

    def create(self, request, *args, **kwargs):
        serializer = HospitalBillCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = request.hospital_company
        data = serializer.validated_data
        if data["company"] != company.id:
            raise PermissionDenied("The selected organization does not match the authorized organization.")
        try:
            bill = HospitalBillingService.create_bill(
                company=company,
                patient=data["patient"],
                insurance_plan=data.get("insurance_plan"),
                bill_number=data["bill_number"],
                invoice_date=data["invoice_date"],
                due_date=data["due_date"],
                currency=data["currency"],
                items=data["items"],
                created_by=request.user,
                notes=data.get("notes", ""),
            )
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)})
        return Response(HospitalBillSerializer(bill).data, status=status.HTTP_201_CREATED)


class ClaimListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated, HospitalBillingAccess]
    serializer_class = ClaimSerializer

    def get_queryset(self):
        qs = InsuranceClaim.objects.select_related(
            "bill__patient__customer", "provider", "insurer_invoice"
        ).filter(company_id=self.request.query_params.get("company"))
        status_filter = self.request.query_params.get("status")
        currency = self.request.query_params.get("currency")
        if status_filter:
            qs = qs.filter(status=status_filter.upper())
        if currency:
            qs = qs.filter(bill__currency=currency.upper())
        return qs


class ClaimDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated, HospitalBillingAccess]

    def patch(self, request, pk):
        claim = get_object_or_404(
            InsuranceClaim.objects.select_related("insurer_invoice", "company"),
            pk=pk, company=request.hospital_company,
        )
        decision_date_value = request.data.get("decision_date")
        decision_date = parse_date(decision_date_value) if decision_date_value else None
        if decision_date_value and decision_date is None:
            raise ValidationError({"decision_date": "Enter a valid date."})
        try:
            claim = HospitalBillingService.update_claim(
                claim=claim,
                status=request.data.get("status", claim.status),
                approved_amount=request.data.get("approved_amount"),
                decision_date=decision_date,
                rejection_reason=request.data.get("rejection_reason", ""),
                notes=request.data.get("notes", claim.notes),
            )
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)})
        return Response(ClaimSerializer(claim).data)


class ClaimPaymentView(APIView):
    permission_classes = [permissions.IsAuthenticated, HospitalBillingAccess]

    def post(self, request, pk):
        claim = get_object_or_404(
            InsuranceClaim.objects.select_related(
                "company", "insurer_invoice__company", "insurer_invoice__customer"
            ),
            pk=pk, company=request.hospital_company,
        )
        invoice = claim.insurer_invoice
        bank_account = None
        bank_account_id = request.data.get("bank_account")
        if bank_account_id:
            bank_account = get_object_or_404(
                BankAccount, pk=bank_account_id, company=claim.company, is_active=True
            )
        payment_date_value = request.data.get("payment_date")
        payment_date = parse_date(payment_date_value) if payment_date_value else None
        if payment_date is None:
            raise ValidationError({"payment_date": "A valid payment date is required."})
        try:
            payment = InvoicingService.record_customer_payment(
                invoice=invoice,
                amount=request.data.get("amount"),
                payment_date=payment_date,
                payment_method=request.data.get("payment_method", CustomerPayment.PaymentMethod.BANK),
                created_by=request.user,
                reference=request.data.get("reference", ""),
                notes=request.data.get("notes", ""),
                payment_currency=request.data.get("currency", invoice.currency),
                exchange_rate=request.data.get("exchange_rate"),
                bank_account=bank_account,
            )
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise ValidationError({"detail": str(exc)})
        if invoice.balance_due == 0:
            claim.status = InsuranceClaim.Status.PAID
        elif claim.status not in {InsuranceClaim.Status.REJECTED, InsuranceClaim.Status.PARTIALLY_APPROVED}:
            claim.status = InsuranceClaim.Status.APPROVED
        claim.save(update_fields=["status"])
        return Response({
            "payment_id": payment.id,
            "invoice_id": invoice.id,
            "invoice_balance_due": str(invoice.balance_due),
            "claim": ClaimSerializer(claim).data,
        }, status=status.HTTP_201_CREATED)
