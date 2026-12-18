"""Convert reported values to the units the CPCB AQI uses."""

# Pollutants that count towards the Indian AQI (NH3 and Pb are not reported in NCR)
AQI_PARAMETERS = ("pm25", "pm10", "no2", "so2", "co", "o3", "nh3")

UG = "µg/m³"


class UnsupportedUnits(ValueError):
    pass


def to_cpcb_units(parameter, value, units):
    """CPCB uses µg/m³ for everything except CO, which is in mg/m³.

    ppb/ppm would need temperature and pressure to convert; none of our sensors
    report them for AQI pollutants, so they are refused rather than guessed.
    """
    if units == UG:
        return value / 1000 if parameter == "co" else value
    if units == "mg/m³" and parameter == "co":
        return value
    raise UnsupportedUnits(f"{parameter} in {units}")
