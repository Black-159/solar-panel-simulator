# Decisions

One line per decision, oldest first. Append new ones at the end; do not rewrite old ones.
Format: date | decision | reason | source file. If no reason was recorded, say so.

- 2026-12-22 | The reference generator calls pvlib only and never imports our engine | otherwise the comparison stops being independent | `reference/generate_reference.py`
- 2026-12-22 | beta_voc is the fifth fitting condition; without it, n is labelled as an assumption | four datasheet values do not fix five parameters | `docs/handoff.md`
- 2026-12-22 | A fitted n slightly below 1 gives a warning, not a rejection | it is a product of the fit, not a physical claim | `docs/handoff.md`
- 2026-12-22 | Zero irradiance is a separate branch; fill factor and efficiency are null | they are undefined there, and pvlib's scalar call raises ZeroDivisionError | `docs/handoff.md`
- 2026-12-22 | The Vmp overestimate of about 2 % is reported, not tuned away | no reason recorded beyond the instruction itself | `docs/handoff.md`
- 2026-12-22 | Curves are computed with the diode voltage as the parameter | I and V become explicit, so drawing the curve needs no root solve | `docs/mathematical-model.md`
- 2026-12-22 | The MPP is found as a root of dP/dVd, not by minimising -P | power is flat at the maximum, so a minimiser loses half the digits | `docs/mathematical-model.md`
- 2026-12-22 | The estimator uses two nested bracketed roots instead of a five-equation Newton-type solve | no initial guess is needed; pvlib's default guess fails on some of these modules | `docs/mathematical-model.md`
- 2026-12-22 | beta_voc is imposed over a 2 K step | pvlib uses the same step, so the fits are comparable | `backend/pv_engine/estimator.py`
- 2026-12-22 | Fitted parameters are compared with pvlib at 1e-6 relative, I_0 at 3e-5 | the handoff set no tolerance; I_0 multiplies an error in a by about 23 | `backend/scripts/validate.py`
- 2026-12-22 | Chart axes keep the scale of the panel at STC | rescaling to every curve would hide the change being studied | `frontend/src/App.tsx`
- 2026-12-22 | After an error the UI clears the old results | the screen must not show numbers that do not belong to the inputs | `frontend/src/api.ts`
- 2026-12-22 | Plotly's upload-to-cloud button is removed | the application stays local | `frontend/src/CurveChart.tsx`
