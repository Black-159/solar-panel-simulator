"""The panel with faults: limits that can be reasoned out, and cells solved by pvlib."""

import json
from dataclasses import replace
from math import inf
from pathlib import Path

import numpy as np
import pytest

from pv_engine import (
    EngineError,
    Fault,
    Layout,
    ReferenceParameters,
    Shade,
    simulate,
    simulate_faulty,
)
from pv_engine.faults import REVERSE_LEAKAGE_PER_V, FaultyPanel
from scripts import validate

REFERENCE_FILE = Path(__file__).resolve().parents[2] / "reference" / "shading_reference.json"
REFERENCE = json.loads(REFERENCE_FILE.read_text("utf-8"))
LAYOUT = Layout(bypass_diodes=3)


def _case(c: dict):
    fit = validate.load_reference()["modules"][c["module"]]["fit"]
    ref = validate.params_from_reference(
        fit, validate.load_modules()[c["module"]]["cells_in_series"]
    )
    layout = Layout(c["bypass_diodes"], REFERENCE["bypass_drop_v"],
                    REFERENCE["reverse_leakage_per_v"])
    fault = Fault(series_ohm=c["series_ohm"], leak_ohm=c["leak_ohm"] or inf,
                  shade=Shade(c["fraction"], c["shaded_groups"], c["shaded_cells"]))
    return ref, c["g"], c["t_cell"], layout, fault


@pytest.mark.parametrize("g, t", [(1000, 25), (200, 60), (800, 0), (1, 25)])
@pytest.mark.parametrize("diodes", [0, 2, 3])
def test_healthy_panel_equals_the_one_diode_solver(params, g, t, diodes):
    plain, string = simulate(params, g, t), simulate_faulty(params, g, t, Layout(diodes))
    for name in ("v_oc_v", "i_sc_a", "v_mp_v", "i_mp_a", "p_max_w", "fill_factor"):
        assert getattr(string, name) == pytest.approx(getattr(plain, name), rel=1e-10), name
    assert string.converged and len(string.peaks) == 1
    assert string.hot_cell_worst is None


@pytest.mark.parametrize("c", REFERENCE["cases"])
def test_shaded_panels_match_cells_solved_by_pvlib(c):
    result = simulate_faulty(*_case(c))
    assert result.converged
    assert result.p_max_w == pytest.approx(c["p_max"], rel=1e-9)
    found = sorted((p.p_w for p in result.peaks), reverse=True)
    assert found == pytest.approx(c["peaks"], rel=1e-6)
    v, i = np.array(c["v"]), np.array(c["i"])
    inside = (v > 0) & (i > 0)
    fast = FaultyPanel(*_case(c)).current_at_voltages(v[inside])
    assert np.max(np.abs(fast - i[inside])) < 1e-6


def test_one_dark_cell_costs_its_whole_group(params):
    healthy = simulate_faulty(params, 1000, 25, LAYOUT)
    dark = simulate_faulty(params, 1000, 25, LAYOUT, Fault(shade=Shade(1.0)))
    # Two of three groups keep working, minus the drop of the bypass diode.
    assert 0.60 < dark.p_max_w / healthy.p_max_w < 2 / 3
    assert dark.peaks[-1].bypassed_groups == 1


def test_without_bypass_diodes_the_same_shade_costs_more(params):
    shade = Fault(shade=Shade(0.7))
    with_diodes = simulate_faulty(params, 1000, 25, LAYOUT, shade)
    without = simulate_faulty(params, 1000, 25, Layout(bypass_diodes=0), shade)
    assert without.p_max_w < with_diodes.p_max_w
    assert len(without.peaks) == 1 and len(with_diodes.peaks) == 2


def test_a_tracker_climbing_from_voc_can_miss_the_best_peak(params):
    r = simulate_faulty(params, 1000, 25, LAYOUT, Fault(shade=Shade(0.6)))
    first, best = r.tracker_stops_at, max(r.peaks, key=lambda p: p.p_w)
    assert first.v_v > best.v_v and first.p_w < 0.8 * best.p_w
    assert best.p_w == r.p_max_w == pytest.approx(r.power_w.max(), rel=1e-12)


def test_a_maximum_right_before_the_bypass_diode_opens_is_found():
    """The slope of the power jumps there. One of these cases used to end in an error."""
    panel = ReferenceParameters(8.79, 2.5e-9, 0.862, 94.0, 1.081, 54, 0.0048)
    for fraction in np.append(np.linspace(0.84, 0.87, 150), 0.8554934703369984):
        r = simulate_faulty(panel, 302.4846191472648, 51.22858466087603, LAYOUT,
                            Fault(shade=Shade(fraction)))
        assert r.converged and len(r.peaks) in (1, 2)
        assert r.p_max_w >= r.power_w.max() * (1 - 1e-12)


def test_bypass_diode_limits_the_voltage_and_heat_of_the_shaded_cell(params):
    panel = FaultyPanel(params, 1000, 25, LAYOUT, Fault(shade=Shade(0.5)))
    r = simulate_faulty(params, 1000, 25, LAYOUT, Fault(shade=Shade(0.5)))
    kink = panel.bypass_starts_a(0.0, r.i_sc_a)
    # When the diode takes over, the 19 good cells and the diode drop all sit on the shaded cell.
    others = 19 * float(panel.bright.voltage_and_slope(kink)[0])
    assert r.hot_cell_worst.reverse_voltage_v == pytest.approx(others + LAYOUT.bypass_drop_v)
    assert r.hot_cell_worst.power_w == pytest.approx(kink * r.hot_cell_worst.reverse_voltage_v)
    # That is several times the 4 W such a cell makes in the sun.
    assert r.hot_cell_worst.power_w > 10 * r.p_max_w / 60


