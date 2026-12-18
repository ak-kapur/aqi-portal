from django.db import models

from apps.geo.models import Station


class StationAQI(models.Model):
    """CPCB AQI of one station at one hour (24h / 8h averages ending at that hour)."""

    station = models.ForeignKey(Station, on_delete=models.CASCADE, related_name="aqi")
    # start of the last hour included, UTC (same hour keys as Measurement)
    period_start = models.DateTimeField()
    aqi = models.FloatField()
    category = models.CharField(max_length=20)
    prominent = models.CharField(max_length=10)  # pollutant with the highest sub-index
    sub_indices = models.JSONField()  # {"pm25": 312.4, ...}
    concentrations = models.JSONField()  # averaged values the sub-indices came from
    computed_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["station", "period_start"], name="uniq_station_aqi_per_hour"
            ),
        ]
        indexes = [models.Index(fields=["period_start"])]

    def __str__(self):
        return f"{self.station} @ {self.period_start:%Y-%m-%d %H:%M}Z AQI {self.aqi:.0f}"
