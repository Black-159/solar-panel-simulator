"""Run the validation and write docs/validation-report.md from the numbers of this run.

Only this script and the tests read reference/pvlib_reference.json. pvlib itself is not
imported: the reference file is a frozen oracle.

Run from backend/:  .venv/Scripts/python -m scripts.validate
"""

import json
import platform
import sys
from datetime import date
from pathlib import Path

import numpy as np
import scipy

from pv_engine import (
    Datasheet,
    ReferenceParameters,
    current_at_voltage,
    fit_datasheet,
    model,
    simulate,
    translate,
)

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs" / "validation-report.md"

# name -> (reference key, result attribute, unit, relative tolerance from docs/handoff.md)
QUANTITIES = {
    "Voc": ("v_oc", "v_oc_v", "V", 1e-6),
    "Isc": ("i_sc", "i_sc_a", "A", 1e-6),
    "Vmp": ("v_mp", "v_mp_v", "V", 1e-5),
    "Imp": ("i_mp", "i_mp_a", "A", 1e-5),
    "Pmax": ("p_mp", "p_max_w", "W", 1e-6),
}
CURVE_RESIDUAL_TOLERANCE_A = 1e-9
FIT_STC_TOLERANCE_REL = 1e-6
DATASHEET_800_TOLERANCE_PCT = {"Voc": 1.0, "Isc": 1.0, "Vmp": 3.0, "Imp": 3.0, "Pmax": 3.0}

# docs/handoff.md sets no tolerance for parameter-to-parameter agreement. These follow from the
# reference itself: its KC175GT fit stopped at a residual of 7e-11, so agreement beyond about
# 1e-9 is not meaningful. I0 = x*exp(-Voc/a) with Voc/a = 23 amplifies an error in a 23 times.
PARAMETER_TOLERANCE_REL = {"I_L": 1e-6, "I_0": 3e-5, "Rs": 1e-6, "Rsh": 1e-6, "a": 1e-6}


def load_reference() -> dict:
    return json.loads((ROOT / "reference/pvlib_reference.json").read_text("utf-8"))


def load_modules() -> dict:
    data = json.loads((ROOT / "reference/datasheet_modules.json").read_text("utf-8"))
    return {m["id"]: m for m in data["modules"]}


def params_from_reference(fit: dict, cells: int) -> ReferenceParameters:
    # a_ref is the fitted quantity; n is only a_ref in other units.
    n = fit["a_ref"] / (cells * model.thermal_voltage_v(fit["temp_ref"]))
    return ReferenceParameters(
        photocurrent_a=fit["I_L_ref"],
        saturation_current_a=fit["I_o_ref"],
        series_resistance_ohm=fit["R_s"],
        shunt_resistance_ohm=fit["R_sh_ref"],
        ideality_factor=n,
        cells_in_series=cells,
        alpha_sc_a_per_k=fit["alpha_sc"],
        irradiance_ref_w_m2=fit["irrad_ref"],
        t_cell_ref_c=fit["temp_ref"],
    )


def datasheet_input(m: dict) -> Datasheet:
    s = m["stc"]
    return Datasheet(
        v_oc_v=s["v_oc"],
        i_sc_a=s["i_sc"],
        v_mp_v=s["v_mp"],
        i_mp_a=s["i_mp"],
        cells_in_series=m["cells_in_series"],
        alpha_sc_a_per_k=m["alpha_sc_A_per_K"],
        beta_voc_v_per_k=m["beta_voc_V_per_K"],
    )


def solver_check() -> list[dict]:
    """Step 1: reference parameters in, operating points compared. No fitting involved."""
    reference, modules, rows = load_reference()["modules"], load_modules(), []
    for module_id, ref in reference.items():
        params = params_from_reference(ref["fit"], modules[module_id]["cells_in_series"])
        for point in ref["grid"]:
            result = simulate(params, point["g"], point["t_cell"])
            for name, (key, attribute, _, _) in QUANTITIES.items():
                expected, actual = point[key], getattr(result, attribute)
                rows.append({
                    "module": module_id, "g": point["g"], "t_cell": point["t_cell"],
                    "quantity": name, "expected": expected, "actual": actual,
                    "abs": abs(actual - expected), "rel": abs(actual / expected - 1),
                    "curve_residual": result.max_curve_residual_a, "converged": result.converged,
                })
    return rows


