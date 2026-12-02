from django.urls import path
from .views import (
    PatientListCreateView, ProviderListCreateView, InsurancePlanListCreateView,
    HospitalServiceListCreateView, TariffListCreateView, BillListCreateView,
    ClaimListView, ClaimDetailView, ClaimPaymentView,
)

urlpatterns = [
    path("patients/", PatientListCreateView.as_view(), name="hospital-patients"),
    path("insurers/", ProviderListCreateView.as_view(), name="hospital-insurers"),
    path("plans/", InsurancePlanListCreateView.as_view(), name="hospital-insurance-plans"),
    path("services/", HospitalServiceListCreateView.as_view(), name="hospital-services"),
    path("tariffs/", TariffListCreateView.as_view(), name="hospital-tariffs"),
    path("bills/", BillListCreateView.as_view(), name="hospital-bills"),
    path("claims/", ClaimListView.as_view(), name="hospital-claims"),
    path("claims/<int:pk>/", ClaimDetailView.as_view(), name="hospital-claim-detail"),
    path("claims/<int:pk>/payments/", ClaimPaymentView.as_view(), name="hospital-claim-payment"),
]
