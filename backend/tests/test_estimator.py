from dataclasses import replace

import pytest

from pv_engine import Datasheet, EngineError, fit_datasheet, simulate


def test_recovers_known_parameters(params):
    """Round trip: simulate a module with known parameters, then fit its own datasheet."""
    stc = simulate(params, 1000, 25)
    beta = (simulate(params, 1000, 27).v_oc_v - stc.v_oc_v) / 2
    made = Datasheet(
        stc.v_oc_v, stc.i_sc_a, stc.v_mp_v, stc.i_mp_a, 60, params.alpha_sc_a_per_k, beta
    )
    fitted = fit_datasheet(made).parameters
    assert fitted.photocurrent_a == pytest.approx(params.photocurrent_a, rel=1e-8)
    assert fitted.series_resistance_ohm == pytest.approx(params.series_resistance_ohm, rel=1e-8)
    assert fitted.shunt_resistance_ohm == pytest.approx(params.shunt_resistance_ohm, rel=1e-6)
    assert fitted.ideality_factor == pytest.approx(params.ideality_factor, rel=1e-8)


@pytest.mark.parametrize("n", [0.8, 1.0, 1.2, 1.4])
def test_four_values_do_not_fix_five_parameters(sheet, n):
    """Every one of these n reproduces the STC points; only beta_voc tells them apart."""
    fit = fit_datasheet(replace(sheet, beta_voc_v_per_k=None), assumed_ideality_factor=n)
    assert fit.converged
    assert fit.ideality_source == "assumed"
    assert any("ASSUMPTION" in w for w in fit.warnings)


def test_negative_shunt_resistance_is_rejected(sheet):
    with pytest.raises(EngineError, match="negative shunt"):
        fit_datasheet(replace(sheet, beta_voc_v_per_k=None), assumed_ideality_factor=1.5)


def test_beta_or_ideality_is_required_but_not_both(sheet):
    with pytest.raises(EngineError):
        fit_datasheet(replace(sheet, beta_voc_v_per_k=None))
    with pytest.raises(EngineError):
        fit_datasheet(sheet, assumed_ideality_factor=1.0)


def test_ideality_below_one_warns_but_is_accepted():
    kc50t = Datasheet(21.7, 3.31, 17.4, 3.11, 36, 0.00133, -0.0821)
    fit = fit_datasheet(kc50t)
    assert fit.converged and fit.parameters.ideality_factor < 1
    assert any("below 1" in w for w in fit.warnings)


@pytest.mark.parametrize(
    "change",
    [
        {"v_mp_v": 33.0},
        {"i_mp_a": 8.3},
        {"cells_in_series": 0},
        {"beta_voc_v_per_k": 0.123},
        {"v_oc_v": float("nan")},
    ],
)
def test_inconsistent_datasheets_are_rejected(sheet, change):
    with pytest.raises(EngineError):
        replace(sheet, **change)


def test_impossible_beta_reports_failure_instead_of_a_wrong_fit(sheet):
    with pytest.raises(EngineError):
        fit_datasheet(replace(sheet, beta_voc_v_per_k=-0.5))
