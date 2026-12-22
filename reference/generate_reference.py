"""Generate pvlib reference values (independent oracle for the test suite).

This file calls pvlib only. Do not import the project's own engine here,
otherwise the comparison stops being independent.
Needs: pvlib, numpy, scipy.   Run: python reference/generate_reference.py
"""
import json
from pathlib import Path

import numpy as np
import pvlib
import scipy
from scipy import constants

HERE = Path(__file__).parent
K_EV = constants.value("Boltzmann constant in eV/K")
GRID = [(g, t) for t in (0, 15, 25, 40, 60, 75) for g in (50, 200, 400, 600, 800, 1000)]
KEYS = ("v_oc", "i_sc", "v_mp", "i_mp", "p_mp")


def point(p, g, t):
    args = pvlib.pvsystem.calcparams_desoto(
        g, t, p["alpha_sc"], p["a_ref"], p["I_L_ref"], p["I_o_ref"], p["R_sh_ref"], p["R_s"]
    )
    r = pvlib.pvsystem.singlediode(*args, method="brentq")
    return args, {k: float(r[k]) for k in KEYS}


def fit(m):
    """Multi-start around pvlib.fit_desoto.

    One start is not enough: the default guess (Rsh_0 = 100 ohm) does not converge
    for every module here. All physical converged starts must agree.
    """
    s, ns = m["stc"], m["cells_in_series"]
    found = []
    for n0 in (0.9, 1.0, 1.1, 1.2, 1.3, 1.5):
        for rsh0 in (50, 100, 300, 1000, 5000):
            a0 = n0 * ns * K_EV * 298.15
            guess = {"a_0": a0, "Rsh_0": rsh0, "Io_0": s["i_sc"] * np.exp(-s["v_oc"] / a0)}
            try:
                p, res = pvlib.ivtools.sdm.fit_desoto(
                    s["v_mp"], s["i_mp"], s["v_oc"], s["i_sc"],
                    m["alpha_sc_A_per_K"], m["beta_voc_V_per_K"], ns, init_guess=guess,
                )
            except RuntimeError:
                continue
            if min(p["I_L_ref"], p["I_o_ref"], p["R_s"], p["R_sh_ref"], p["a_ref"]) > 0:
                found.append((float(np.max(np.abs(res.fun))), p))
    if not found:
        raise RuntimeError(f"no physical fit for {m['id']}")
    found.sort(key=lambda x: x[0])
    best = found[0][1]
    for _, p in found:
        for k in ("I_L_ref", "R_s", "R_sh_ref", "a_ref"):
            if abs(p[k] / best[k] - 1) > 1e-4:
                raise RuntimeError(f"starts disagree for {m['id']}: {k}")
    return {k: float(v) for k, v in best.items()}, found[0][0], len(found), 30


def main():
    modules = json.loads((HERE / "datasheet_modules.json").read_text(encoding="utf-8"))["modules"]
    out = {
        "generator": f"pvlib {pvlib.__version__}, numpy {np.__version__}, scipy {scipy.__version__}",
        "kind": "numerical verification reference, NOT measured data",
        "modules": {},
    }
    for m in modules:
        s = m["stc"]
        p, residual, ok, total = fit(m)
        n = p["a_ref"] / (m["cells_in_series"] * K_EV * 298.15)
        _, stc = point(p, 1000, 25)
        _, noct = point(p, 800, m["noct_C"])
        args, _ = point(p, 1000, 25)
        v = np.linspace(0, stc["v_oc"], 11)
        i = pvlib.pvsystem.i_from_v(v, *args, method="brentq")
        out["modules"][m["id"]] = {
            "fit": {**p, "ideality_n": n, "max_abs_residual": residual,
                    "starts_converged": f"{ok}/{total}"},
            "stc_error_vs_datasheet": {k: stc[k] - s[k] for k in ("v_oc", "i_sc", "v_mp", "i_mp")},
            "noct_800_model": noct,
            "noct_800_datasheet": m["noct_800"],
            "noct_800_error_pct": {k: 100 * (noct[k] / m["noct_800"][k] - 1) for k in KEYS},
            "iv_stc": {"v": v.tolist(), "i": i.tolist()},
            "grid": [{"g": g, "t_cell": t, **point(p, g, t)[1]} for g, t in GRID],
        }
    (HERE / "pvlib_reference.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for name, r in out["modules"].items():
        print(name, json.dumps(r["fit"]), json.dumps(r["stc_error_vs_datasheet"]),
              json.dumps(r["noct_800_error_pct"]), sep="\n  ")


if __name__ == "__main__":
    main()
