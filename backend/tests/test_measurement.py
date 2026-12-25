import numpy as np
import pytest

from pv_engine import (
    EngineError,
    Fault,
    Instrument,
    Layout,
    MeasuredCurve,
    Shade,
    characteristic_points,
    measure,
    simulate,
    simulate_faulty,
)


def _sampled(params, points=60, v_from=0.0, noise=0.0):
    r = simulate(params, 900, 40)
    v = np.linspace(v_from, r.v_oc_v, points)
    i = np.interp(v, r.voltage_v, r.current_a)
    i = i + noise * np.random.default_rng(1).normal(size=points)
    return MeasuredCurve(v, i, 900, 40), r


def test_points_are_sorted_and_checked():
    c = MeasuredCurve(range(12, 0, -1), range(1, 13))
    assert list(c.voltage_v) == list(range(1, 13)) and c.current_a[0] == 12
    for v, i in (([1, 2], [1, 2]), (range(20), range(19)), ([np.nan] * 20, [1.0] * 20),
                 (np.linspace(-20, -1, 20), np.ones(20))):
        with pytest.raises(EngineError):
            MeasuredCurve(v, i)
    with pytest.raises(EngineError):
        MeasuredCurve(range(20), range(20), irradiance_w_m2=0)


def test_characteristic_points_of_a_clean_sweep(params):
    curve, truth = _sampled(params)
    p = characteristic_points(curve)
    assert p.v_oc_v == pytest.approx(truth.v_oc_v, rel=2e-3)
    assert p.i_sc_a == pytest.approx(truth.i_sc_a, rel=2e-3)
    assert p.p_max_w == pytest.approx(truth.p_max_w, rel=5e-3)
    assert p.v_mp_v == pytest.approx(truth.v_mp_v, rel=1e-2)
    assert p.voltage_gap == 0


def test_isc_is_extrapolated_when_the_load_stops_early(params):
    curve, truth = _sampled(params, v_from=2.0)
    p = characteristic_points(curve)
    assert p.i_sc_a == pytest.approx(truth.i_sc_a, rel=2e-3)
    assert p.voltage_gap == pytest.approx(2.0 / truth.v_oc_v, rel=1e-2)


def test_half_a_sweep_is_refused(params):
    r = simulate(params, 1000, 25)
    right = np.linspace(0.6 * r.v_oc_v, r.v_oc_v, 40)
    left = np.linspace(0, 0.6 * r.v_oc_v, 40)
    for v, missing in ((right, "short circuit"), (left, "open circuit")):
        with pytest.raises(EngineError, match=missing):
            characteristic_points(MeasuredCurve(v, np.interp(v, r.voltage_v, r.current_a)))


def test_noise_does_not_inflate_the_power(params):
    curve, truth = _sampled(params, points=400, noise=0.05)
    assert characteristic_points(curve).p_max_w == pytest.approx(truth.p_max_w, rel=5e-3)
    assert (curve.voltage_v * curve.current_a).max() > 1.005 * truth.p_max_w


def test_a_kink_next_to_the_maximum_does_not_fake_power(small_panel):
    """The polynomial through the top would report about 1 % too much here."""
    shaded = Fault(shade=Shade(0.35))
    truth = simulate_faulty(small_panel, 900, 40, Layout(2), shaded)
    still = Instrument(voltage_gain_error=0, current_gain_error=0)
    curve = measure(small_panel, 900, 40, Layout(2), shaded, still, seed=1)
    assert characteristic_points(curve).p_max_w == pytest.approx(truth.p_max_w, rel=4e-3)


def test_thinning_keeps_the_shape_and_spreads_the_points(params):
    curve, truth = _sampled(params, points=4000, noise=0.05)
    v, i = curve.thinned(60)
    assert 40 <= v.size <= 60 and np.all(np.diff(v) > 0)
    assert np.max(np.abs(i - np.interp(v, truth.voltage_v, truth.current_a))) < 0.06
    # A steep part covered by few volts still gets its share of the points.
    assert np.count_nonzero(i < 0.5 * i.max()) >= 10


def test_virtual_tracer_is_repeatable_and_close_to_the_truth(small_panel):
    a, b = (measure(small_panel, 800, 45, seed=7) for _ in range(2))
    assert np.array_equal(a.current_a, b.current_a) and a.t_cell_c == b.t_cell_c
    assert not np.array_equal(a.current_a, measure(small_panel, 800, 45, seed=8).current_a)
    truth = simulate(small_panel, 800, 45)
    p = characteristic_points(a)
    assert p.p_max_w == pytest.approx(truth.p_max_w, rel=0.03)
    assert a.voltage_v.size == 60 and a.voltage_v.min() == pytest.approx(0.4, abs=0.05)


def test_a_perfect_instrument_returns_the_curve_itself(small_panel):
    ideal = Instrument(lowest_voltage_v=0, voltage_gain_error=0, current_gain_error=0,
                       voltage_noise_v=0, current_noise_a=0, voltage_step_v=0, current_step_a=0)
    curve = measure(small_panel, 1000, 25, instrument=ideal, seed=1)
    truth = simulate(small_panel, 1000, 25, curve_points=2000)
    expected = np.interp(curve.voltage_v, truth.voltage_v, truth.current_a)
    assert curve.current_a == pytest.approx(expected, abs=5e-4)  # straight lines between points


def test_impossible_instruments_are_rejected(small_panel):
    with pytest.raises(EngineError):
        Instrument(points=5)
    with pytest.raises(EngineError):
        Instrument(current_noise_a=-1)
    with pytest.raises(EngineError):
        measure(small_panel, 0, 25)
    with pytest.raises(EngineError):
        measure(small_panel, 1000, 25, instrument=Instrument(lowest_voltage_v=15))
