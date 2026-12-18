from django.contrib import admin

from .models import WeatherHour


@admin.register(WeatherHour)
class WeatherHourAdmin(admin.ModelAdmin):
    list_display = (
        "station",
        "time",
        "temperature",
        "humidity",
        "wind_speed",
        "boundary_layer_height",
        "fetched_at",
    )
    search_fields = ("station__name",)
    date_hierarchy = "time"
    raw_id_fields = ("station",)
    show_full_result_count = False
