"""Would a neural network do the diagnosis better? Writes docs/network-comparison.md.

The usual recipe in the literature: simulate many curves of the panel with every fault, train a
network on them, then use it on measured curves. Here it runs on the same measured curves as
docs/field-validation.md and gets the same information as the physical method.

Needs scikit-learn, which nothing else in the project uses:
    .venv/Scripts/python -m pip install scikit-learn
    .venv/Scripts/python -m scripts.network_comparison
"""

import argparse
import os
import sys
import time
from datetime import date
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pv_engine import (
    Fault,
    Instrument,
    Layout,
    MeasuredCurve,
    ReferenceParameters,
    Sensors,
    Shade,
    characteristic_points,
    diagnose,
    fit_fingerprint,
    measure,
    simulate_faulty,
)
from pv_engine.fingerprint import MODEL_ERROR_CURRENT
from scripts import field_validation as field

REPORT = field.ROOT / "docs" / "network-comparison.md"
CLASSES = ("healthy", "bad_connection", "leakage", "shade", "shorted_group")
CURVES_PER_CLASS, TEST_CURVES_PER_CLASS = 4000, 100
GRID = np.linspace(0.02, 0.98, 40)  # of Voc
LAYOUT = Layout(bypass_diodes=3)
PERFECT = Instrument(points=200, lowest_voltage_v=0, voltage_gain_error=0, current_gain_error=0,
                     voltage_noise_v=0, current_noise_a=0, voltage_step_v=0, current_step_a=0,
                     sensors=Sensors(1e-6, 1e-6))
REALISTIC = Instrument(points=200, lowest_voltage_v=0, current_noise_a=0.01)


def features(curve: MeasuredCurve) -> np.ndarray:
    """What the physical method sees as well: the shape, Voc and Isc, and the sensor readings."""
    p = characteristic_points(curve)
    v, i = curve.thinned(200)
    known = [] if curve.irradiance_w_m2 is None else [curve.irradiance_w_m2, curve.t_cell_c]
    return np.array([*np.interp(GRID, v / p.v_oc_v, i / p.i_sc_a), p.v_oc_v, p.i_sc_a, *known])


def random_fault(name: str, r_char: float, rng: np.random.Generator) -> Fault:
    """Sizes that cost roughly 2 to 40 % of the power."""
    if name == "bad_connection":
        return Fault(series_ohm=r_char * rng.uniform(0.025, 0.4))
    if name == "leakage":
        return Fault(leak_ohm=r_char / rng.uniform(0.025, 0.4))
    if name == "shade":
        return Fault(shade=Shade(rng.uniform(0.1, 0.9), int(rng.integers(1, 4))))
    return Fault(shorted_groups=1) if name == "shorted_group" else Fault()


def simulated_set(ref: ReferenceParameters, per_class: int, realistic: bool, sensors: bool,
                  seed: int) -> list[tuple[str, MeasuredCurve]]:
    """Labelled curves of this panel. `realistic` adds the errors of a tracer and of the model."""
    rng = np.random.default_rng(seed)
    base = simulate_faulty(ref, 1000, 25, LAYOUT)
    r_char = base.v_mp_v / base.i_mp_a
    out = []
    for name in CLASSES:
        for _ in range(per_class):
            leakage = 0.0066 * np.exp(0.7 * rng.normal())  # differs from cell to cell
            c = measure(ref, rng.uniform(100, 1100), rng.uniform(10, 70),
                        Layout(3, reverse_leakage_per_v=leakage), random_fault(name, r_char, rng),
                        REALISTIC if realistic else PERFECT, int(rng.integers(2**32)))
            i = c.current_a
            if realistic:
                turns, phase = rng.uniform(0.5, 1.5), rng.uniform(0, 2 * np.pi)
                wave = np.sin(2 * np.pi * turns * c.voltage_v / c.voltage_v.max() + phase)
                i = i + np.sqrt(2) * MODEL_ERROR_CURRENT * i.max() * wave
            known = (c.irradiance_w_m2, c.t_cell_c) if sensors else (None, None)
            out.append((name, MeasuredCurve(c.voltage_v, i, *known)))
    return out


def train(labelled: list[tuple[str, MeasuredCurve]]):
    names, curves = zip(*labelled, strict=True)
    return make_pipeline(
        StandardScaler(),
        MLPClassifier((128, 64), alpha=1e-3, early_stopping=True, n_iter_no_change=20,
                      max_iter=500, random_state=0),
    ).fit([features(c) for c in curves], names)


def by_network(network, curves: list[MeasuredCurve]) -> list[str]:
    return network.predict([features(c) for c in curves]).tolist()


def _diagnosed_name(args) -> str:
    r = diagnose(*args, LAYOUT)
    return "unexplained" if r.verdict == "unexplained" else r.best.name


def by_physics(ref: ReferenceParameters, curves: list[MeasuredCurve], pool) -> list[str]:
    return pool.map(_diagnosed_name, [(c, ref) for c in curves], chunksize=8)


