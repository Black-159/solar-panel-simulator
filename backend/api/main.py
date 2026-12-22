"""HTTP layer over pv_engine. Stateless: every request carries all it needs."""

import json
from dataclasses import asdict
from functools import cache
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from pv_engine import EngineError, fit_datasheet, simulate

from .schemas import (
    DatasheetIn,
    FitRequest,
    FitResponse,
    ModuleOut,
    SimulateRequest,
    SimulateResponse,
)

ROOT = Path(__file__).resolve().parents[2]
MODULES_FILE = ROOT / "reference" / "datasheet_modules.json"
FRONTEND_DIST = ROOT / "frontend" / "dist"

# Range covered by the comparison in docs/validation-report.md.
VERIFIED_IRRADIANCE_W_M2 = (50, 1000)
VERIFIED_T_CELL_C = (0, 75)

app = FastAPI(title="Solar Panel I-V Simulator", version="0.1.0")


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


# Mounted last so it cannot shadow /api. Absent during backend-only work and in tests.
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
