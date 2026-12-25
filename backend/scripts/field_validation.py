"""Run the engine on measurements of real panels and write docs/field-validation.md.

The measurements were made and published by others under CC BY 4.0 (see SOURCES). They are
downloaded once into data/field, about 53 MB that git ignores, and checked against the published
MD5 sums. Nothing in this script tunes the engine; the few numbers the engine took from this data
are listed in the report.

Run from backend/:  .venv/Scripts/python -m scripts.field_validation [--fixture]
"""

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from collections import Counter
from dataclasses import replace
from datetime import date
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from scipy.io import loadmat
from scipy.optimize import least_squares

from pv_engine import (
    Datasheet,
    Layout,
    MeasuredCurve,
    ReferenceParameters,
    diagnose,
    fit_datasheet,
    fit_fingerprint,
    simulate,
)

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "docs" / "field-validation.md"
FIXTURE = ROOT / "reference" / "field_curves.json"

SOURCES = {
    "tampere": {
        "url": "https://zenodo.org/api/records/20472706/files/Current-voltage%20curve%20data.zip/content",
        "md5": "943c775ae7cc0d3d825d3bc393ed5458", "archive": "curves.zip",
        "expect": "NAPS_NP190GK_2023-08-26_300curves.mat", "doi": "10.5281/zenodo.20472706",
        "credit": "K. Lappalainen, H. Kalliojärvi, M. Talvi, M. Piliougine (2026), Photovoltaic "
                  "module current-voltage curve data from OptimalPV project",
    },
    "yocasol": {
        "url": "https://zenodo.org/api/records/4781151/files/dataset.zip/content",
        "md5": "ba01c4b04bab4f2b0484c10386f8d51b", "archive": "dataset.zip",
        "expect": "dataset.mat", "doi": "10.5281/zenodo.4781151",
        "credit": "M. Piliougine, G. Spagnuolo (2021), Mismatching and partial shading "
                  "identification in photovoltaic arrays by an artificial neural network ensemble "
                  "(dataset)",
    },
    "tecnalia": {
        "url": "https://zenodo.org/api/records/18306410/files/TECNALIA.rar/content",
        "md5": "15daed06b32f5debc9f3d81f0afe31d4", "archive": "TECNALIA.rar",
        "expect": "data_JaSolar3.csv", "doi": "10.5281/zenodo.18306410",
        "credit": "J. D. Santos et al. (2026), A photovoltaic performance dataset for the "
                  "benchmarking of failure detection and diagnosis algorithms",
    },
}

# Values printed in Electric_information_TECNALIA.csv of the data set. The other two old modules,
# Atersa and Photowatt, are missing here: our estimator refuses their printed values, which would
# need a negative shunt resistance.
OUTDOOR = {
    "JaSolar3": Datasheet(40.53, 9.98, 33.16, 9.50, 60, 0.0006 * 9.98, -0.003 * 40.53),
    "TrinaSolar": Datasheet(44.50, 5.40, 37.50, 4.95, 72, 0.0005 * 5.40, -0.0035 * 44.50),
    "NingboSolar": Datasheet(44.00, 5.48, 35.20, 4.96, 72, 0.0005 * 5.48, -0.0035 * 44.00),
}
BANDS = [(100, 300), (300, 600), (600, 900), (900, 1300)]

# Starting points for the fingerprints. Only cells_in_series and alpha_sc survive the fit; curves
# do not determine alpha, so it is set to 0.06 %/K, a usual value for polycrystalline silicon.
NAPS_START = ReferenceParameters(8.02, 1e-9, 0.4, 200.0, 1.1, 54, 0.0006 * 8.02)
YOCASOL_START = ReferenceParameters(8.68, 1e-9, 0.35, 200.0, 1.1, 54, 0.0006 * 8.68)
THREE_DIODES = Layout(bypass_diodes=3)

