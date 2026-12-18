from django.contrib import admin

from .models import StationAQI


@admin.register(StationAQI)
class StationAQIAdmin(admin.ModelAdmin):
    list_display = ("station", "period_start", "aqi", "category", "prominent")
    list_filter = ("category", "prominent")
    search_fields = ("station__name",)
    date_hierarchy = "period_start"
    raw_id_fields = ("station",)
    show_full_result_count = False
