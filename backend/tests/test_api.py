import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


@pytest.fixture(scope="module")
def kc200gt():
    module = client.get("/api/modules").json()[0]
    fit = client.post("/api/fit", json={"datasheet": module["datasheet"]})
    assert fit.status_code == 200
    return module, fit.json()


def _simulate(kc200gt, **change):
    module, fit = kc200gt
    body = {"parameters": fit["parameters"], "irradiance_w_m2": 1000, "t_cell_c": 25,
            "area_m2": module["area_m2"], **change}
    return client.post("/api/simulate", json=body)


def test_modules_carry_their_source():
    modules = client.get("/api/modules").json()
    assert len(modules) == 3
    assert all(m["source_url"].startswith("https://") for m in modules)


def test_fit_then_simulate_returns_the_datasheet(kc200gt):
    module, fit = kc200gt
    assert fit["converged"] and fit["ideality_source"] == "beta_voc"
    r = _simulate(kc200gt).json()
    for key in ("v_oc_v", "i_sc_a", "v_mp_v", "i_mp_a"):
        assert r[key] == pytest.approx(module["datasheet"][key], rel=1e-6)
    assert r["converged"] and r["warnings"] == []
    assert len(r["voltage_v"]) == len(r["current_a"]) == len(r["power_w"]) > 100
    assert r["efficiency"] == pytest.approx(r["p_max_w"] / (1000 * module["area_m2"]))


def test_conditions_change_the_result(kc200gt):
    stc = _simulate(kc200gt).json()
    assert _simulate(kc200gt, irradiance_w_m2=500).json()["i_sc_a"] < stc["i_sc_a"]
    assert _simulate(kc200gt, t_cell_c=60).json()["v_oc_v"] < stc["v_oc_v"]


def test_zero_irradiance_gives_null_not_zero(kc200gt):
    r = _simulate(kc200gt, irradiance_w_m2=0).json()
    assert r["p_max_w"] == 0
    assert r["fill_factor"] is None and r["efficiency"] is None
    assert r["warnings"]


def test_unverified_range_is_flagged(kc200gt):
    r = _simulate(kc200gt, irradiance_w_m2=1200, t_cell_c=90).json()
    assert len(r["warnings"]) == 2


@pytest.mark.parametrize(
    "change",
    [{"irradiance_w_m2": -1}, {"t_cell_c": 500}, {"area_m2": 0}, {"t_ambient_c": 20}],
)
def test_invalid_requests_are_rejected(kc200gt, change):
    assert _simulate(kc200gt, **change).status_code == 422


def test_missing_beta_needs_an_assumed_ideality(kc200gt):
    sheet = {**kc200gt[0]["datasheet"], "beta_voc_v_per_k": None}
    refused = client.post("/api/fit", json={"datasheet": sheet})
    assert refused.status_code == 422
    assert "do not fix five parameters" in refused.json()["detail"]
    assumed = client.post("/api/fit", json={"datasheet": sheet, "assumed_ideality_factor": 1.2})
    assert assumed.json()["ideality_source"] == "assumed"
    assert assumed.json()["warnings"]