def curve_check() -> dict[str, float]:
    """Largest |I - I_pvlib| on the 11-point STC curve of each module, in amperes."""
    reference, modules, out = load_reference()["modules"], load_modules(), {}
    for module_id, ref in reference.items():
        params = params_from_reference(ref["fit"], modules[module_id]["cells_in_series"])
        p = translate(params, 1000, 25)
        out[module_id] = max(
            abs(current_at_voltage(p, v) - i)
            for v, i in zip(ref["iv_stc"]["v"], ref["iv_stc"]["i"], strict=True)
        )
    return out


def fit_check() -> dict[str, dict]:
    """Step 2: our estimator on the datasheet values, parameters compared with the reference."""
    reference, out = load_reference()["modules"], {}
    for module_id, m in load_modules().items():
        fit, ref = fit_datasheet(datasheet_input(m)), reference[module_id]["fit"]
        p = fit.parameters
        pairs = {
            "I_L": (p.photocurrent_a, ref["I_L_ref"], "A"),
            "I_0": (p.saturation_current_a, ref["I_o_ref"], "A"),
            "Rs": (p.series_resistance_ohm, ref["R_s"], "ohm"),
            "Rsh": (p.shunt_resistance_ohm, ref["R_sh_ref"], "ohm"),
            "a": (p.modified_ideality_v, ref["a_ref"], "V"),
        }
        out[module_id] = {"fit": fit, "parameters": pairs}
    return out


def datasheet_check() -> dict[str, dict[str, tuple[float, float]]]:
    """Our own fit at 800 W/m2 and 47 C cell temperature against the printed values."""
    out = {}
    for module_id, m in load_modules().items():
        result = simulate(fit_datasheet(datasheet_input(m)).parameters, 800, m["noct_C"])
        out[module_id] = {
            name: (m["noct_800"][key], getattr(result, attribute))
            for name, (key, attribute, _, _) in QUANTITIES.items()
        }
    return out


def _worst(rows: list[dict], quantity: str, kind: str) -> dict:
    return max((r for r in rows if r["quantity"] == quantity), key=lambda r: r[kind])


def _where(row: dict) -> str:
    return f"{short(row['module'])}, {row['g']} W/m2, {row['t_cell']} C"


def short(module_id: str) -> str:
    return module_id.removeprefix("kyocera-").upper()


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows])


