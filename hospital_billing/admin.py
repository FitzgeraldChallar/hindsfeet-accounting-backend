from django.contrib import admin
from .models import (
    InsuranceProvider, InsurancePlan, HospitalPatient, HospitalService,
    InsuranceTariff, HospitalBill, HospitalBillItem, InsuranceClaim,
)


class HospitalBillItemInline(admin.TabularInline):
    model = HospitalBillItem
    extra = 0
    readonly_fields = ("gross_amount", "insurer_amount", "patient_amount")


@admin.register(HospitalBill)
class HospitalBillAdmin(admin.ModelAdmin):
    list_display = ("bill_number", "company", "patient", "currency", "gross_amount", "status", "invoice_date")
    list_filter = ("status", "currency", "invoice_date")
    search_fields = ("bill_number", "patient__customer__name", "patient__patient_number")
    inlines = (HospitalBillItemInline,)


admin.site.register(InsuranceProvider)
admin.site.register(InsurancePlan)
admin.site.register(HospitalPatient)
admin.site.register(HospitalService)
admin.site.register(InsuranceTariff)
admin.site.register(InsuranceClaim)
