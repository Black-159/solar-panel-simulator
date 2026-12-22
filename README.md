# Solar Panel I-V Simulator

Reference model for a solar panel I-V characterization device that has not been built yet.
It computes I-V and P-V curves of a PV module from datasheet values, for any irradiance and
cell temperature, with an independently written single-diode engine.

Status: priority level P0 (engine, validation, API, UI). See `PROGRESS.md`.

## Start

Needs Windows, Python 3.13+ and Node.js 24+. In the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File start.ps1
```

The first run creates `backend\.venv`, installs the packages and builds the UI. Then the browser
opens http://127.0.0.1:8000. Ctrl+C stops the application. Options: `-Port 8010`, `-NoBrowser`.

## Structure

```
backend/pv_engine/   model, solver, estimator. NumPy and SciPy only
backend/api/         FastAPI layer, stateless; also serves the built UI
backend/scripts/     validation, writes docs/validation-report.md
backend/tests/
frontend/            React, TypeScript, Plotly
reference/           datasheet values and frozen pvlib reference. Never edited
```

The UI sends datasheet values to `/api/fit`, gets five model parameters back, and sends those with
the operating conditions to `/api/simulate`. API documentation: http://127.0.0.1:8000/docs.

pvlib is a development dependency only. `reference/pvlib_reference.json` is read by the tests and
the validation script, never by the application.

## Checks

```powershell
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m scripts.validate    # rewrites docs/validation-report.md
cd ..\frontend
npm run lint
npm run build
```

## Validation

Numbers and tolerances: `docs/validation-report.md`. It separates numerical verification against
pvlib from datasheet agreement. **There is no experimental validation yet.**

Equations and numerical choices: `docs/mathematical-model.md`.

## Known limits

- Validated modules are three multicrystalline Kyocera products. Band gap values are for
  crystalline silicon.
- Verified range: 50 to 1000 W/m2, 0 to 75 C cell temperature. The UI warns outside it.
- The input is cell temperature. Ambient temperature is not converted.
- Uniform irradiance on one module: no shading, bypass diodes, reverse bias or spectral effects.
