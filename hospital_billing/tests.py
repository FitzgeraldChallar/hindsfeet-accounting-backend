from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory, force_authenticate
from types import SimpleNamespace

from companies.models import Company, CompanyMembership
from subscriptions.models import Feature, Plan, PlanFeature, Subscription
from .permissions import HospitalBillingAccess


class HospitalBillingAccessTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            username="hospital-owner",
            password="StrongHospitalPassword123!",
        )
        self.company = Company.objects.create(
            name="Sample Hospital",
            business_type=Company.BusinessType.HOSPITAL,
            created_by=self.user,
        )
        CompanyMembership.objects.create(
            user=self.user, company=self.company,
            role=CompanyMembership.Role.OWNER,
        )
        self.plan = Plan.objects.get(code="CUSTOM")
        feature = Feature.objects.get(key="hospital_billing")
        PlanFeature.objects.update_or_create(
            plan=self.plan, feature=feature, defaults={"enabled": True}
        )
        self.subscription = Subscription.objects.get(company=self.company)
        self.subscription.plan = self.plan
        self.subscription.status = Subscription.Status.ACTIVE
        self.subscription.starts_at = timezone.now() - timedelta(days=1)
        self.subscription.ends_at = timezone.now() + timedelta(days=30)
        self.subscription.save()
        self.factory = APIRequestFactory()
        self.permission = HospitalBillingAccess()
        self.view = SimpleNamespace(kwargs={})

    def request(self, path="/api/hospital-billing/patients/"):
        raw = self.factory.get(path, {"company": self.company.pk})
        force_authenticate(raw, user=self.user)
        return Request(raw)

    def test_hospital_on_active_custom_plan_is_allowed(self):
        request = self.request()
        self.assertTrue(self.permission.has_permission(request, self.view))
        self.assertEqual(request.hospital_company, self.company)

    def test_non_hospital_is_denied_even_with_custom_plan(self):
        self.company.business_type = Company.BusinessType.HEALTHCARE
        self.company.save(update_fields=["business_type"])
        with self.assertRaises(PermissionDenied):
            self.permission.has_permission(self.request(), self.view)

    def test_hospital_on_non_custom_plan_is_denied(self):
        self.subscription.plan = Plan.objects.get(code="ESSENTIAL")
        self.subscription.save(update_fields=["plan"])
        with self.assertRaises(PermissionDenied):
            self.permission.has_permission(self.request(), self.view)

    def test_inactive_subscription_is_denied(self):
        self.subscription.status = Subscription.Status.SUSPENDED
        self.subscription.save(update_fields=["status"])
        with self.assertRaises(PermissionDenied):
            self.permission.has_permission(self.request(), self.view)