NAPS_HEALTHY = "NAPS_NP190GK_2023-08-26_300curves"
NAPS_FILES = [  # file, added resistance in ohm
    ("NAPS_NP190GK_2023-08-26_300curves", 0.0),
    ("NAPS_NP190GK_2023-08-26_100curves", 0.0),
    ("NAPS_NP190GK_2023-08-26_100curves_2", 0.0),
    ("NAPS_NP190GK_2023-08-26_100curves_3", 0.0),
    ("NAPS_NP190GK_2023-08-09_100curves_022Ohm", 0.22),
    ("NAPS_NP190GK_2023-08-10_100curves_022Ohm", 0.22),
    ("NAPS_NP190GK_2023-08-14_100curves_047Ohm", 0.47),
    ("NAPS_NP190GK_2023-08-16_100curves_069Ohm", 0.69),
]

# Healthy panels of other makes, all with 36 cells. (label, starting Isc, file for the
# fingerprint, files to judge)
OTHERS = [
    ("ISOFOTON I-53, 53 W mono", 3.3, "ISOFOTON_I-53_2017-06-29_90curves",
     ["ISOFOTON_I-53_2017-06-29_90curves"]),
    ("ISOFOTON ISF-145, 145 W mono", 8.6, "ISOFOTON_ISF-145_2014-06-14_150curves",
     ["ISOFOTON_ISF-145_2014-06-14_150curves", "ISOFOTON_ISF-145_2014-06-11_20curves"]),
    ("Kyocera KD140GH-2PU, 140 W poly", 8.7, "KYOCERA_KD140GH-2PU_2015-02-06_100curves",
     ["KYOCERA_KD140GH-2PU_2015-02-06_100curves"]),
]


def _find(folder: Path, name: str) -> Path | None:
    return next(iter(sorted(folder.rglob(name))), None)


def fetch(data: Path, name: str) -> Path:
    """Folder with the unpacked source; downloads and unpacks it the first time."""
    source, folder = SOURCES[name], data / name
    if _find(folder, source["expect"]):
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / source["archive"]
    if not archive.exists():
        print(f"Downloading {source['doi']} ...", file=sys.stderr)
        with urllib.request.urlopen(source["url"], timeout=120) as r, archive.open("wb") as out:
            shutil.copyfileobj(r, out)
    if hashlib.md5(archive.read_bytes()).hexdigest() != source["md5"]:
        archive.unlink()
        raise SystemExit(f"{archive.name}: checksum differs from the published one; deleted")
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(folder)
    else:
        # The tar of Windows 11 and bsdtar read RAR files, GNU tar does not.
        for tool in (["tar", "-xf"], ["bsdtar", "-xf"], ["7z", "x", "-y"], ["unrar", "x"]):
            if shutil.which(tool[0]):
                subprocess.run([*tool, archive.name], cwd=folder, capture_output=True, check=False)
            if _find(folder, source["expect"]):
                break
        else:
            raise SystemExit(f"Unpack {archive} by hand into {folder}, then run this again")
    return folder


def _distinct(curves: list[MeasuredCurve]) -> list[MeasuredCurve]:
    """Every curve once. Of the 1000 mismatched curves in the Yocasol set only 341 differ."""
    seen: dict[bytes, MeasuredCurve] = {}
    for c in curves:
        seen.setdefault(c.voltage_v.tobytes() + c.current_a.tobytes(), c)
    return list(seen.values())


def naps_curves(folder: Path, name: str) -> list[MeasuredCurve]:
    d = loadmat(_find(folder, f"{name}.mat"))["data"][0, 0]

    def rows(x: np.ndarray):  # one matrix (Tampere) or one array of its own per curve (Málaga)
        return [c.ravel() for c in x.ravel()] if x.dtype == object else x

    return _distinct([
        MeasuredCurve(v, i, float(np.squeeze(g)), float(np.squeeze(t)))
        for v, i, g, t in zip(
            rows(d["Voltage"]), rows(d["Current"]), d["Irradiance"].ravel(),
            d["Temperature"].ravel(), strict=True,
        )
    ])


