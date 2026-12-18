"""Data quality checks on hourly readings. Pure functions, no database.

Thresholds are first versions, set from 3 days of real NCR data (Dec 2026);
tune them as more data comes in. A flagged reading is kept but not used for AQI.
"""

from datetime import timedelta
from statistics import median

HOUR = timedelta(hours=1)

OUT_OF_RANGE = "out_of_range"
ZERO = "zero"
STUCK = "stuck"
SPIKE = "spike"
LOW_COVERAGE = "low_coverage"
PM25_GT_PM10 = "pm25_gt_pm10"

# Physically possible range in CPCB units (CO in mg/m³); outside = instrument fault
RANGES = {
    "pm25": (0, 1000),
    "pm10": (0, 2000),
    "no2": (0, 1000),
    "so2": (0, 2000),
    "co": (0, 50),
    "o3": (0, 1000),
    "nh3": (0, 3000),
}
# Exactly zero is not credible for these in NCR air (always well above detection limit)
NO_ZERO = {"pm25", "pm10", "co"}
# Same value this many hours in a row (3 h repeats are common, 6 h+ is rare)
STUCK_HOURS = 6
# Spike: >= SPIKE_RATIO x the median of the hours around it, and a jump that matters
SPIKE_RATIO = 3.0
SPIKE_WINDOW = 3  # hours on each side
SPIKE_MIN_NEIGHBOURS = 3
SPIKE_MIN_JUMP = {"pm25": 100, "pm10": 150, "no2": 80, "so2": 80, "co": 2, "o3": 80, "nh3": 200}
# Under 50% = fewer than 2 of the 4 fifteen-minute readings behind the hourly average
MIN_COVERAGE = 50.0
# PM2.5 is part of PM10, so PM2.5 > PM10 is impossible; 10% slack for instrument error
PM_RATIO_SLACK = 1.1


def series_flags(parameter, points):
    """Flags for one sensor's hourly series.

    points: [(hour, value, coverage)], any order. Returns {hour: set of flags}.
    """
    points = sorted(points)
    values = {t: v for t, v, _ in points}
    flags = {t: set() for t, _, _ in points}

    lo, hi = RANGES[parameter]
    for t, v, coverage in points:
        if not lo <= v <= hi:
            flags[t].add(OUT_OF_RANGE)
        if v == 0 and parameter in NO_ZERO:
            flags[t].add(ZERO)
        if coverage is not None and coverage < MIN_COVERAGE:
            flags[t].add(LOW_COVERAGE)

    # stuck: runs of identical values in consecutive hours
    run = [points[0][0]] if points else []
    for (t0, v0, _), (t1, v1, _) in zip(points, points[1:], strict=False):
        if t1 - t0 == HOUR and v1 == v0:
            run.append(t1)
            continue
        _flag_run(flags, run)
        run = [t1]
    _flag_run(flags, run)

    # spike: far above the median of the hours around it (both sides when available)
    for t, v, _ in points:
        around = [
            values[t + k * HOUR]
            for k in range(-SPIKE_WINDOW, SPIKE_WINDOW + 1)
            if k and t + k * HOUR in values
        ]
        if len(around) < SPIKE_MIN_NEIGHBOURS:
            continue
        base = median(around)
        if v >= SPIKE_RATIO * base and v - base >= SPIKE_MIN_JUMP[parameter]:
            flags[t].add(SPIKE)
    return flags


def _flag_run(flags, run):
    if len(run) >= STUCK_HOURS:
        for t in run:
            flags[t].add(STUCK)


def pm_inconsistent_hours(pm25, pm10):
    """Hours where PM2.5 > PM10 (beyond slack). pm25, pm10: {hour: value} for one station."""
    return {t for t, v in pm25.items() if t in pm10 and v > pm10[t] * PM_RATIO_SLACK}
