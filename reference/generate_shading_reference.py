"""Build reference/shading_reference.json with pvlib only (never with our own engine).

Each cell voltage comes from pvlib.pvsystem.v_from_i. Only the wiring is written out here: cells
in a group add up, the bypass diode clamps the group, the groups add up. A cell that carries more
than its photocurrent is reverse biased and gets the reverse leakage as its shunt.

Run:  python reference/generate_shading_reference.py   (needs requirements-dev.txt)
"""

import json
from pathlib import Path

import numpy as np
import pvlib
from scipy.optimize import minimize_scalar

HERE = Path(__file__).resolve().parent
LEAKAGE_PER_V, BYPASS_V = 0.0066, 0.5
EG_REF, DEG_DT = 1.121, -0.0002677

CASES = [  # module, W/m2, C, bypass diodes, shaded groups, shaded cells, fraction, series, leak
    ("kyocera-kc200gt", 1000, 25, 3, 1, 1, 0.5, 0.0, None),
    ("kyocera-kc200gt", 800, 47, 3, 1, 1, 0.2, 0.0, None),
    ("kyocera-kc200gt", 1000, 25, 3, 2, 4, 0.75, 0.0, None),
    ("kyocera-kc200gt", 600, 60, 3, 3, 1, 0.35, 0.0, None),
    ("kyocera-kc200gt", 1000, 25, 3, 1, 18, 0.6, 0.4, 80.0),
    ("kyocera-kc50t", 1000, 25, 2, 1, 1, 0.9, 0.0, None),
    ("kyocera-kc50t", 400, 15, 0, 1, 1, 0.3, 0.0, None),
    ("kyocera-kc50t", 900, 50, 2, 1, 2, 0.45, 1.0, None),
]


def string_voltage(i, fit, cells, case):
    _, g, t, diodes, shaded_groups, shaded_cells, fraction, _, _ = case

    def cell(irradiance):
        il, i0, rs, rsh, a = pvlib.pvsystem.calcparams_desoto(
            irradiance, t, fit["alpha_sc"], fit["a_ref"], fit["I_L_ref"], fit["I_o_ref"],
            fit["R_sh_ref"], fit["R_s"], EgRef=EG_REF, dEgdT=DEG_DT)
        reverse = 1 / (LEAKAGE_PER_V * fit["I_L_ref"])
        shunt = np.where(i > il, reverse, rsh / cells)
        return pvlib.pvsystem.v_from_i(i, il, i0, rs / cells, shunt, a / cells, method="lambertw")

    groups = max(1, diodes)
    size = cells // groups
    bright, dark = cell(g), cell(g * (1 - fraction))
    clamp = -BYPASS_V if diodes else -np.inf
    clean = np.maximum(size * bright, clamp)
    shaded = np.maximum((size - shaded_cells) * bright + shaded_cells * dark, clamp)
    return (groups - shaded_groups) * clean + shaded_groups * shaded


def main():
    fits = json.loads((HERE / "pvlib_reference.json").read_text("utf-8"))["modules"]
    modules = json.loads((HERE / "datasheet_modules.json").read_text("utf-8"))["modules"]
    cells = {m["id"]: m["cells_in_series"] for m in modules}
    out = []
    for case in CASES:
        name, g, t, diodes, shaded_groups, shaded_cells, fraction, series, leak = case
        fit = fits[name]["fit"]

        def terminal(i, fit=fit, case=case, name=name, series=series, leak=leak):
            v = string_voltage(np.atleast_1d(i).astype(float), fit, cells[name], case)
            i_out = i - (v / leak if leak else 0.0)
            return v - i_out * series, i_out

        top = fit["I_L_ref"] * g / 1000 * 0.9999
        v, i_out = terminal(np.linspace(0.02 * top, 0.98 * top, 25))
        dense = np.linspace(0, top, 200001)
        p = np.multiply(*terminal(dense))
        k = int(np.argmax(p))
        best = minimize_scalar(lambda x: -float(np.multiply(*terminal(x))[0]),
                               bounds=(dense[max(k - 2, 0)], dense[k + 2]), method="bounded",
                               options={"xatol": 1e-12})
        inner = (p[1:-1] > p[:-2]) & (p[1:-1] >= p[2:])
        out.append({
            "module": name, "g": g, "t_cell": t, "bypass_diodes": diodes,
            "shaded_groups": shaded_groups, "shaded_cells": shaded_cells, "fraction": fraction,
            "series_ohm": series, "leak_ohm": leak, "v": v.tolist(), "i": i_out.tolist(),
            "p_max": -best.fun, "peaks": sorted(p[1:-1][inner].tolist(), reverse=True),
        })
    (HERE / "shading_reference.json").write_text(json.dumps({
        "generator": f"pvlib {pvlib.__version__}, numpy {np.__version__}",
        "reverse_leakage_per_v": LEAKAGE_PER_V, "bypass_drop_v": BYPASS_V, "cases": out,
    }, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
