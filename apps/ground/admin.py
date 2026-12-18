from django.contrib import admin

from .models import Measurement, Sensor


@admin.register(Sensor)
class SensorAdmin(admin.ModelAdmin):
    list_display = ("station", "parameter", "units", "provider_id")
    list_filter = ("parameter",)
    search_fields = ("station__name", "provider_id")


@admin.register(Measurement)
class MeasurementAdmin(admin.ModelAdmin):
    list_display = ("sensor", "period_start", "value", "raw_value", "raw_units", "coverage")
    list_filter = ("sensor__parameter",)
    search_fields = ("sensor__station__name",)
    date_hierarchy = "period_start"
    raw_id_fields = ("sensor",)  # no dropdown of hundreds of sensors
    show_full_result_count = False  # skip COUNT(*) on a big table
