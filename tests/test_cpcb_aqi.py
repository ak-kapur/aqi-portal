from datetime import UTC, datetime, timedelta

import pytest

from apps.aqi.cpcb import category, concentration_for_aqi, station_aqi, sub_index

END = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)  # hour 15:00-16:00 IST


def hourly(values, end=END):
    """{hour_start: value}, the last value at `end`, earlier ones going back hourly."""
    return {end - timedelta(hours=k): v for k, v in enumerate(reversed(values))}


@pytest.mark.parametrize(
    "pollutant, conc, expected",
    [
        # band edges from the CPCB table
        ("pm25", 0, 0),
        ("pm25", 30, 50),
        ("pm25", 60, 100),
        ("pm25", 90, 200),
        ("pm25", 120, 300),
        ("pm25", 250, 400),
        ("pm10", 100, 100),
        ("pm10", 250, 200),
        ("pm10", 430, 400),
        ("no2", 180, 200),
        ("so2", 380, 200),
        ("co", 2, 100),
        ("co", 10, 200),
        ("o3", 168, 200),
        ("nh3", 800, 200),
        # inside a band: linear
        ("pm25", 45, 75),  # half way 30..60 -> 50..100
        ("pm25", 105, 250),  # half way 90..120 -> 200..300
        ("pm10", 175, 150),  # half way 100..250 -> 100..200
        ("co", 6, 150),  # half way 2..10 -> 100..200
        # severe band extended at the same slope, capped at 500
        ("pm25", 315, 450),
        ("pm25", 380, 500),
        ("pm25", 900, 500),
    ],
)
def test_sub_index_matches_cpcb_bands(pollutant, conc, expected):
    assert sub_index(pollutant, conc) == pytest.approx(expected)


def test_negative_concentration_is_rejected():
    with pytest.raises(ValueError):
        sub_index("pm25", -1)


@pytest.mark.parametrize(
    "aqi, name",
    [(0, "Good"), (50, "Good"), (51, "Satisfactory"), (150, "Moderate"), (301, "Very Poor")],
)
def test_category(aqi, name):
    assert category(aqi) == name


def test_24h_average_needs_16_hours():
    assert concentration_for_aqi("pm25", hourly([100] * 16), END) == 100
    assert concentration_for_aqi("pm25", hourly([100] * 15), END) is None


def test_24h_average_ignores_older_hours():
    series = hourly([999] * 5 + [100] * 24)  # 5 old spikes outside the window
    assert concentration_for_aqi("pm10", series, END) == 100


def test_8h_pollutants_use_highest_8h_average_in_24h():
    # 16 h at 1 mg/m³, then 8 h at 3 mg/m³ ending at END
    series = hourly([1.0] * 16 + [3.0] * 8)
    assert concentration_for_aqi("co", series, END) == 3.0
    # peak 8 hours earlier in the day still counts
    series = hourly([1.0] * 4 + [3.0] * 8 + [1.0] * 12)
    assert concentration_for_aqi("co", series, END) == 3.0


def test_station_aqi_takes_highest_sub_index():
    result = station_aqi(
        {
            "pm25": hourly([105] * 24),  # 250
            "pm10": hourly([175] * 24),  # 150
            "no2": hourly([40] * 24),  # 50
            "temperature": hourly([12] * 24),  # not a pollutant: ignored
        },
        END,
    )
    assert result.aqi == pytest.approx(250)
    assert (result.prominent, result.category) == ("pm25", "Poor")
    assert set(result.sub_indices) == {"pm25", "pm10", "no2"}


def test_station_aqi_needs_three_pollutants_including_pm():
    two = {"pm25": hourly([100] * 24), "no2": hourly([40] * 24)}
    assert station_aqi(two, END) is None

    no_pm = {"no2": hourly([40] * 24), "so2": hourly([10] * 24), "co": hourly([1] * 24)}
    assert station_aqi(no_pm, END) is None

    # a pollutant with too few hours does not count towards the three
    sparse = {**two, "so2": hourly([10] * 10)}
    assert station_aqi(sparse, END) is None
