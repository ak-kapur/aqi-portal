from django.contrib import admin
from django.contrib.gis.admin import GISModelAdmin

from .models import Area, Region, Station


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ("slug", "name", "timezone")


# GISModelAdmin shows geometry fields on an OpenStreetMap map
@admin.register(Area)
class AreaAdmin(GISModelAdmin):
    list_display = ("code", "name", "kind", "zone", "region")
    list_filter = ("region", "kind", "zone")
    search_fields = ("code", "name", "assembly_name")


@admin.register(Station)
class StationAdmin(GISModelAdmin):
    list_display = (
        "name",
        "provider",
        "provider_id",
        "operator",
        "area",
        "is_active",
        "last_reading_at",
    )
    list_filter = ("region", "provider", "operator", "is_active")
    search_fields = ("name", "provider_id")
    readonly_fields = ("area",)  # derived from location on save
