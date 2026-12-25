"""HTTP layer over pv_engine. Stateless: every request carries all it needs."""

import json
from dataclasses import asdict
from functools import cache
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from pv_engine import (
    EngineError,
    FaultResult,
    Instrument,
    Layout,
    MeasuredCurve,
    ReferenceParameters,
    characteristic_points,
    diagnose,
    fit_datasheet,
    fit_fingerprint,
    measure,
    simulate,
    simulate_faulty,
)

from .schemas import (
    CharacteristicsOut,
    CurveBody,
    DatasheetIn,
    DiagnoseRequest,
    DiagnoseResponse,
    ExplanationOut,
    FaultOut,
    FaultRequest,
    FaultResponse,
    FingerprintRequest,
    FingerprintResponse,
    FitRequest,
    FitResponse,
    HotCellOut,
    MeasureRequest,
    ModuleOut,
    PanelCurve,
    ParametersBody,
    PeakOut,
    SampleOut,
    SampleSetOut,
    SimulateRequest,
    SimulateResponse,
)

ROOT = Path(__file__).resolve().parents[2]
MODULES_FILE = ROOT / "reference" / "datasheet_modules.json"
FIELD_CURVES_FILE = ROOT / "reference" / "field_curves.json"
FRONTEND_DIST = ROOT / "frontend" / "dist"

# Range covered by the comparison in docs/validation-report.md.
VERIFIED_IRRADIANCE_W_M2 = (50, 1000)
VERIFIED_T_CELL_C = (0, 75)

app = FastAPI(title="SolarLab", version="0.2.0")


@app.exception_handler(EngineError)
def engine_error(_: Request, error: EngineError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(error)})


@cache
def load_modules() -> list[ModuleOut]:
    raw = json.loads(MODULES_FILE.read_text("utf-8"))["modules"]
    return [
        ModuleOut(
            **{key: m[key] for key in (
                "id", "manufacturer", "model", "technology", "area_m2", "source_url", "source_note"
            )},
            datasheet=DatasheetIn(
                v_oc_v=m["stc"]["v_oc"],
                i_sc_a=m["stc"]["i_sc"],
                v_mp_v=m["stc"]["v_mp"],
                i_mp_a=m["stc"]["i_mp"],
                cells_in_series=m["cells_in_series"],
                alpha_sc_a_per_k=m["alpha_sc_A_per_K"],
                beta_voc_v_per_k=m["beta_voc_V_per_K"],
            ),
        )
        for m in raw
    ]


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/modules")
def modules() -> list[ModuleOut]:
    return load_modules()


@app.post("/api/fit")
def fit(request: FitRequest) -> FitResponse:
    result = fit_datasheet(request.datasheet.to_engine(), request.assumed_ideality_factor)
    return FitResponse(**asdict(result))


@app.post("/api/simulate")
def run_simulation(request: SimulateRequest) -> SimulateResponse:
    g, t = request.irradiance_w_m2, request.t_cell_c
    r = simulate(request.parameters.to_engine(), g, t, request.area_m2)

    warnings = []
    if g == 0:
        warnings.append("No light: no curve; fill factor and efficiency are undefined.")
    elif not VERIFIED_IRRADIANCE_W_M2[0] <= g <= VERIFIED_IRRADIANCE_W_M2[1]:
        warnings.append("Irradiance is outside the verified range (50 to 1000 W/m2).")
    if not VERIFIED_T_CELL_C[0] <= t <= VERIFIED_T_CELL_C[1]:
        warnings.append("Cell temperature is outside the verified range (0 to 75 C).")
    if not r.converged:
        warnings.append("The solver did not converge. Do not use these values.")

    return SimulateResponse(
        irradiance_w_m2=g, t_cell_c=t,
        v_oc_v=r.v_oc_v, i_sc_a=r.i_sc_a, v_mp_v=r.v_mp_v, i_mp_a=r.i_mp_a, p_max_w=r.p_max_w,
        fill_factor=r.fill_factor, efficiency=r.efficiency,
        voltage_v=r.voltage_v.tolist(), current_a=r.current_a.tolist(), power_w=r.power_w.tolist(),
        converged=r.converged, max_curve_residual_a=r.max_curve_residual_a,
        solves={name: asdict(s) for name, s in r.solves.items()},
        warnings=warnings,
    )


def _curve(r: FaultResult) -> PanelCurve:
    return PanelCurve(
        v_oc_v=r.v_oc_v, i_sc_a=r.i_sc_a, v_mp_v=r.v_mp_v, i_mp_a=r.i_mp_a, p_max_w=r.p_max_w,
        fill_factor=r.fill_factor, voltage_v=r.voltage_v.tolist(), current_a=r.current_a.tolist(),
        power_w=r.power_w.tolist(),
    )