def yocasol_curves(folder: Path) -> tuple[list[MeasuredCurve], list[MeasuredCurve]]:
    d = loadmat(_find(folder, "dataset.mat"), squeeze_me=True)
    return tuple(
        _distinct([MeasuredCurve(c[:, 0], c[:, 1]) for c in d[key]])
        for key in ("full_curvesOk_experimental", "full_curvesSh_experimental")
    )


def naps_fingerprint_picks(curves: list[MeasuredCurve]) -> list[int]:
    light = np.array([c.irradiance_w_m2 for c in curves])
    return sorted({int(np.argmin(np.abs(light - g))) for g in (250, 350, 500, 650, 800, 950)})


def yocasol_fingerprint_picks(curves: list[MeasuredCurve]) -> list[int]:
    order = np.argsort([np.median(c.current_a[:10]) for c in curves])
    return sorted(int(k) for k in order[np.linspace(20, len(curves) - 21, 8).astype(int)])


def _job(args) -> dict:
    curve, parameters, layout = args
    r = diagnose(curve, parameters, layout)
    shade = r.best.fault.shade
    return {
        "verdict": r.verdict, "name": r.best.name, "severity": r.best.severity,
        "misfit": r.best.misfit, "loss": r.best.power_loss,
        "groups": shade.groups if shade else 0,
        "leakage": r.best.layout.reverse_leakage_per_v, "isc": float(curve.current_a.max()),
    }


def steady_readings(folder: Path, module: str) -> dict:
    """Readings in steady light, each I-V sweep once.

    The logger of this set hangs at times and writes the last sweep again for hours, even at
    night. A filter for steady light would collect exactly those rows, so only the first row of
    every sweep counts.
    """
    with _find(folder, f"data_{module}.csv").open(encoding="utf-8") as f:
        head, *rows = csv.reader(f, delimiter=";")

    def column(name: str) -> np.ndarray:
        k = head.index(name)
        return np.array([float(r[k]) if r[k] not in ("", "nan") else np.nan for r in rows])

    g, t = column("Front GPOA (W/m²)"), column("Temp. Mod (°C)")
    points = np.array([column("Voc(A)"), column("Isc(A)"),  # sic: the header says A
                       column("Vmpp(V)"), column("Impp(A)")])
    with np.errstate(divide="ignore", invalid="ignore"):
        before = np.abs(np.diff(g, prepend=np.nan)) / g
        after = np.abs(np.diff(g, append=np.nan)) / g
    complete = np.all(np.isfinite(points) & (points > 0), axis=0) & (t > -50) & (g >= 100)
    first = np.zeros(g.size, dtype=bool)
    first[np.unique(np.round(points, 6), axis=1, return_index=True)[1]] = True
    # The curve and the irradiance are not read at the same second, so passing clouds are out.
    keep = complete & first & (before < 0.02) & (after < 0.02)
    return {
        "g": g[keep], "t": t[keep], "points": points[:, keep], "complete": int(complete.sum()),
        "repeated": int((complete & ~first).sum()), "first": rows[0][0][:10],
        "last": rows[-1][0][:10],
    }


def _points(r) -> np.ndarray:
    return np.array([r.v_oc_v, r.i_sc_a, r.v_mp_v, r.i_mp_a])


def _by_light(g: np.ndarray, values: np.ndarray) -> list[tuple[int, int, int, np.ndarray]]:
    bands = [(low, high, (g >= low) & (g < high)) for low, high in BANDS]
    return [(low, high, int(m.sum()), np.median(values[m], axis=0)) for low, high, m in bands]


