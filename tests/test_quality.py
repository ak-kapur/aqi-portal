from datetime import UTC, datetime, timedelta

from apps.ground import quality as q

T0 = datetime(2026, 12, 18, 0, 30, tzinfo=UTC)
H = timedelta(hours=1)


def pts(values, coverage=100.0):
    """Hourly points from T0; None leaves a gap."""
    return [(T0 + i * H, v, coverage) for i, v in enumerate(values) if v is not None]


def flagged(parameter, values, flag, **kw):
    """Indexes (hours from T0) that got `flag`."""
    f = q.series_flags(parameter, pts(values, **kw))
    return sorted(int((t - T0) / H) for t, s in f.items() if flag in s)


def test_clean_series_has_no_flags():
    f = q.series_flags("pm25", pts([180, 190, 175, 200, 210, 195, 185, 170]))
    assert all(not s for s in f.values())


def test_out_of_range_and_zero():
    assert flagged("pm25", [100, -5, 1200, 100], q.OUT_OF_RANGE) == [1, 2]
    assert flagged("co", [1.2, 0, 1.1], q.ZERO) == [1]
    assert flagged("so2", [5, 0, 5], q.ZERO) == []  # near-zero SO2 is plausible


def test_low_coverage():
    assert flagged("no2", [40, 41], q.LOW_COVERAGE, coverage=25.0) == [0, 1]
    assert flagged("no2", [40, 41], q.LOW_COVERAGE, coverage=50.0) == []


def test_stuck_needs_six_identical_hours_in_a_row():
    assert flagged("pm10", [137] * 5 + [140], q.STUCK) == []
    assert flagged("pm10", [120] + [137] * 6 + [140], q.STUCK) == [1, 2, 3, 4, 5, 6]
    # a gap breaks the run
    assert flagged("pm10", [137, 137, 137, None, 137, 137, 137], q.STUCK) == []


def test_isolated_spike_is_flagged():
    # like Sector-116 Noida: ~65 then 794 for one hour
    assert flagged("pm25", [64, 66, 62, 794, 65, 63, 66], q.SPIKE) == [3]


def test_two_hour_spike_is_flagged():
    assert flagged("pm25", [64, 66, 62, 794, 794, 63, 66, 60], q.SPIKE) == [3, 4]


def test_steady_rise_is_not_a_spike():
    # evening build-up: large but gradual
    assert flagged("pm25", [100, 150, 210, 280, 350, 420, 480], q.SPIKE) == []


def test_small_absolute_jump_is_not_a_spike():
    # 3x but only +20: clean air, not worth flagging
    assert flagged("pm25", [10, 10, 10, 30, 10, 10, 10], q.SPIKE) == []


def test_pm25_above_pm10():
    pm25 = {T0: 100.0, T0 + H: 120.0, T0 + 2 * H: 300.0}
    pm10 = {T0: 150.0, T0 + H: 115.0, T0 + 2 * H: 200.0}
    # 120 vs 115 is within 10% slack; 300 vs 200 is not
    assert q.pm_inconsistent_hours(pm25, pm10) == {T0 + 2 * H}