def test_series_resistance_shifts_each_point_by_i_times_r(params):
    healthy = simulate_faulty(params, 1000, 25, LAYOUT)
    bad = FaultyPanel(params, 1000, 25, LAYOUT, Fault(series_ohm=0.4))
    keep = healthy.voltage_v - 0.4 * healthy.current_a > 0
    shifted = healthy.voltage_v[keep] - 0.4 * healthy.current_a[keep]
    assert bad.current_at_voltages(shifted) == pytest.approx(healthy.current_a[keep], abs=1e-7)
    r = simulate_faulty(params, 1000, 25, LAYOUT, Fault(series_ohm=0.4))
    assert r.v_oc_v == pytest.approx(healthy.v_oc_v, rel=1e-12)


def test_leak_takes_v_over_r_from_each_point(params):
    healthy = simulate_faulty(params, 1000, 25, LAYOUT)
    leaky = FaultyPanel(params, 1000, 25, LAYOUT, Fault(leak_ohm=50.0))
    expected = healthy.current_a - healthy.voltage_v / 50.0
    keep = expected > 0
    assert leaky.current_at_voltages(healthy.voltage_v[keep]) == pytest.approx(
        expected[keep], abs=1e-7
    )


def test_dirt_is_less_light(params):
    dirty = simulate_faulty(params, 1000, 25, LAYOUT, Fault(dirt=0.2))
    assert dirty.p_max_w == pytest.approx(simulate(params, 800, 25).p_max_w, rel=1e-12)


def test_a_shorted_bypass_diode_removes_a_third_of_the_voltage(params):
    healthy = simulate_faulty(params, 1000, 25, LAYOUT)
    r = simulate_faulty(params, 1000, 25, LAYOUT, Fault(shorted_groups=1))
    assert r.v_oc_v == pytest.approx(2 / 3 * healthy.v_oc_v, rel=1e-9)
    assert r.i_sc_a == pytest.approx(healthy.i_sc_a, rel=1e-4)


def test_shaded_cell_leakage_scales_with_the_size_of_the_cell(params):
    """The same panel cut to a tenth of the cell area must show the same shape."""
    small = replace(params, photocurrent_a=0.9, saturation_current_a=1e-10,
                    series_resistance_ohm=3.0, shunt_resistance_ohm=3000.0)
    fault = Fault(shade=Shade(0.4))
    a = simulate_faulty(params, 1000, 25, LAYOUT, fault)
    b = simulate_faulty(small, 1000, 25, LAYOUT, fault)
    assert b.p_max_w == pytest.approx(a.p_max_w / 10, rel=1e-9)
    assert b.hot_cell_worst.reverse_voltage_v == pytest.approx(a.hot_cell_worst.reverse_voltage_v)


def test_breakdown_is_flagged_not_modelled(params):
    small = replace(params, cells_in_series=36)
    r = simulate_faulty(small, 1000, 25, Layout(0), Fault(shade=Shade(0.8)))
    assert any("Breakdown" in w for w in r.warnings)
    assert simulate_faulty(small, 1000, 25, Layout(2), Fault(shade=Shade(0.8))).warnings == []


@pytest.mark.parametrize("g, shade", [(0, Shade(0.5)), (1000, Shade(1.0, groups=3, cells=20))])
def test_no_usable_light_gives_zeros_not_nan(params, g, shade):
    r = simulate_faulty(params, g, 25, LAYOUT, Fault(shade=shade))
    assert (r.v_oc_v, r.i_sc_a, r.p_max_w) == (0, 0, 0)
    assert r.fill_factor is None and r.peaks == () and r.tracker_stops_at is None


@pytest.mark.parametrize("fault", [
    Fault(series_ohm=20.0), Fault(leak_ohm=0.5), Fault(dirt=0.99),
    Fault(shade=Shade(1.0, groups=3, cells=19)), Fault(shorted_groups=2, shade=Shade(0.5)),
    Fault(1.0, 30.0, 0.3, Shade(0.5, 1, 5), 1),
])
@pytest.mark.parametrize("g, t", [(1000, 25), (30, -20), (1500, 90)])
def test_extreme_faults_still_converge(params, fault, g, t):
    r = simulate_faulty(params, g, t, LAYOUT, fault)
    assert r.converged and np.all(np.isfinite(r.power_w))
    assert np.all(np.diff(r.voltage_v) >= 0) and np.all(np.diff(r.current_a) <= 1e-12)


@pytest.mark.parametrize("make", [
    lambda: Fault(series_ohm=-1), lambda: Fault(leak_ohm=0), lambda: Fault(dirt=1.0),
    lambda: Fault(shorted_groups=-1), lambda: Fault(shade=Shade(1.2)),
    lambda: Fault(shade=Shade(0.5, groups=0)), lambda: Layout(bypass_diodes=-1),
    lambda: Layout(reverse_leakage_per_v=0.0),
])
def test_impossible_faults_are_rejected(make):
    with pytest.raises(EngineError):
        make()


@pytest.mark.parametrize("layout, fault", [
    (Layout(7), Fault()),  # 60 cells do not divide by 7
    (LAYOUT, Fault(shorted_groups=3)),
    (LAYOUT, Fault(shade=Shade(0.5, groups=3), shorted_groups=1)),
    (LAYOUT, Fault(shade=Shade(0.5, cells=21))),
])
def test_faults_that_do_not_fit_the_panel_are_rejected(params, layout, fault):
    with pytest.raises(EngineError):
        simulate_faulty(params, 1000, 25, layout, fault)


def test_leakage_default_is_the_field_value():
    assert Layout().reverse_leakage_per_v == REVERSE_LEAKAGE_PER_V == 0.0066