def outdoor_year(folder: Path) -> dict:
    """Datasheet-only model against a new module of the TECNALIA set."""
    data, ref = steady_readings(folder, "JaSolar3"), fit_datasheet(OUTDOOR["JaSolar3"]).parameters
    errors = []
    for g, t, measured in zip(data["g"], data["t"], data["points"].T, strict=True):
        r = simulate(ref, g, t, curve_points=2)
        ratio = np.append(_points(r) / measured, r.p_max_w / (measured[2] * measured[3]))
        errors.append(100 * (ratio - 1))
    errors = np.array(errors)
    names = ("Voc", "Isc", "Vmp", "Imp", "Pmax")
    return {
        **data, "used": len(errors), "names": names,
        "error": {n: np.percentile(errors[:, k], (50, 5, 95)) for k, n in enumerate(names)},
        "by_light": _by_light(data["g"], errors),
    }


def _two_numbers(args) -> tuple[float, float]:
    """Light missing and extra series resistance that explain one reading of Voc, Isc, Vmp, Imp.

    Both may come out negative, so a healthy module scatters around zero.
    """
    ref, g, t, measured = args

    def residuals(x):
        changed = replace(ref, series_resistance_ohm=max(ref.series_resistance_ohm + x[1], 0.0))
        r = simulate(changed, g * (1 - x[0]), t + 2 * x[2], curve_points=2)
        return np.append((_points(r) / measured - 1) / 0.01, x[2])  # temperature known to 2 K

    return tuple(least_squares(residuals, [0.0, 0.05, 0.0], x_scale=[0.05, 0.2, 1.0]).x[:2])


def known_defects(folder: Path, pool) -> dict:
    out = {}
    for module, sheet in OUTDOOR.items():
        data, ref = steady_readings(folder, module), fit_datasheet(sheet).parameters
        jobs = zip([ref] * data["g"].size, data["g"], data["t"], data["points"].T, strict=True)
        found = np.array(pool.map(_two_numbers, jobs, chunksize=16))
        out[module] = {"n": len(found), "all": np.percentile(found, (50, 5, 95), axis=0),
                       "by_light": _by_light(data["g"], found)}
    return out


def added_resistance(folder: Path, pool) -> dict:
    curves = naps_curves(folder, NAPS_HEALTHY)
    picks = naps_fingerprint_picks(curves)
    mark = fit_fingerprint([curves[k] for k in picks], NAPS_START)
    files = []
    for name, truth in NAPS_FILES:
        test = naps_curves(folder, name)
        if name == NAPS_HEALTHY:
            test = [c for k, c in enumerate(test) if k not in picks]
        out = pool.map(_job, [(c, mark.parameters, THREE_DIODES) for c in test], chunksize=8)
        want = ("fault", "bad_connection") if truth else ("healthy", "healthy")
        found = np.array([o["severity"] for o in out])
        files.append({
            "file": name, "truth": truth, "curves": len(test),
            "right": sum((o["verdict"], o["name"]) == want for o in out),
            "found": float(found.mean()), "spread": float(found.std()),
            "misfit": float(np.median([o["misfit"] for o in out])),
        })
    return {"mark": mark, "picks": picks, "files": files}


def other_makes(folder: Path, pool) -> list[dict]:
    out = []
    for label, isc, source, tests in OTHERS:
        curves = {name: naps_curves(folder, name) for name in tests}
        picks = np.linspace(0, len(curves[source]) - 1, 6).astype(int)
        start = ReferenceParameters(isc, 1e-9, 0.2, 200.0, 1.1, 36, 0.0006 * isc)
        mark = fit_fingerprint([curves[source][k] for k in picks], start)
        test = [c for name in tests for k, c in enumerate(curves[name])
                if name != source or k not in picks]
        rows = pool.map(_job, [(c, mark.parameters, Layout(2)) for c in test], chunksize=8)
        light = [c.irradiance_w_m2 for c in test]
        out.append({
            "label": label, "curves": len(test), "light": (min(light), max(light)),
            "right": sum(r["verdict"] == "healthy" for r in rows),
            "misfit": 100 * mark.misfit_relative,
        })
    return out


