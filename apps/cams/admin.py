from django.contrib import admin

from .models import CamsForecast


@admin.register(CamsForecast)
class CamsForecastAdmin(admin.ModelAdmin):
    list_display = ("station", "issued_at", "time", "pm25", "pm10", "no2", "o3", "co")
    list_filter = ("issued_at",)
    search_fields = ("station__name",)
    date_hierarchy = "time"
    raw_id_fields = ("station",)
    show_full_result_count = False
