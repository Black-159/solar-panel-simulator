# Progress

## State
Simulator (P0), comparison features (P1), fault lab and diagnosis complete (25 Dec 2026). The next step is hardware.

## Done
- Engine: healthy panel, faults, measured curves, fingerprint, diagnosis, virtual tracer (`backend/pv_engine`)
- Reports written by scripts: against pvlib, against measured panels, simulation study for the device (`docs/`)
- FastAPI layer, React UI with three views, `start.ps1`
- P1: keep and compare curves, irradiance and temperature sweeps, CSV export
- Tests for the engine, the API and the CSV reader; GitHub Actions runs them

## Next
The I-V tracer for a 10 to 20 W panel. It writes the CSV format described in the README. What the
simulation in `docs/fault-study.md` says about its parts:

- The irradiance sensor only matters for dirt. For that it must be good to about 2 %; with 5 % a loss
  of 5 % through dirt is hardly ever seen. Every other fault is found without it.
- The load does not have to reach 0 V. Stopping at 3 V costs a few more false alarms.
- 20 points per sweep are enough. Low noise matters more, because noise causes false alarms.
- A few sweeps of the healthy panel at different irradiance are needed first. Without them the
  resistance of the cables looks like a fault.

## Open
- Leakage, dirt and shorted groups have no measured curves with a known answer yet. Measure them with
  the device: a resistor across the panel, a grey foil over it, a wire across one bypass diode.
- A harder test for false alarms exists: one year of I-V curves in three climates from NREL
  (doi 10.21948/1811521). Its site needs a browser and a login, so the script does not fetch it.
- Datasheet values came from PDF text extraction. Owner compares them once with the PDFs (links in
  `reference/datasheet_modules.json`).
- `backend/requirements.txt` pins direct dependencies only, not transitive ones.
- FastAPI's test client prints a deprecation warning about httpx. Harmless today.

## Not done
- Two faults at once other than dirt and one more, cells shaded to different depths, breakdown of a
  cell in reverse
- Saving custom panels, Turkish UI
- No automated browser tests; the UI was checked with a scripted browser by hand