def build_report() -> tuple[str, bool]:
    ref_meta, rows = load_reference(), solver_check()
    curves, fits, sheet = curve_check(), fit_check(), datasheet_check()
    ok = True

    def verdict(passed: bool) -> str:
        nonlocal ok
        ok &= bool(passed)
        return "pass" if passed else "**FAIL**"

    step1 = []
    for name, (_, _, unit, tol) in QUANTITIES.items():
        a, r = _worst(rows, name, "abs"), _worst(rows, name, "rel")
        step1.append([name, f"{a['abs']:.3e} {unit}", _where(a), f"{r['rel']:.3e}", _where(r),
                      f"{tol:.0e}", verdict(r["rel"] <= tol)])
    residual = max(r["curve_residual"] for r in rows)
    points = len(rows) // len(QUANTITIES)
    converged = sum(r["converged"] for r in rows) // len(QUANTITIES)

    detail = []
    for module_id in load_modules():
        own = [r for r in rows if r["module"] == module_id]
        detail.append([short(module_id)] + [
            f"{_worst(own, name, 'abs')['abs']:.2e} / {_worst(own, name, 'rel')['rel']:.2e}"
            for name in QUANTITIES])

    step2, stc = [], []
    for module_id, entry in fits.items():
        for name, (actual, expected, unit) in entry["parameters"].items():
            rel = abs(actual / expected - 1)
            step2.append([short(module_id), name, f"{expected:.10g} {unit}",
                          f"{actual:.10g} {unit}", f"{abs(actual - expected):.2e} {unit}",
                          f"{rel:.2e}", f"{PARAMETER_TOLERANCE_REL[name]:.0e}",
                          verdict(rel <= PARAMETER_TOLERANCE_REL[name])])
        fit = entry["fit"]
        stc.append([short(module_id), f"{fit.max_relative_residual:.2e}",
                    f"{FIT_STC_TOLERANCE_REL:.0e}",
                    verdict(fit.max_relative_residual <= FIT_STC_TOLERANCE_REL),
                    f"{fit.parameters.ideality_factor:.4f}"])

    step3 = []
    for module_id, values in sheet.items():
        for name, (expected, actual) in values.items():
            unit, tol = QUANTITIES[name][2], DATASHEET_800_TOLERANCE_PCT[name]
            pct = 100 * (actual / expected - 1)
            step3.append([short(module_id), name, f"{expected:g} {unit}", f"{actual:.3f} {unit}",
                          f"{actual - expected:+.3f} {unit}", f"{pct:+.2f} %", f"{tol:g} %",
                          verdict(abs(pct) <= tol)])

    text = f"""# Validation report

Generated by `backend/scripts/validate.py` on {date.today().isoformat()}. Do not edit by hand.

Engine: Python {platform.python_version()}, numpy {np.__version__}, scipy {scipy.__version__}.
Reference file: {ref_meta["generator"]}.

| Kind of evidence | Status |
|---|---|
| Numerical verification (same equations, independent code) | sections 1 and 2 |
| Datasheet agreement (model against printed manufacturer values) | section 3 |
| Experimental validation (model against our own measurements) | **none; the device does not exist yet** |

Sections 1 and 2 answer different questions and are not combined. Section 1 tests the solver
and the translation equations with parameters supplied from outside. Section 2 tests the
parameter estimator.

## 1. Solver check (numerical verification)

Input: the pvlib fitted parameters (`fit` blocks). Compared: {points} operating points, three modules,
50 to 1000 W/m2, 0 to 75 C cell temperature. Each maximum is searched separately, so the
absolute and the relative one can sit at different points.

{_table(["Quantity", "Max absolute error", "at", "Max relative error", "at", "Tolerance (rel.)",
         "Result"], step1)}

- Converged: {converged} of {points} points.
- Largest residual of the diode equation on any drawn curve: {residual:.2e} A
  (tolerance {CURVE_RESIDUAL_TOLERANCE_A:.0e} A): {verdict(residual <= CURVE_RESIDUAL_TOLERANCE_A)}.
- Largest current difference on the 11-point STC curves:
  {", ".join(f"{short(k)} {v:.1e} A" for k, v in curves.items())}. Information only, no tolerance is defined.

Maximum absolute (V, A, W) / relative error per module:

{_table(["Module", *QUANTITIES], detail)}

The errors are at the level of double-precision rounding. That is expected: both codes evaluate
the same closed-form translation with the same constants, and both use bracketed roots.

## 2. Fit check (numerical verification)

Input: `reference/datasheet_modules.json` (Isc, Voc, Vmp, Imp, alpha_sc, beta_voc). Compared: our
estimated parameters against the `fit` blocks.

{_table(["Module", "Parameter", "pvlib", "Ours", "Absolute error", "Relative error", "Tolerance",
         "Result"], step2)}

The handoff notes give no tolerance for this comparison. The ones above are ours: 1e-6 as for
the other fit checks, and 3e-5 for I_0, because I_0 is proportional to exp(-Voc/a) with Voc/a of
about 23, which multiplies any error in a by 23. KC175GT differs most, which is consistent
with the reference fit stopping at a residual of 7e-11 there, against 2e-12 or better for the
other two.

Forward simulation of our own fit at STC against the values that went into it, including beta_voc:

{_table(["Module", "Max relative residual", "Tolerance", "Result", "n"], stc)}

This only shows that the equations were solved. Five conditions and five unknowns always match
at STC, so it says nothing about the accuracy of the model.

## 3. Datasheet agreement at 800 W/m2 and 47 C cell temperature

Input: our own fit. The fit did not use this point, so it checks the translation equations
against printed manufacturer values.

{_table(["Module", "Quantity", "Datasheet", "Model", "Absolute error", "Relative error",
         "Tolerance", "Result"], step3)}

The model overestimates Vmp by about 2 % on all three modules, and Pmax with it. This is reported,
not tuned away. The tolerances (1 % and 3 %) were chosen after these deviations were known, so
they guard against regressions and prove nothing about accuracy. Datasheet values are rounded to
three digits, and the manufacturer allows -5/+10 % on Pmax.

## Tolerances

| Check | Tolerance | Reason |
|---|---|---|
| Voc, Isc, Pmax vs pvlib | 1e-6 relative | far above solver noise, far below any sensor |
| Vmp, Imp vs pvlib | 1e-5 relative | power is flat at the maximum, so these are less sharply defined |
| Residual on the curve | 1e-9 A | direct check of the root solver |
| Fit vs STC datasheet values | 1e-6 relative | the equations are met exactly; only solver error remains |

## Limits of this evidence

- All three modules are multicrystalline Kyocera products. Nothing here covers mono PERC, TOPCon
  or thin film.
- Outside 50 to 1000 W/m2 and 0 to 75 C the engine runs but has not been compared with anything.
- pvlib and this engine share the De Soto equations. Agreement shows correct implementation, not
  that the equations describe a real module.
- The datasheet values came from PDF text extraction and still need one comparison by eye.
"""
    return text, ok


if __name__ == "__main__":
    report, passed = build_report()
    REPORT.write_text(report, encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(report)
    sys.exit(0 if passed else 1)
