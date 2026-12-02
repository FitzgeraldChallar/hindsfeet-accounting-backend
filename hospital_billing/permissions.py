from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from companies.models import Company, CompanyMembership
from subscriptions.models import Subscription


class HospitalBillingAccess(BasePermission):
    message = (
        "Hospital Billing is available only to active Hospital organizations "
        "on the Custom plan."
    )

    def has_permission(self, request, view):
        company_id = (
            request.query_params.get("company")
            or request.data.get("company")
            or getattr(view, "kwargs", {}).get("company_id")
        )

        # Claim detail and payment actions are scoped by the claim's own
        # company. These requests do not need to repeat the company ID in
        # the PATCH/POST body because the claim ID identifies the record.
        company = None
        claim_id = getattr(view, "kwargs", {}).get("pk")
        if not company_id and claim_id and "claims" in request.path:
            from .models import InsuranceClaim

            claim = InsuranceClaim.objects.select_related("company").filter(
                pk=claim_id
            ).first()
            company = claim.company if claim else None

        if company is None and company_id:
            company = Company.objects.filter(pk=company_id).first()

        if not company:
            if not company_id and not (claim_id and "claims" in request.path):
                raise PermissionDenied("A company is required.")
            raise PermissionDenied("The selected organization was not found.")

        if not CompanyMembership.objects.filter(
            user=request.user, company=company, is_active=True
        ).exists():
            raise PermissionDenied("You do not have access to this organization.")

        if company.business_type != Company.BusinessType.HOSPITAL:
            raise PermissionDenied(self.message)

        subscription = Subscription.objects.select_related("plan").filter(
            company=company
        ).first()
        if (
            not subscription
            or not subscription.is_currently_active
            or subscription.plan.code != "CUSTOM"
            or not subscription.has_feature("hospital_billing")
        ):
            raise PermissionDenied(self.message)

        request.hospital_company = company
        return True
