"""Numerical verification against the frozen pvlib reference, and datasheet agreement."""

import pytest

from scripts import validate as v


@pytest.fixture(scope="module")
def solver_rows():
    return v.solver_check()


def test_all_108_points_are_compared_and_converged(solver_rows):
    assert len(solver_rows) == 108 * len(v.QUANTITIES)
    assert all(r["converged"] for r in solver_rows)


@pytest.mark.parametrize("quantity", v.QUANTITIES)
def test_solver_matches_reference(solver_rows, quantity):
    tolerance = v.QUANTITIES[quantity][3]
    bad = [r for r in solver_rows if r["quantity"] == quantity and r["rel"] > tolerance]
    assert not bad


def test_curve_residual(solver_rows):
    assert max(r["curve_residual"] for r in solver_rows) <= v.CURVE_RESIDUAL_TOLERANCE_A


def test_stc_curve_matches_reference():
    # 1e-6 of Isc, the same level as the other current checks.
    assert max(v.curve_check().values()) < 1e-6


@pytest.mark.parametrize("module_id", v.load_modules())
def test_fit_matches_reference(module_id):
    entry = v.fit_check()[module_id]
    assert entry["fit"].converged
    assert entry["fit"].max_relative_residual <= v.FIT_STC_TOLERANCE_REL
    for name, (actual, expected, _) in entry["parameters"].items():
        assert actual == pytest.approx(expected, rel=v.PARAMETER_TOLERANCE_REL[name]), name


@pytest.mark.parametrize("module_id", v.load_modules())
def test_datasheet_agreement_at_800(module_id):
    for name, (expected, actual) in v.datasheet_check()[module_id].items():
        assert abs(100 * (actual / expected - 1)) <= v.DATASHEET_800_TOLERANCE_PCT[name], name