def shade(folder: Path, pool) -> dict:
    healthy, shaded = yocasol_curves(folder)
    picks = yocasol_fingerprint_picks(healthy)
    mark = fit_fingerprint([healthy[k] for k in picks], YOCASOL_START)
    out = {}
    rest = [c for k, c in enumerate(healthy) if k not in picks]
    for name, test in (("healthy", rest), ("shade", shaded)):
        rows = pool.map(_job, [(c, mark.parameters, THREE_DIODES) for c in test], chunksize=16)

        def spread(key: str, rows=rows) -> np.ndarray:
            return np.percentile([r[key] for r in rows], (50, 5, 95))

        wrong = [k for k, r in enumerate(rows)
                 if r["name"] != name or r["verdict"] == "unexplained"]
        out[name] = {
            "curves": len(test),
            "verdicts": Counter(f"{r['verdict']}: {r['name']}" for r in rows),
            "right": len(rows) - len(wrong), "wrong": wrong,
            "wrong_loss": [rows[k]["loss"] for k in wrong],
            "misfit": spread("misfit"), "severity": spread("severity"),
            "leakage": spread("leakage"), "groups": Counter(r["groups"] for r in rows),
            "isc_by_groups": {n: float(np.median([r["isc"] for r in rows if r["groups"] == n]))
                              for n in {r["groups"] for r in rows}},
        }
    return {"mark": mark, "picks": picks, **out}


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in rows])


def _parameters_line(mark) -> str:
    p = mark.parameters
    return (
        f"IL {p.photocurrent_a:.3f} A, I0 {p.saturation_current_a:.2e} A, Rs "
        f"{p.series_resistance_ohm:.3f} ohm, Rsh {p.shunt_resistance_ohm:.0f} ohm, n "
        f"{p.ideality_factor:.3f}; misfit {100 * mark.misfit_relative:.2f} % of Isc (rms)"
    )


