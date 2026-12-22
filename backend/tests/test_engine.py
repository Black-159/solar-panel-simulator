"""Physics and edge cases that need no external reference."""

import ast
from dataclasses import replace
from math import inf, log
from pathlib import Path

import numpy as np
import pytest

from pv_engine import EngineError, current_at_voltage, simulate, translate

BACKEND = Path(__file__).resolve().parents[1]


def test_translation_at_reference_conditions_is_identity(params):
    p = translate(params, 1000, 25)
    assert p.photocurrent_a == params.photocurrent_a
    assert p.saturation_current_a == pytest.approx(params.saturation_current_a, rel=1e-14)
    assert p.shunt_resistance_ohm == params.shunt_resistance_ohm
    assert p.modified_ideality_v == pytest.approx(params.modified_ideality_v, rel=1e-14)


def test_ideal_cell_limit_has_closed_form(params):
    # With Rs = 0 and Rsh = inf the equation can be solved by hand.
    ideal = replace(params, series_resistance_ohm=0.0, shunt_resistance_ohm=inf)
    r = simulate(ideal, 1000, 25)
    assert r.i_sc_a == pytest.approx(9.0, rel=1e-14)
    assert r.v_oc_v == pytest.approx(ideal.modified_ideality_v * log(9.0 / 1e-9 + 1), rel=1e-13)


def test_open_and_short_circuit_satisfy_the_equation(params):
    r = simulate(params, 730, 41)
    p = r.operating
    assert abs(p.equation_residual_a(r.v_oc_v, 0.0)) < 1e-9
    assert abs(p.equation_residual_a(0.0, r.i_sc_a)) < 1e-9
    assert (r.voltage_v[0], r.current_a[-1]) == (0.0, 0.0)


def test_mpp_beats_a_dense_independent_scan(params):
    r = simulate(params, 1000, 25)
    v = np.linspace(0, r.v_oc_v, 2001)
    scan = max(x * current_at_voltage(r.operating, x) for x in v)
    assert scan <= r.p_max_w * (1 + 1e-12)
    assert scan == pytest.approx(r.p_max_w, rel=1e-5)
    assert r.p_max_w == pytest.approx(r.power_w.max(), rel=1e-14)


def test_fill_factor_and_efficiency_definitions(params):
    r = simulate(params, 800, 25, area_m2=1.6)
    assert r.fill_factor == pytest.approx(r.v_mp_v * r.i_mp_a / (r.v_oc_v * r.i_sc_a))
    assert r.efficiency == pytest.approx(r.p_max_w / (800 * 1.6))
    assert simulate(params, 800, 25).efficiency is None


def test_cell_temperature_trends(params):
    cold, warm = simulate(params, 1000, 0), simulate(params, 1000, 60)
    assert warm.v_oc_v < cold.v_oc_v
    assert warm.i_sc_a > cold.i_sc_a
    assert warm.p_max_w < cold.p_max_w


def test_irradiance_trends(params):
    low, high = simulate(params, 200, 25), simulate(params, 1000, 25)
    assert high.i_sc_a == pytest.approx(5 * low.i_sc_a, rel=1e-3)
    # Voc rises with the logarithm of irradiance, not linearly.
    assert high.v_oc_v - low.v_oc_v == pytest.approx(params.modified_ideality_v * log(5), rel=0.02)


def test_series_resistance_lowers_fill_factor_not_voc(params):
    a = simulate(params, 1000, 25)
    b = simulate(replace(params, series_resistance_ohm=0.6), 1000, 25)
    assert b.v_oc_v == pytest.approx(a.v_oc_v, rel=1e-12)
    assert b.fill_factor < a.fill_factor


def test_shunt_resistance_lowers_fill_factor(params):
    a = simulate(params, 1000, 25)
    b = simulate(replace(params, shunt_resistance_ohm=30.0), 1000, 25)
    assert b.fill_factor < a.fill_factor
    assert b.v_oc_v < a.v_oc_v


def test_zero_irradiance_is_defined_without_nan(params):
    r = simulate(params, 0, 25, area_m2=1.6)
    assert (r.v_oc_v, r.i_sc_a, r.p_max_w) == (0, 0, 0)
    assert r.fill_factor is None and r.efficiency is None
    assert r.converged and np.all(np.isfinite(r.current_a))


@pytest.mark.parametrize("irradiance", [1e-6, 0.1, 1, 1500])
@pytest.mark.parametrize("t_cell", [-40, 25, 100])
def test_converges_outside_the_verified_range(params, irradiance, t_cell):
    r = simulate(params, irradiance, t_cell)
    assert r.converged
    assert 0 < r.v_mp_v < r.v_oc_v and 0 < r.i_mp_a < r.i_sc_a
    assert np.all(np.diff(r.voltage_v) > 0)


@pytest.mark.parametrize("rs", [0.0, 1e-6, 5.0, 50.0])
@pytest.mark.parametrize("rsh", [1.0, 1e6, inf])
def test_converges_for_extreme_resistances(params, rs, rsh):
    assert simulate(
        replace(params, series_resistance_ohm=rs, shunt_resistance_ohm=rsh), 1000, 25
    ).converged


@pytest.mark.parametrize(
    "change",
    [
        {"photocurrent_a": 0},
        {"saturation_current_a": -1e-9},
        {"series_resistance_ohm": -0.1},
        {"shunt_resistance_ohm": 0},
        {"ideality_factor": float("nan")},
        {"cells_in_series": 0},
        {"alpha_sc_a_per_k": inf},
    ],
)
def test_invalid_parameters_are_rejected(params, change):
    with pytest.raises(EngineError):
        replace(params, **change)


@pytest.mark.parametrize("g, t", [(-1, 25), (float("nan"), 25), (1000, -300), (1000, inf)])
def test_invalid_conditions_are_rejected(params, g, t):
    with pytest.raises(EngineError):
        simulate(params, g, t)


def test_current_at_voltage_does_not_extrapolate(params):
    p = translate(params, 1000, 25)
    for v in (-1, 100):
        with pytest.raises(EngineError):
            current_at_voltage(p, v)


def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    return names


def test_runtime_code_is_independent_of_pvlib_and_the_reference():
    for path in (BACKEND / "pv_engine").glob("*.py"):
        assert not _imports(path) & {"pvlib", "fastapi", "pydantic"}, path
    runtime = [*(BACKEND / "pv_engine").glob("*.py"), *(BACKEND / "api").glob("*.py")]
    for path in runtime:
        assert "pvlib" not in _imports(path), path
        assert "pvlib_reference" not in path.read_text("utf-8"), path
