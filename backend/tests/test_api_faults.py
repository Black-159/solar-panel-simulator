"""The endpoints around faults, virtual sweeps, fingerprints and diagnosis."""

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


@pytest.fixture(scope="module")
def panel():
    module = client.get("/api/modules").json()[0]
    fit = client.post("/api/fit", json={"datasheet": module["datasheet"]}).json()
    return {"parameters": fit["parameters"], "irradiance_w_m2": 900, "t_cell_c": 45}


@pytest.fixture(scope="module")
def samples():
    return client.get("/api/samples").json()


def _post(path, body):
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_no_fault_means_no_loss(panel):
    r = _post("/api/faults", panel)
    assert r["power_loss"] == 0 and r["healthy"] == r["faulty"]
    assert len(r["peaks"]) == 1 and r["hot_cell_worst"] is None


def test_shade_shows_two_peaks_and_the_tracker_trap(panel):
    r = _post("/api/faults", {**panel, "fault": {"shade": {"fraction": 0.6}}})
    assert len(r["peaks"]) == 2 and 0.3 < r["power_loss"] < 0.4
    assert r["tracker_stops_at"]["p_w"] < r["faulty"]["p_max_w"]
    assert r["hot_cell_worst"]["power_w"] >= r["hot_cell_at_mpp"]["power_w"] > 0


def test_no_light_gives_null_loss(panel):
    r = _post("/api/faults", {**panel, "irradiance_w_m2": 0})
    assert r["power_loss"] is None and r["peaks"] == [] and r["warnings"]


def test_a_virtual_sweep_can_be_diagnosed(panel):
    fault = {"series_ohm": 0.4}
    curve = _post("/api/measure", {**panel, "fault": fault, "seed": 5})
    assert len(curve["voltage_v"]) == 60 and curve["irradiance_w_m2"] != 900
    r = _post("/api/diagnose", {"parameters": panel["parameters"], "curve": curve})
    assert (r["verdict"], r["explanations"][0]["name"]) == ("fault", "bad_connection")
    assert r["explanations"][0]["severity"] == pytest.approx(0.4, abs=0.1)
    assert r["best_curve"]["p_max_w"] < r["healthy_curve"]["p_max_w"]
    assert r["measured"]["p_max_w"] == pytest.approx(r["best_curve"]["p_max_w"], rel=0.02)


def test_a_fingerprint_replaces_the_datasheet_values(panel):
    curves = [_post("/api/measure", {**panel, "irradiance_w_m2": g, "seed": g})
              for g in (300, 600, 1000)]
    r = _post("/api/fingerprint", {"parameters": panel["parameters"], "curves": curves})
    for name in ("photocurrent_a", "ideality_factor"):
        assert r["parameters"][name] == pytest.approx(panel["parameters"][name], rel=0.05)
    assert r["warnings"] == [] and r["misfit_relative"] < 0.01


def test_samples_are_attributed_and_get_the_right_verdict(samples):
    assert {s["id"] for s in samples} == {"naps", "yocasol"}
    for s in samples:
        assert s["licence"] == "CC BY 4.0" and s["doi"].startswith("10.5281/")
        c = s["samples"][-1]
        r = _post("/api/diagnose", {"parameters": s["parameters"], "curve": c["curve"],
                                    "bypass_diodes": s["bypass_diodes"]})
        assert r["explanations"][0]["name"] == c["truth"]


def test_a_sweep_that_misses_an_end_still_gets_a_diagnosis(panel):
    c = _post("/api/measure", {**panel, "seed": 1})
    keep = [k for k, v in enumerate(c["voltage_v"]) if v > 15]
    cut = {**c, "voltage_v": [c["voltage_v"][k] for k in keep],
           "current_a": [c["current_a"][k] for k in keep]}
    r = _post("/api/diagnose", {"parameters": panel["parameters"], "curve": cut})
    assert r["measured"] is None
    assert any("short circuit" in w for w in r["warnings"])


@pytest.mark.parametrize("g", [1, 1500])
def test_extreme_light_and_poor_sensors_give_an_answer(panel, g):
    """At 1 W/m2 every resistance in the fit is a thousand times larger than in the sun."""
    r = _post("/api/simulate", {**panel, "irradiance_w_m2": g})
    curve = {"voltage_v": r["voltage_v"], "current_a": r["current_a"], "irradiance_w_m2": g}
    answer = _post("/api/diagnose", {
        "parameters": panel["parameters"], "curve": curve,
        "sensors": {"irradiance_error": 0.5, "temperature_error_k": 30},
    })
    assert answer["verdict"] == "healthy"


@pytest.mark.parametrize("path, change", [
    ("/api/faults", {"fault": {"dirt": 1.0}}),
    ("/api/faults", {"fault": {"typo": 1}}),
    ("/api/faults", {"bypass_diodes": 7}),
    ("/api/faults", {"fault": {"shorted_groups": 3}}),
    ("/api/measure", {"irradiance_w_m2": 0}),
    ("/api/measure", {"points": 5}),
    ("/api/diagnose", {}),
])
def test_impossible_requests_are_refused(panel, path, change):
    response = client.post(path, json={**panel, **change})
    assert response.status_code == 422 and response.json()["detail"]


@pytest.mark.parametrize("change", [
    {"voltage_v": [1.0] * 5, "current_a": [1.0] * 5},
    {"voltage_v": [1.0] * 12, "current_a": [1.0] * 11},
    {"voltage_v": list(range(-20, 0)), "current_a": [1.0] * 20},
    {"current_a": [0.0] * 20},
    {"voltage_v": [0.0] * 20_001, "current_a": [0.0] * 20_001},
    {"irradiance_w_m2": 0},
])
def test_unusable_curves_are_refused(panel, change):
    curve = {"voltage_v": list(range(20)), "current_a": [1.0] * 20, **change}
    r = client.post("/api/diagnose", json={"parameters": panel["parameters"], "curve": curve})
    assert r.status_code == 422