def _optional(model, value):
    return None if value is None else model(**asdict(value))


@app.post("/api/faults")
def run_faults(request: FaultRequest) -> FaultResponse:
    ref, layout = request.parameters.to_engine(), Layout(request.bypass_diodes)
    g, t = request.irradiance_w_m2, request.t_cell_c
    healthy = simulate_faulty(ref, g, t, layout)
    faulty = simulate_faulty(ref, g, t, layout, request.fault.to_engine())
    return FaultResponse(
        healthy=_curve(healthy), faulty=_curve(faulty),
        power_loss=1 - faulty.p_max_w / healthy.p_max_w if healthy.p_max_w else None,
        peaks=[PeakOut(**asdict(p)) for p in faulty.peaks],
        tracker_stops_at=_optional(PeakOut, faulty.tracker_stops_at),
        hot_cell_at_mpp=_optional(HotCellOut, faulty.hot_cell_at_mpp),
        hot_cell_worst=_optional(HotCellOut, faulty.hot_cell_worst),
        converged=healthy.converged and faulty.converged, warnings=faulty.warnings,
    )


@app.post("/api/measure")
def run_measure(request: MeasureRequest) -> CurveBody:
    """What a real tracer would report for this panel, with noise and sensor errors."""
    return CurveBody.from_engine(measure(
        request.parameters.to_engine(), request.irradiance_w_m2, request.t_cell_c,
        Layout(request.bypass_diodes), request.fault.to_engine(), seed=request.seed,
        instrument=Instrument(points=request.points),
    ))


@app.post("/api/fingerprint")
def run_fingerprint(request: FingerprintRequest) -> FingerprintResponse:
    result = fit_fingerprint(
        [c.to_engine() for c in request.curves], request.parameters.to_engine(),
        request.sensors.to_engine(),
    )
    return FingerprintResponse(**asdict(result))


@app.post("/api/diagnose")
def run_diagnosis(request: DiagnoseRequest) -> DiagnoseResponse:
    ref, curve = request.parameters.to_engine(), request.curve.to_engine()
    result = diagnose(curve, ref, Layout(request.bypass_diodes), request.sensors.to_engine())
    best, warnings = result.best, list(result.warnings)
    try:
        measured = CharacteristicsOut(**asdict(characteristic_points(curve)))
    except EngineError as error:
        measured = None
        warnings.append(f"No characteristic points: {error}.")
    # The healthy panel in the light and at the temperature the best explanation found.
    g, t = best.irradiance_w_m2, best.t_cell_c
    return DiagnoseResponse(
        verdict=result.verdict, confidence=result.confidence,
        explanations=[ExplanationOut(
            name=e.name, fault=FaultOut.from_engine(e.fault), severity=e.severity,
            severity_error=e.severity_error, dirt_error=e.dirt_error, power_loss=e.power_loss,
            misfit=e.misfit, score=e.score, irradiance_w_m2=e.irradiance_w_m2, t_cell_c=e.t_cell_c,
        ) for e in result.explanations],
        measured=measured,
        healthy_curve=_curve(simulate_faulty(ref, g, t, best.layout)),
        best_curve=_curve(simulate_faulty(ref, g, t, best.layout, best.fault)),
        warnings=warnings,
    )


@cache
def load_samples() -> list[SampleSetOut]:
    """Measured curves of real panels, each set with the fingerprint of its healthy panel."""

    def curve(c: dict) -> MeasuredCurve:
        return MeasuredCurve(c["v"], c["i"], c.get("g"), c.get("t"))

    out = []
    for s in json.loads(FIELD_CURVES_FILE.read_text("utf-8"))["sets"]:
        start = ReferenceParameters(
            **s["start"], cells_in_series=s["cells_in_series"],
            alpha_sc_a_per_k=s["alpha_sc_a_per_k"],
        )
        mark = fit_fingerprint([curve(c) for c in s["healthy"]], start)
        out.append(SampleSetOut(
            **{key: s[key] for key in ("id", "panel", "bypass_diodes", "credit", "doi", "licence")},
            parameters=ParametersBody(**asdict(mark.parameters)),
            samples=[SampleOut(id=c["id"], truth=c["truth"], severity=c["severity"],
                               curve=CurveBody.from_engine(curve(c))) for c in s["tests"]],
        ))
    return out


@app.get("/api/samples")
def samples() -> list[SampleSetOut]:
    return load_samples()


# Mounted last so it cannot shadow /api. Absent during backend-only work and in tests.
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
