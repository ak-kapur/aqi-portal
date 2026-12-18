"""Indian National AQI (CPCB, 2014): sub-indices, averaging rules, overall AQI.

Pure functions, no database: easy to test against the CPCB tables.

Rules used:
- PM2.5, PM10, NO2, SO2, NH3: 24-hour average, needs >= 16 hourly values.
- CO, O3: highest 8-hour rolling average in the last 24 hours; an 8-hour window
  counts if it has >= 6 hourly values (our rule; CPCB does not publish one).
- AQI needs >= 3 pollutants with a sub-index, one of them PM2.5 or PM10.
- AQI = highest sub-index; that pollutant is the "prominent pollutant".
- Units: µg/m³, except CO in mg/m³.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import fmean

HOUR = timedelta(hours=1)

# (concentration upper bound, AQI at that bound) per band; bands start where the
# previous one ends, from (0, 0). The CPCB "Severe" band (401-500) has no upper
# concentration, so it is extended at the slope of the band below and capped at 500.
_BANDS = {
    "pm25": [(30, 50), (60, 100), (90, 200), (120, 300), (250, 400), (380, 500)],
    "pm10": [(50, 50), (100, 100), (250, 200), (350, 300), (430, 400), (510, 500)],
    "no2": [(40, 50), (80, 100), (180, 200), (280, 300), (400, 400), (520, 500)],
    "so2": [(40, 50), (80, 100), (380, 200), (800, 300), (1600, 400), (2400, 500)],
    "nh3": [(200, 50), (400, 100), (800, 200), (1200, 300), (1800, 400), (2400, 500)],
    "co": [(1, 50), (2, 100), (10, 200), (17, 300), (34, 400), (51, 500)],
    "o3": [(50, 50), (100, 100), (168, 200), (208, 300), (748, 400), (1287, 500)],
}
AVERAGING_HOURS = {"pm25": 24, "pm10": 24, "no2": 24, "so2": 24, "nh3": 24, "co": 8, "o3": 8}
MIN_HOURS = {24: 16, 8: 6}
MIN_POLLUTANTS = 3
MAX_AQI = 500

CATEGORIES = [
    (50, "Good"),
    (100, "Satisfactory"),
    (200, "Moderate"),
    (300, "Poor"),
    (400, "Very Poor"),
    (MAX_AQI, "Severe"),
]


def sub_index(pollutant, concentration):
    """Linear interpolation inside the CPCB band that holds the concentration."""
    if concentration < 0:
        raise ValueError(f"negative concentration for {pollutant}")
    c_lo, i_lo = 0.0, 0.0
    for c_hi, i_hi in _BANDS[pollutant]:
        if concentration <= c_hi:
            return i_lo + (i_hi - i_lo) * (concentration - c_lo) / (c_hi - c_lo)
        c_lo, i_lo = c_hi, i_hi
    return float(MAX_AQI)


def category(aqi):
    for upper, name in CATEGORIES:
        if aqi <= upper:
            return name
    return CATEGORIES[-1][1]


def _window(series, end, hours):
    """Values of the `hours` hourly slots ending at `end` (inclusive)."""
    return [series[t] for t in (end - k * HOUR for k in range(hours)) if t in series]


def concentration_for_aqi(pollutant, series, end):
    """The averaged concentration CPCB uses for this pollutant at hour `end`, or None.

    series: {hour_start: value} for one pollutant at one station.
    """
    hours = AVERAGING_HOURS[pollutant]
    if hours == 24:
        values = _window(series, end, 24)
        return fmean(values) if len(values) >= MIN_HOURS[24] else None
    # 8-hour pollutants: best (highest) valid 8-hour average over the last 24 hours
    best = None
    for k in range(24 - 8 + 1):
        values = _window(series, end - k * HOUR, 8)
        if len(values) >= MIN_HOURS[8]:
            avg = fmean(values)
            best = avg if best is None else max(best, avg)
    return best


@dataclass(frozen=True)
class AQIResult:
    aqi: float
    category: str
    prominent: str
    sub_indices: dict  # pollutant -> sub-index
    concentrations: dict  # pollutant -> averaged concentration used


def station_aqi(series_by_pollutant, end: datetime) -> AQIResult | None:
    """AQI for one station at hour `end`, or None if the data is not enough.

    series_by_pollutant: {"pm25": {hour_start: value, ...}, "co": {...}, ...}
    """
    concentrations, subs = {}, {}
    for pollutant, series in series_by_pollutant.items():
        if pollutant not in _BANDS:
            continue
        c = concentration_for_aqi(pollutant, series, end)
        if c is not None:
            concentrations[pollutant] = c
            subs[pollutant] = sub_index(pollutant, c)

    if len(subs) < MIN_POLLUTANTS or not ({"pm25", "pm10"} & subs.keys()):
        return None
    prominent = max(subs, key=subs.get)
    aqi = subs[prominent]
    return AQIResult(aqi, category(aqi), prominent, subs, concentrations)
