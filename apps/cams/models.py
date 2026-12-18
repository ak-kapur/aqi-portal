from django.db import models

from apps.geo.models import Station


class CamsForecast(models.Model):
    """One hour of one CAMS forecast run at a station (Copernicus, via Open-Meteo).

    Runs are never overwritten: keeping every run lets us score later what
    CAMS said 24 h or 48 h ahead against what was measured. Concentrations are
    in CPCB units (µg/m³, CO in mg/m³). `time` is the UTC instant on the hour.
    """

    station = models.ForeignKey(Station, on_delete=models.CASCADE, related_name="cams")
    issued_at = models.DateTimeField(help_text="model run start (UTC)")
    time = models.DateTimeField()
    pm25 = models.FloatField(null=True)
    pm10 = models.FloatField(null=True)
    no2 = models.FloatField(null=True)
    o3 = models.FloatField(null=True)
    so2 = models.FloatField(null=True)
    co = models.FloatField(null=True)
    fetched_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["station", "issued_at", "time"], name="uniq_cams_station_run_time"
            )
        ]
        indexes = [models.Index(fields=["issued_at"]), models.Index(fields=["time"])]

    def __str__(self):
        return f"{self.station} run {self.issued_at:%Y-%m-%d %H}Z @ {self.time:%Y-%m-%d %H:%M}"