def measured_sets(data: Path):
    """(panel, fingerprint, labelled curves), the same split as in field_validation."""
    tampere = field.fetch(data, "tampere")
    first = field.naps_curves(tampere, field.NAPS_HEALTHY)
    picks = field.naps_fingerprint_picks(first)
    mark = fit_fingerprint([first[k] for k in picks], field.NAPS_START).parameters
    labelled = [("healthy", c) for k, c in enumerate(first) if k not in picks]
    for name, ohm in field.NAPS_FILES[1:]:
        truth = "bad_connection" if ohm else "healthy"
        labelled += [(truth, c) for c in field.naps_curves(tampere, name)]
    yield "NAPS NP190GK", mark, labelled

    normal, shaded = field.yocasol_curves(field.fetch(data, "yocasol"))
    picks = field.yocasol_fingerprint_picks(normal)
    mark = fit_fingerprint([normal[k] for k in picks], field.YOCASOL_START).parameters
    labelled = [("healthy", c) for k, c in enumerate(normal) if k not in picks]
    yield "Yocasol", mark, labelled + [("shade", c) for c in shaded]


def compare(data: Path, per_class: int, pool) -> list[dict]:
    out = []
    for panel, ref, measured in measured_sets(data):
        sensors = measured[0][1].irradiance_w_m2 is not None
        networks = [train(simulated_set(ref, per_class, realistic, sensors, seed=1))
                    for realistic in (False, True)]
        simulated = simulated_set(ref, TEST_CURVES_PER_CLASS, True, sensors, seed=2)
        for kind, labelled in (("measured", measured), ("simulated", simulated)):
            truth, curves = zip(*labelled, strict=True)
            answers, seconds = [], []
            for method in (*(lambda c, n=n: by_network(n, c) for n in networks),
                           lambda c, ref=ref: by_physics(ref, c, pool)):
                start = time.perf_counter()
                answers.append(method(curves))
                seconds.append((time.perf_counter() - start) / len(curves))
            seconds[-1] *= os.cpu_count() or 1  # the pool shares the work of the physical method
            out.append({"panel": panel, "kind": kind, "curves": len(curves), "seconds": seconds,
                        "right": [sum(a == t for a, t in zip(found, truth, strict=True))
                                  for found in answers]})
            print(out[-1], file=sys.stderr, flush=True)
    return out


def build_report(results: list[dict]) -> str:
    rows = [[f"{r['panel']}, {r['kind']}", str(r["curves"]),
             *(f"{100 * n / r['curves']:.1f} %" for n in r["right"])] for r in results]
    table = field._table(["Test curves", "Number", "Network trained on clean curves",
                          "Network trained on curves with errors", "Physical method"], rows)
    fast = 1000 * max(r["seconds"][1] for r in results)
    slow = max(r["seconds"][2] for r in results)
    return f"""# Would a neural network do it better?

Generated by `backend/scripts/network_comparison.py` on {date.today().isoformat()}. Do not edit by hand.

The usual recipe: simulate curves of the panel with every fault, train a network on them, use it on
measured curves. The network (two hidden layers, 128 and 64 units) sees {CURVES_PER_CLASS * len(CLASSES)} simulated curves of the
very panel it is tested on, {CURVES_PER_CLASS} of each kind: {", ".join(name.replace("_", " ") for name in CLASSES)}. It gets what
the physical method gets: the shape of the curve, Voc and Isc, and irradiance and temperature where they
were measured. One network is trained on perfect curves, one on curves with the errors of a tracer and
the misfit of a real panel.

Share of curves with the right answer. "Measured" are the curves of [field validation](field-validation.md),
sections 3 and 4. "Simulated" are new curves with errors, {TEST_CURVES_PER_CLASS} of each kind, with faults that cost about 2 to
40 % of the power; they are harder, because many of the faults are small.

{table}

- **Naming the fault does not decide between the two.** A small network, trained on nothing but
  simulations of the same panel, handles the measured curves as well as the physical method. On the
  harder simulated curves it is slightly ahead, if it was trained on curves with errors.
- The network trained on perfect curves falls behind there. The errors of the tracer belong in the
  training data.
- The network answers in {fast:.1f} ms per curve, the physical method in {slow:.1f} s. A network would even fit on a
  microcontroller.
- The physical method gives the size of the fault with an uncertainty, can answer "unexplained", and
  needs no training for the next panel. That is why SolarLab uses it.
- The simulator is what makes the network possible: without the fingerprint of the panel there would be
  nothing to train on.

One network, one training recipe, two panels, clear faults: this is a first look, not a benchmark.
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=field.ROOT / "data" / "field")
    args = parser.parse_args()
    with Pool() as pool:
        report = build_report(compare(args.data, CURVES_PER_CLASS, pool))
    REPORT.write_text(report, encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