def build_report(year: dict, defects: dict, resistance: dict, others: list[dict],
                 dark: dict) -> str:
    names = year["names"]
    overall = [[n, f"{m:+.1f} %", f"{low:+.1f} to {high:+.1f} %"]
               for n, (m, low, high) in year["error"].items()]
    by_light = [[f"{low} to {high}", str(n), *(f"{x:+.1f} %" for x in median)]
                for low, high, n, median in year["by_light"]]
    pmax_band = max(abs(x) for x in year["error"]["Pmax"][1:])

    documented = {
        "JaSolar3": ("JA Solar, new", "none"),
        "TrinaSolar": ("Trina Solar, from a PV plant", "corrosion of the internal circuit"),
        "NingboSolar": ("Ningbo Solar, from a PV plant", "yellowing, broken interconnect ribbon"),
    }
    defect_rows, defect_light = [], []
    for module, (label, truth) in documented.items():
        d = defects[module]
        (light, rs), (light_low, rs_low), (light_high, rs_high) = d["all"]
        defect_rows.append([
            label, truth, f"{100 * light:.1f} % ({100 * light_low:.1f} to {100 * light_high:.1f})",
            f"{rs:+.2f} ohm ({rs_low:+.2f} to {rs_high:+.2f})",
        ])
        defect_light.append([label, *(f"{median[1]:+.2f}" for *_, median in d["by_light"])])
    corroded = defects["TrinaSolar"]["all"][0]
    yellowed = defects["NingboSolar"]["all"][0]

    rows, healthy, added = [], [], []
    for f in resistance["files"]:
        (added if f["truth"] else healthy).append(f)
        rows.append([
            f["file"][13:23] + (" (" + f["file"][24:] + ")"),
            f"{f['truth']:.2f}" if f["truth"] else "none",
            f"{f['found']:.3f} ± {f['spread']:.3f}" if f["truth"] else "none",
            f"{f['right']} of {f['curves']}", f"{f['misfit']:.2f}",
        ])
    n_added, ok_added = (sum(f[k] for f in added) for k in ("curves", "right"))
    offsets = [f["found"] - f["truth"] for f in added]

    h, s = dark["healthy"], dark["shade"]
    verdicts = [[label, str(d["curves"]), str(d["right"]),
                 ", ".join(f"{k} {v}" for k, v in d["verdicts"].most_common()),
                 f"{d['misfit'][0]:.2f} / {d['misfit'][2]:.2f}"]
                for label, d in (("normal", h), ("mismatched", s))]
    word = {0: "none", 1: "one", 2: "two", 3: "three"}
    groups = ", ".join(f"{word[k]} {v} times (median Isc {s['isc_by_groups'][k]:.1f} A)"
                       for k, v in sorted(s["groups"].items()))

    other_rows = [[o["label"], f"{o['light'][0]:.0f} to {o['light'][1]:.0f}",
                   f"{o['right']} of {o['curves']}", f"{o['misfit']:.2f} %"] for o in others]
    clean = [(f["right"], f["curves"]) for f in healthy] + [(h["right"], h["curves"])]
    clean += [(o["right"], o["curves"]) for o in others]
    n_clean, alarms = sum(n for _, n in clean), sum(n - ok for ok, n in clean)
    credits = "\n".join(f"- {v['credit']}. https://doi.org/{v['doi']}, CC BY 4.0."
                        for v in SOURCES.values())

    return f"""# Field validation

Generated by `backend/scripts/field_validation.py` on {date.today().isoformat()}. Do not edit by hand.

The engine against measurements of real panels. **All measurements were made and published by
other groups**; our own device does not exist yet.

| Question | Data | Answer |
|---|---|---|
| Does a model built from the datasheet alone predict a new panel outdoors? | {year['used']} readings in nine months | Pmax within {pmax_band:.1f} % for 90 % of them |
| Does it see defects that the authors had documented? | 2 old modules, {defects['TrinaSolar']['n']} readings each | corroded one: {corroded[1]:.2f} ohm extra in series; yellowed one: {100 * yellowed[0]:.0f} % less light, no extra resistance |
| Does the diagnosis find a bad connection and its size? | {n_added} curves | {ok_added} found, {min(offsets):+.2f} to {max(offsets):+.2f} ohm off |
| Does it find shade? | {s['curves']} curves | {s['right']} found |
| How often does it blame a healthy panel? | {n_clean} curves of {2 + len(others)} panels | {alarms} times |

## 1. Datasheet model against nine months outdoors

Panel: JA Solar JAM60S01-315/PR (mono PERC, 60 cells) on a roof in Bilbao, {year['first']} to
{year['last']}. The model knows the four STC values and two temperature coefficients from the
datasheet and has never seen this data. Inputs: measured irradiance in the plane of the panel and
module temperature ({year['t'].min():.0f} to {year['t'].max():.0f} °C).

Which readings count: {year['complete']} are complete and above 100 W/m². In {year['repeated']} of them the logger only
repeated an earlier sweep, sometimes for hours, so every sweep counts once. Of the rest, the {year['used']}
with steady light are used (less than 2 % change to the row before and after), because the curve and
the irradiance were not read at the same second.

Error of the model, (model / measured − 1):

{_table(["", "Median", "90 % of readings"], overall)}

Median error by irradiance:

{_table(["W/m²", "Readings", *names], by_light)}

The back of a module is usually taken as 3 K cooler than its cells in full sun. The temperature is
used here as measured; correcting it would lower the modelled Voc and Pmax by about 1 %.

This module (JASolar3) was new. The authors also used it with resistor boxes attached; nothing in
these nine months looks like one.

## 2. Two old modules with known defects

The same data set has modules taken from Spanish PV plants. The authors examined them by eye and by
electroluminescence and name their defects on their conference poster. The files hold only Voc, Isc,
Vmp and Imp, which is not enough for the full diagnosis. So each steady reading gets just two
numbers: how much light is missing against the datasheet, and how much series resistance has been
added. Median, and 90 % of readings in brackets:

{_table(["Module", "Defects found by the authors", "Light missing", "Extra series resistance"], defect_rows)}

Extra series resistance in ohm by irradiance. A real resistance is the same in every light:

{_table(["W/m²", *(f"{low} to {high}" for low, high in BANDS)], defect_light)}

- Corrosion shows up as series resistance, and yellowing as missing light, as they should.
- Below 300 W/m² even the new module seems to have some extra resistance. There the current is too
  small to measure it, and the error of the model dominates.
- The broken ribbon does not show in these four numbers.
- The comparison is with the printed values, not with the same module when it was new. Power is
  allowed to differ from the label by 3 %, and dirt on the glass counts as missing light as well.

## 3. A known resistor in series

Panel: NAPS NP190GK (polycrystalline, 54 cells, 3 bypass diodes), Tampere University. The authors
put resistors of 0.22, 0.47 and 0.69 ohm in series with the panel, which is what a corroded
connector does. The engine got the fingerprint of the healthy panel from {len(resistance['picks'])} curves of one file and was
then asked about every other curve. Fingerprint, with the cables included: {_parameters_line(resistance['mark'])}.

{_table(["Day (file)", "Added (ohm)", "Found (ohm)", "Right verdict", "Misfit"], rows)}

- Misfit is in units of the expected error, which is 0.4 % of Isc and 0.1 % of Voc. About 1 is as
  good as the model gets.
- The leads and contacts of the added resistor are part of what is measured, so a small positive
  difference is no surprise.
- The published 1.47 ohm file holds one point per curve instead of 4000 and could not be used.

## 4. Shade

Panel: Yocasol, 54 polycrystalline cells, 3 bypass diodes, published by the University of Salerno:
1000 curves measured in normal operation and 1000 under "mismatched operating conditions", which the
file calls Sh, as in shaded. Only {s['curves']} of the mismatched curves are different, the rest are exact copies,
so each counts once. The set has **no irradiance or temperature**, so the engine worked without both.
Fingerprint from {len(dark['picks'])} normal curves ({_parameters_line(dark['mark'])}).

{_table(["Label", "Curves", "Right", "Verdicts", "Misfit (median / 95 %)"], verdicts)}

- The false alarms claim a loss of {100 * min(h['wrong_loss']):.1f} to {100 * max(h['wrong_loss']):.1f} % of the power, just above the 2 % that a report needs.
- Depth of the shade found: {100 * s['severity'][0]:.0f} % (90 % of curves: {100 * s['severity'][1]:.0f} to {100 * s['severity'][2]:.0f} %). The true depth is not published.
- Number of shaded groups found: {groups}.
  The step in the curves points to one group; in weak light the engine sometimes says more.
- Leakage of the shaded cell: {100 * s['leakage'][0]:.2f} % of the photocurrent per volt (90 % of curves:
  {100 * s['leakage'][1]:.2f} to {100 * s['leakage'][2]:.2f}).
- This shade is deep and always similar, so it is an easy test. It says nothing about the
  shallowest shade the method can see; [the fault study](fault-study.md) estimates that by simulation.

## 5. Healthy panels of other makes

Three modules with 36 cells. The curves of each were taken in nearly constant light, so this checks
for false alarms and nothing else. Fingerprint from 6 curves, all others judged. For the ISF-145,
the 20 curves of another day are among those judged.

{_table(["Panel", "W/m²", "Judged healthy", "Misfit of the fingerprint"], other_rows)}

## What the engine took from this data

- The typical misfit of a healthy panel, 0.4 % of Isc (`MODEL_ERROR_CURRENT`), sections 3 and 4.
- The leakage of a shaded cell (`REVERSE_LEAKAGE_PER_V`), section 4. It is only a starting value; the
  diagnosis fits it to each curve.
- The smallest power loss worth reporting, 2 % (`MIN_POWER_LOSS`), above the noise of the healthy
  curves in sections 3 and 4.

These three were set with a sample of the same curves in view, so sections 3 and 4 are not a blind
test of them. Nothing in the engine was set with the data of sections 1, 2 and 5.

## Not covered

- No published curves with a known leak, with a known amount of dirt or with a shorted bypass diode
  were found under an open licence. Those faults rest on simulation only.
- No measured curve here has two faults at once. Dirt together with another fault is tested by
  simulation in [the fault study](fault-study.md).
- The smallest panel here has 53 W. A 10 to 20 W panel has smaller currents and relatively more noise.

## Sources

{credits}
- Defects of the modules in section 2: poster of the same authors, https://doi.org/10.5281/zenodo.18326501.

Sensors and conditions are described in the README files of these records.
"""


