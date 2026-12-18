from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.geo.models import Station


class Sensor(models.Model):
    """One instrument at a station, measuring one parameter (pm25, no2, ...)."""

    station = models.ForeignKey(Station, on_delete=models.CASCADE, related_name="sensors")
    provider_id = models.CharField(max_length=50, unique=True)  # OpenAQ sensor id
    parameter = models.CharField(max_length=40)  # OpenAQ name: pm25, pm10, no2, co, ...
    units = models.CharField(max_length=20)  # as reported, e.g. µg/m³

    class Meta:
        ordering = ["station", "parameter"]

    def __str__(self):
        return f"{self.station} / {self.parameter}"


class Measurement(models.Model):
    """Hourly average of one sensor, as reported by the provider (raw, not yet checked)."""

    sensor = models.ForeignKey(Sensor, on_delete=models.CASCADE, related_name="measurements")
    # start of the hour in UTC; OpenAQ hours run :30-:30 UTC = whole hours in IST
    period_start = models.DateTimeField()
    value = models.FloatField()  # CPCB units: µg/m³, except CO in mg/m³
    raw_value = models.FloatField()  # as reported
    raw_units = models.CharField(max_length=20)
    coverage = models.FloatField(null=True)  # % of expected readings present in the hour
    provider_flagged = models.BooleanField(default=False)  # provider marked it suspect
    fetched_at = models.DateTimeField()
    # our quality checks (apps.ground.quality); empty = usable for AQI
    flags = ArrayField(models.CharField(max_length=20), default=list, blank=True)

    class Meta:
        constraints = [
            # also the index for "this sensor over time" queries
            models.UniqueConstraint(
                fields=["sensor", "period_start"], name="uniq_measurement_per_sensor_hour"
            ),
        ]
        indexes = [models.Index(fields=["period_start"])]  # "all sensors at this hour"

    def __str__(self):
        return f"{self.sensor} @ {self.period_start:%Y-%m-%d %H:%M}Z = {self.value}"


class StationTrust(models.Model):
    """How far a station's recent data can be trusted (0-100), with the parts it is made of."""

    station = models.OneToOneField(Station, on_delete=models.CASCADE, related_name="trust")
    score = models.FloatField()
    completeness = models.FloatField()  # share of expected sensor-hours that arrived
    validity = models.FloatField()  # share of arrived readings with no flags
    agreement = models.FloatField(null=True)  # PM2.5 within 2x of nearby stations; None = n/a
    neighbours = models.PositiveSmallIntegerField()  # stations within the neighbour radius
    window_start = models.DateTimeField()
    computed_at = models.DateTimeField()

    def __str__(self):
        return f"{self.station}: {self.score:.0f}"
