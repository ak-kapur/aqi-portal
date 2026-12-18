from django.contrib.gis.db import models

# All geometry is stored in WGS84 lon/lat (EPSG:4326), the system GPS and GeoJSON use.
# For distances in metres, transform to UTM zone 43N (EPSG:32643), which covers Delhi.
WGS84 = 4326


class Region(models.Model):
    """A city area we cover (e.g. Delhi-NCR). Areas and stations belong to a region."""

    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    # IANA name; data is stored in UTC, this is only for display
    timezone = models.CharField(max_length=50, default="Asia/Kolkata")
    # box to search for stations in; may be wider than our boundary areas
    bbox = models.PolygonField(srid=WGS84, null=True, blank=True)

    def __str__(self):
        return self.name


class Area(models.Model):
    """One boundary: an MCD ward, NDMC, the cantonment, later an NCR district."""

    class Kind(models.TextChoices):
        MCD_WARD = "mcd_ward", "MCD ward"
        NDMC = "ndmc", "NDMC"
        CANTONMENT = "cantonment", "Cantonment"
        DISTRICT = "district", "District"

    region = models.ForeignKey(Region, on_delete=models.PROTECT, related_name="areas")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # stable id within the region (e.g. MCD-056); re-imports match on it
    code = models.CharField(max_length=30)
    number = models.PositiveSmallIntegerField(null=True, blank=True)
    name = models.CharField(max_length=100)
    zone = models.CharField(max_length=100, blank=True)
    assembly_no = models.PositiveSmallIntegerField(null=True, blank=True)
    assembly_name = models.CharField(max_length=100, blank=True)
    population = models.PositiveIntegerField(null=True, blank=True)
    # always multi: some wards have more than one piece
    geom = models.MultiPolygonField(srid=WGS84)
    source = models.CharField(max_length=200)
    licence = models.CharField(max_length=50)

    class Meta:
        ordering = ["region", "kind", "number", "code"]
        constraints = [
            models.UniqueConstraint(fields=["region", "code"], name="uniq_area_code_per_region"),
        ]

    def __str__(self):
        return f"{self.code} {self.name}"


class Station(models.Model):
    """A ground monitoring station as listed by a data provider (OpenAQ for now)."""

    class Provider(models.TextChoices):
        OPENAQ = "openaq", "OpenAQ"

    provider = models.CharField(max_length=20, choices=Provider.choices)
    provider_id = models.CharField(max_length=50)  # the provider's own id
    name = models.CharField(max_length=200)
    operator = models.CharField(max_length=100, blank=True)  # CPCB, DPCC, ...
    region = models.ForeignKey(Region, on_delete=models.PROTECT, related_name="stations")
    location = models.PointField(srid=WGS84)
    # area that contains the station; empty if outside all known areas
    area = models.ForeignKey(
        Area, on_delete=models.SET_NULL, null=True, blank=True, related_name="stations"
    )
    is_active = models.BooleanField(default=True)
    # latest reading the provider has for this station (from its station list)
    last_reading_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["region", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "provider_id"], name="uniq_station_per_provider"
            ),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, update_fields=None, **kwargs):
        # area is derived from location: refresh it whenever location or region is saved
        if update_fields is None or {"location", "region"} & set(update_fields):
            self.area = self.find_area()
            if update_fields is not None:
                update_fields = {*update_fields, "area"}
        super().save(*args, update_fields=update_fields, **kwargs)

    def find_area(self):
        """Area containing the station, or None.

        intersects (not contains) so a point exactly on a border still matches;
        on a shared border the lowest code wins, so the result is stable.
        """
        return (
            Area.objects.filter(region_id=self.region_id, geom__intersects=self.location)
            .order_by("code")
            .first()
        )


def link_stations_to_areas(region) -> int:
    """Recompute area for every station in the region in one UPDATE. Returns rows updated."""
    containing = Area.objects.filter(
        region=region, geom__intersects=models.OuterRef("location")
    ).order_by("code")
    return Station.objects.filter(region=region).update(
        area=models.Subquery(containing.values("id")[:1])
    )