def write_fixture(folders: dict[str, Path]) -> None:
    """A few thinned curves for the tests and the examples in the interface."""
    def pack(curve: MeasuredCurve) -> dict:
        v, i = curve.thinned(80)
        out = {"v": [round(float(x), 4) for x in v], "i": [round(float(x), 4) for x in i]}
        if curve.irradiance_w_m2 is not None:
            out |= {"g": round(curve.irradiance_w_m2, 1), "t": round(curve.t_cell_c, 2)}
        return out

    def start(p: ReferenceParameters) -> dict:
        return {key: getattr(p, key) for key in (
            "photocurrent_a", "saturation_current_a", "series_resistance_ohm",
            "shunt_resistance_ohm", "ideality_factor")}

    naps = {name: naps_curves(folders["tampere"], name) for name, _ in NAPS_FILES}
    healthy, shaded = yocasol_curves(folders["yocasol"])
    normal = yocasol_fingerprint_picks(healthy)
    data = {
        "note": "Curves of real panels measured by others, thinned to at most 80 averaged points. "
                "Written by backend/scripts/field_validation.py --fixture.",
        "sets": [
            {
                "id": "naps", "panel": "NAPS NP190GK, 54 polycrystalline cells",
                "cells_in_series": 54, "bypass_diodes": 3,
                "alpha_sc_a_per_k": NAPS_START.alpha_sc_a_per_k, "start": start(NAPS_START),
                "credit": SOURCES["tampere"]["credit"], "doi": SOURCES["tampere"]["doi"],
                "licence": "CC BY 4.0",
                "healthy": [pack(naps[NAPS_HEALTHY][k])
                            for k in naps_fingerprint_picks(naps[NAPS_HEALTHY])],
                "tests": [
                    {"id": f"naps-{n}", "truth": "bad_connection" if ohm else "healthy",
                     "severity": ohm, "source_file": name, **pack(naps[name][k])}
                    for n, (name, ohm, k) in enumerate(
                        (name, ohm, k) for name, ohm in NAPS_FILES[1:] for k in (20, 70))
                ],
            },
            {
                "id": "yocasol", "panel": "Yocasol, 54 polycrystalline cells",
                "cells_in_series": 54, "bypass_diodes": 3,
                "alpha_sc_a_per_k": YOCASOL_START.alpha_sc_a_per_k, "start": start(YOCASOL_START),
                "credit": SOURCES["yocasol"]["credit"], "doi": SOURCES["yocasol"]["doi"],
                "licence": "CC BY 4.0",
                "healthy": [pack(healthy[k]) for k in normal],
                "tests": [
                    {"id": f"yocasol-{truth}-{k}", "truth": truth, "severity": None,
                     "source_file": "dataset.mat", **pack(group[k])}
                    for truth, group in (("healthy", healthy), ("shade", shaded))
                    for k in (60, 160, 260)
                ],
            },
        ],
    }
    FIXTURE.write_text(json.dumps(data, separators=(",", ":")) + "\n", "utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "field")
    parser.add_argument("--fixture", action="store_true", help="only rewrite field_curves.json")
    args = parser.parse_args()
    folders = {name: fetch(args.data, name) for name in SOURCES}
    write_fixture(folders)
    if args.fixture:
        return
    with Pool() as pool:
        report = build_report(
            outdoor_year(folders["tecnalia"]),
            known_defects(folders["tecnalia"], pool),
            added_resistance(folders["tampere"], pool),
            other_makes(folders["tampere"], pool),
            shade(folders["yocasol"], pool),
        )
    REPORT.write_text(report, encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
