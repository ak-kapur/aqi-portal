from django.db import models

from apps.geo.models import Station


class WeatherHour(models.Model):
    """Hourly weather at a station, from Open-Meteo.

    `time` is the UTC instant the value is valid for (on the hour). Past hours
    are model analysis; future hours are forecast and get overwritten each
    run, so `fetched_at` says how fresh a row is. Any value may be missing.
    """

    station = models.ForeignKey(Station, on_delete=models.CASCADE, related_name="weather")
    time = models.DateTimeField()
    temperature = models.FloatField(null=True, help_text="°C at 2 m")
    humidity = models.FloatField(null=True, help_text="% relative humidity at 2 m")
    wind_speed = models.FloatField(null=True, help_text="m/s at 10 m")
    wind_direction = models.FloatField(null=True, help_text="degrees, direction wind comes from")
    precipitation = models.FloatField(null=True, help_text="mm in the preceding hour")
    pressure = models.FloatField(null=True, help_text="hPa at the surface")
    boundary_layer_height = models.FloatField(null=True, help_text="m; low = pollution trapped")
    fetched_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["station", "time"], name="uniq_weather_station_time")
        ]
        indexes = [models.Index(fields=["time"])]

    def __str__(self):
        return f"{self.station} @ {self.time:%Y-%m-%d %H:%M}"
