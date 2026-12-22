# Progress

## State
P0 complete (22 Dec 2026). P1 not started; waiting for the owner.

## Done
- Engine: model, solver, estimator (`backend/pv_engine`)
- Tests and generated validation report (`docs/validation-report.md`)
- FastAPI layer, React UI, `start.ps1`
- Runtime checked in a clean venv without pvlib: API started, one simulation run
- UI checked in a browser: irradiance and cell temperature update both curves

## Next
P1: parameter sweeps, comparison (freeze a curve) and data export.

## Not done, from specification phases 1 to 5
- Saving custom panels, JSON import and export of profiles
- Turkish UI, SVG graph export (PNG works from the chart toolbar)
- `docs/architecture.md`, `docs/references.md`, `docs/roadmap.md`, Turkish user guide, CHANGELOG
  (structure is in README, sources in `docs/handoff.md`)
- No automated frontend tests; the UI was checked by hand-written browser steps

## Open
- Datasheet values came from PDF text extraction. Owner compares them once with the PDFs (links in
  `reference/datasheet_modules.json`).
- `backend/requirements.txt` pins direct dependencies only, not transitive ones.
- FastAPI's test client prints a deprecation warning about httpx. Harmless today.
