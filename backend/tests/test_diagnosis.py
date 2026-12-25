"""Fingerprint and diagnosis, on simulated sweeps and on curves of real panels."""

import numpy as np
import pytest
from conftest import FIELD, field_curve

from pv_engine import (
    EngineError,
    Fault,
    Layout,
    MeasuredCurve,
    ReferenceParameters,
    Shade,
    diagnose,
    fit_fingerprint,
    measure,
    simulate,
)

TWO_DIODES = Layout(bypass_diodes=2)


def _start(field: dict) -> ReferenceParameters:
    return ReferenceParameters(**field["start"], cells_in_series=field["cells_in_series"],
                               alpha_sc_a_per_k=field["alpha_sc_a_per_k"])


@pytest.fixture(scope="module", params=FIELD, ids=lambda f: f["id"])
def field(request):
    data = request.param
    return data, fit_fingerprint([field_curve(c) for c in data["healthy"]], _start(data))


def test_fingerprint_recovers_known_parameters(params):
    curves = []
    for g, t in ((1000, 50), (600, 40), (250, 25)):
        r = simulate(params, g, t)
        curves.append(MeasuredCurve(r.voltage_v, r.current_a, g, t))
    start = ReferenceParameters(8.0, 1e-10, 0.1, 1000.0, 1.0, 60, params.alpha_sc_a_per_k)
    mark = fit_fingerprint(curves, start)
    p = mark.parameters
    assert p.photocurrent_a == pytest.approx(params.photocurrent_a, rel=2e-3)
    assert p.series_resistance_ohm == pytest.approx(params.series_resistance_ohm, rel=0.05)
    assert p.ideality_factor == pytest.approx(params.ideality_factor, rel=0.02)
    assert mark.misfit_relative < 1e-3 and mark.warnings == []


def test_a_single_irradiance_is_flagged(small_panel):
    mark = fit_fingerprint([measure(small_panel, 900, 40, TWO_DIODES, seed=1)], small_panel)
    assert any("narrow range" in w for w in mark.warnings)
    with pytest.raises(EngineError):
        fit_fingerprint([], small_panel)


def test_real_healthy_panels_follow_the_model(field):
    _, mark = field
    assert mark.misfit_relative < 0.008


def test_real_curves_get_the_right_verdict(field):
    data, mark = field
    for c in data["tests"]:
        r = diagnose(field_curve(c), mark.parameters, Layout(data["bypass_diodes"]))
        assert r.best.name == c["truth"], c["id"]
        assert r.verdict == ("healthy" if c["truth"] == "healthy" else "fault"), c["id"]
        if c["severity"]:
            assert r.best.severity == pytest.approx(c["severity"], abs=0.06), c["id"]


@pytest.mark.parametrize("fault, name, severity, tolerance", [
    (Fault(), "healthy", 0, 0),
    (Fault(series_ohm=1.5), "bad_connection", 1.5, 0.4),
    (Fault(leak_ohm=80.0), "leakage", 80.0, 15.0),
    (Fault(dirt=0.25), "dirt", 0.25, 0.05),
    (Fault(shade=Shade(0.4)), "shade", 0.4, 0.05),
    (Fault(shorted_groups=1), "shorted_group", 1, 0),
])
def test_every_simulated_fault_is_named(small_panel, fault, name, severity, tolerance):
    for seed in (1, 2):
        curve = measure(small_panel, 850, 45, TWO_DIODES, fault, seed=seed)
        r = diagnose(curve, small_panel, TWO_DIODES)
        assert r.best.name == name
        assert r.verdict == ("healthy" if name == "healthy" else "fault")
        assert r.best.severity == pytest.approx(severity, abs=tolerance or 1e-9)


@pytest.mark.parametrize("fault, name, severity, tolerance", [
    (Fault(series_ohm=1.5, dirt=0.2), "bad_connection", 1.5, 0.4),
    (Fault(leak_ohm=80.0, dirt=0.2), "leakage", 80.0, 15.0),
    (Fault(shade=Shade(0.4), dirt=0.2), "shade", 0.4, 0.05),
    (Fault(shorted_groups=1, dirt=0.2), "shorted_group", 1, 0),
])
def test_a_fault_is_still_found_on_a_dirty_panel(small_panel, fault, name, severity, tolerance):
    curve = measure(small_panel, 850, 45, TWO_DIODES, fault, seed=1)
    best = diagnose(curve, small_panel, TWO_DIODES).best
    assert best.name == name
    assert best.severity == pytest.approx(severity, abs=tolerance or 1e-9)
    assert best.fault.dirt == pytest.approx(0.2, abs=0.05)
    assert 0 < best.dirt_error < 0.05


def test_dirt_is_not_added_to_a_fault_that_explains_the_curve_alone(small_panel):
    for seed in range(4):
        curve = measure(small_panel, 850, 45, TWO_DIODES, Fault(series_ohm=1.5), seed=seed)
        r = diagnose(curve, small_panel, TWO_DIODES)
        assert all(e.fault.dirt == 0 for e in r.explanations if e.name != "dirt")


def test_power_loss_is_measured_against_the_healthy_panel(small_panel):
    curve = measure(small_panel, 1000, 25, TWO_DIODES, Fault(shorted_groups=1), seed=3)
    assert diagnose(curve, small_panel, TWO_DIODES).best.power_loss == pytest.approx(0.5, abs=0.01)


def test_without_irradiance_dirt_is_not_claimed(small_panel):
    c = measure(small_panel, 850, 45, TWO_DIODES, Fault(dirt=0.4), seed=1)
    blind = MeasuredCurve(c.voltage_v, c.current_a, None, None)
    r = diagnose(blind, small_panel, TWO_DIODES)
    assert r.verdict == "healthy"
    assert "dirt" not in {e.name for e in r.explanations}
    assert any("dirt" in w for w in r.warnings) and len(r.warnings) == 2


def test_a_curve_no_fault_explains_is_not_forced_into_one(small_panel):
    """A cloud leaves in the middle of the sweep: the current rises with the voltage."""
    dim, bright = simulate(small_panel, 500, 25), simulate(small_panel, 900, 25)
    v = np.linspace(0, 20, 60)
    i = np.where(v < 10, np.interp(v, dim.voltage_v, dim.current_a),
                 np.interp(v, bright.voltage_v, bright.current_a))
    r = diagnose(MeasuredCurve(v, i, 700, 25), small_panel, TWO_DIODES)
    assert (r.verdict, r.confidence) == ("unexplained", "low")


def test_explanations_are_ranked_and_complete(small_panel):
    curve = measure(small_panel, 850, 45, TWO_DIODES, Fault(series_ohm=2.0), seed=4)
    r = diagnose(curve, small_panel, TWO_DIODES)
    names = [e.name for e in r.explanations]
    assert sorted(names) == sorted(
        ["healthy", "bad_connection", "leakage", "dirt", "shade", "shorted_group"]
    )
    assert r.explanations[0] is r.best
    assert r.best.severity_error > 0 and r.best.misfit < 1.5
