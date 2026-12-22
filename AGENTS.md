# Solar Panel I-V Simulator

Reference model and analysis tool for a physical I-V characterization device that has not been built yet.

Read before coding:
1. `docs/specification.md`: full project specification (all phases)
2. `docs/handoff.md`: verified equations, module data, known traps, tolerances
3. `PROGRESS.md`: current state

## Scope

Build one priority level per session: P0, then P1, P2, P3 (defined at the end of the specification).
Stop at the end of each level and wait for the owner. This overrides "work autonomously to the end" in the specification.

P0 is done when:
- the engine passes tests against `reference/pvlib_reference.json` within the tolerances in `docs/handoff.md`
- the UI opens with a real module loaded and I-V / P-V curves drawn, with working irradiance and cell temperature controls
- backend tests, ruff, frontend lint and frontend build pass
- the app was started from the documented script and checked in a browser
- `docs/validation-report.md` holds numbers produced by an actual run

## Rules

- Write only inside this folder. Never touch the sibling projects in `C:\dev`.
- Python packages go in `backend/.venv`, never global.
- The engine imports neither FastAPI nor pvlib. pvlib is a dev/test dependency only.
- Never edit files in `reference/` or loosen a tolerance to make a test pass. If a reference looks wrong, stop and say why.
- Label every number as numerical verification, datasheet agreement or experimental validation. There is no experimental validation yet.
- Function and field names carry units where ambiguous (`t_cell_c`, `irradiance_w_m2`). Say "cell temperature", never just "temperature".
- Code and technical docs in English. User guide and delivery report in Turkish.
- Commit locally after each working step. Do not push.
- The owner is an EEE student who must defend this project in interviews: comment the reason behind numerical choices, not the syntax.
- Never commit passwords, API keys, tokens or `.env` files.
- Append every new decision to `docs/decisions.md`: date, decision, reason, source file.

## Environment

Windows 11, PowerShell. Check `python --version` and `node --version` first; if either is missing, tell the owner instead of installing it system-wide.
