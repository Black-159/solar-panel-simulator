"""How small a fault can the method see on a bench-size panel? Writes docs/fault-study.md.

A simulation, not a measurement. Every trial repeats what the real device will do: a virtual
tracer sweeps the healthy panel a few times for its fingerprint, then sweeps it with a fault, and
the diagnosis gets only those two things. Faults are compared at the same loss of power, because
ohms and shares of light cannot be compared with each other.

Run from backend/:  .venv/Scripts/python -m scripts.fault_study
"""

import sys
from dataclasses import dataclass, replace
from datetime import date
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

from pv_engine import (
    Fault,
    Instrument,
    Layout,
    MeasuredCurve,
    ReferenceParameters,
    Sensors,
    Shade,
    diagnose,
    fit_fingerprint,
    measure,
    simulate_faulty,
)
from pv_engine.fingerprint import MODEL_ERROR_CURRENT

REPORT = Path(__file__).resolve().parents[2] / "docs" / "fault-study.md"

# About 20 W, 36 cells, two bypass diodes: the size a student can put on a bench. Not a product.
PANEL = ReferenceParameters(1.24, 6e-10, 0.6, 600.0, 1.08, 36, 0.00062)
LAYOUT = Layout(bypass_diodes=2)
LOSSES = (0.025, 0.05, 0.10, 0.20)
DEVICES, REPEATS = 40, 3  # fingerprints, and sweeps per fault with each of them
DIRT, LOSS_ON_TOP = 0.15, 0.10  # for the two faults at once

FAULTS = {  # name -> (fault of a given size, smallest and largest size, unit)
    "bad_connection": (lambda x: Fault(series_ohm=x), 1e-3, 10.0, "ohm"),
    "leakage": (lambda x: Fault(leak_ohm=1 / x), 1e-6, 1.0, "ohm"),
    "dirt": (lambda x: Fault(dirt=x), 1e-3, 0.9, "of the light"),
    "shade": (lambda x: Fault(shade=Shade(x)), 1e-3, 0.6, "of its light"),
}
LABELS = {"bad_connection": "Bad connection", "leakage": "Leakage", "dirt": "Dirt",
          "shade": "Shade on one cell"}


@dataclass(frozen=True)
class Setup:
    name: str
    instrument: Instrument
    irradiance_known: bool = True


STANDARD = Setup("As planned", Instrument())
SETUPS = [
    STANDARD,
    Setup("Irradiance sensor 5 % instead of 2 %",
          Instrument(sensors=Sensors(irradiance_error=0.05))),
    Setup("Irradiance sensor 10 %", Instrument(sensors=Sensors(irradiance_error=0.10))),
    Setup("No irradiance sensor", Instrument(), irradiance_known=False),
    Setup("Load stops at 3 V instead of 0.4 V", Instrument(lowest_voltage_v=3.0)),
    Setup("20 points instead of 60", Instrument(points=20)),
    Setup("Five times the noise", Instrument(voltage_noise_v=0.025, current_noise_a=0.010)),
]


def fault_with_loss(name: str, loss: float) -> tuple[Fault, float]:
    make, low, high, _ = FAULTS[name]
    healthy = simulate_faulty(PANEL, 1000, 25, LAYOUT).p_max_w

    def gap(x: float) -> float:
        return 1 - simulate_faulty(PANEL, 1000, 25, LAYOUT, make(x)).p_max_w / healthy - loss

    size = brentq(gap, low, high, xtol=1e-6)
    return make(size), 1 / size if name == "leakage" else size


def sweep(fault: Fault, g: float, setup: Setup, rng: np.random.Generator) -> MeasuredCurve:
    """One virtual sweep of a panel that does not follow the one-diode model exactly.

    Real healthy panels miss it by a smooth 0.4 % of Isc (docs/field-validation.md); without this
    the engine would only be tested on curves it made itself.
    """
    t_cell = 20 + 30 * g / 1000 + rng.uniform(-5, 5)
    c = measure(PANEL, g, t_cell, LAYOUT, fault, setup.instrument, int(rng.integers(2**32)))
    turns, phase = rng.uniform(0.5, 1.5), rng.uniform(0, 2 * np.pi)
    wave = np.sin(2 * np.pi * turns * c.voltage_v / c.voltage_v.max() + phase)
    off = np.sqrt(2) * MODEL_ERROR_CURRENT * c.current_a.max() * wave
    return MeasuredCurve(c.voltage_v, c.current_a + off,
                         c.irradiance_w_m2 if setup.irradiance_known else None, c.t_cell_c)


def _device(args) -> list[tuple]:
    """Fingerprint of one panel, then every case with it.

    Returns rows of (fault, loss, dirty too, verdict, name found, dirt found).
    """
    setup, losses, repeats, seed = args
    rng = np.random.default_rng(seed)
    sensors = setup.instrument.sensors
    healthy = [sweep(Fault(), g, setup, rng) for g in (250, 400, 550, 700, 850, 1000)]
    mark = fit_fingerprint(healthy, replace(PANEL, series_resistance_ohm=0.4), sensors).parameters
    cases = [("healthy", 0.0, Fault())] * 2
    if losses == LOSSES:
        shorted = Fault(shorted_groups=1)
        cases += [("shorted_group", 0.5, shorted), ("shorted_group", 0.5, replace(shorted, dirt=DIRT))]
        cases += [(n, LOSS_ON_TOP, replace(fault_with_loss(n, LOSS_ON_TOP)[0], dirt=DIRT))
                  for n in FAULTS if n != "dirt"]
    cases += [(n, loss, fault_with_loss(n, loss)[0]) for n in FAULTS for loss in losses]
    out = []
    for name, loss, fault in cases:
        for _ in range(repeats):
            d = diagnose(sweep(fault, rng.uniform(500, 1000), setup, rng), mark, LAYOUT, sensors)
            both = fault.dirt > 0 and name != "dirt"
            out.append((name, loss, both, d.verdict, d.best.name, d.best.fault.dirt))
    return out


def run(setup: Setup, losses, devices: int, repeats: int, pool) -> dict:
    jobs = [(setup, losses, repeats, 1000 + k) for k in range(devices)]
    rows = [r for rows in pool.imap_unordered(_device, jobs) for r in rows]
    out = {}
    for case in sorted({r[:3] for r in rows}):
        group = [r for r in rows if r[:3] == case]
        name, loss, both = case
        want = ("healthy" if name == "healthy" else "fault", name)
        hits = [r for r in group if r[3:5] == want]
        out[(name, loss, "dirty") if both else (name, loss)] = {
            "n": len(group), "right": len(hits) / len(group),
            "dirt": np.percentile([r[5] for r in hits], (50, 5, 95)) if both and hits else None,
        }
    return out


def build_report(main_run: dict, others: list[tuple[Setup, dict]]) -> str:
    def size(name: str, loss: float) -> str:
        x, unit = fault_with_loss(name, loss)[1], FAULTS[name][3]
        return f"{float(f'{x:.2g}'):g} {unit}" if unit == "ohm" else f"{100 * x:.0f} % {unit}"

    rows = []
    for name in FAULTS:
        cells = [f"{100 * main_run[name, x]['right']:.0f} % ({size(name, x)})" for x in LOSSES]
        rows.append(f"| {LABELS[name]} | " + " | ".join(cells) + " |")
    healthy, short = main_run["healthy", 0.0], main_run["shorted_group", 0.5]
    n = main_run["dirt", LOSSES[0]]["n"]
    table = "\n".join(rows)

    both_rows = []
    for name, loss in [*((n, LOSS_ON_TOP) for n in FAULTS if n != "dirt"), ("shorted_group", 0.5)]:
        r = main_run[name, loss, "dirty"]
        dirt = (f"{100 * r['dirt'][0]:.0f} % ({100 * r['dirt'][1]:.0f} to {100 * r['dirt'][2]:.0f})"
                if r["dirt"] is not None else "–")
        label = LABELS.get(name, "Shorted bypass diode")
        both_rows.append(f"| {label} | {100 * r['right']:.0f} % | {dirt} |")
    both_table = "\n".join(both_rows)

    other_rows = []
    for setup, result in others:
        cells = [f"{100 * result[name, 0.05]['right']:.0f} %" for name in FAULTS]
        alarm = 1 - result["healthy", 0.0]["right"]
        other_rows.append(f"| {setup.name} | " + " | ".join(cells) + f" | {100 * alarm:.0f} % |")
    other_table = "\n".join(other_rows)
    m = others[0][1]["dirt", 0.05]["n"]

    return f"""# How small a fault can the method see?

Generated by `backend/scripts/fault_study.py` on {date.today().isoformat()}. Do not edit by hand.

**This is a simulation.** It is meant for choosing parts before the device is built. The method on
measured curves of real panels: [field validation](field-validation.md).

Panel: about 20 W, 36 cells, two bypass diodes (not a real product). Every trial copies the real
procedure. A virtual tracer sweeps the healthy panel at six levels of light, which gives its
fingerprint; then it sweeps the panel with a fault at 500 to 1000 W/m², and the diagnosis sees only
that curve and the fingerprint. The tracer has the errors listed below, and the panel misses the
one-diode model by 0.4 % of Isc, as real healthy panels do.

## Right answer by lost power

Share of {n} trials in which the fault was found **and** named correctly. In brackets: the size of the
fault that costs this much power at 1000 W/m² and 25 °C.

| Fault | 2.5 % lost | 5 % lost | 10 % lost | 20 % lost |
|---|---|---|---|---|
{table}

- A shorted bypass diode (half the voltage gone): {100 * short['right']:.0f} % of {short['n']} trials.
- Healthy panel: {100 * healthy['right']:.0f} % of {healthy['n']} trials judged healthy, so {100 * (1 - healthy['right']):.0f} % false alarms.
- Losses under 2 % are never reported (`MIN_POWER_LOSS`), so 2.5 % sits at the edge by design.

## Dirt and a fault at the same time

Outdoors most panels are dirty, so this is the normal case. {100 * DIRT:.0f} % dirt, and a fault that costs another
{100 * LOSS_ON_TOP:.0f} % of the power (a shorted diode costs half), {main_run["leakage", LOSS_ON_TOP, "dirty"]["n"]} trials each. The second number is the dirt found:
median, and 90 % of trials in brackets.

| Fault | Named correctly | Dirt found |
|---|---|---|
{both_table}

## What the device needs

One thing changed at a time; share of right answers at 5 % lost power ({m} trials per cell).

| Device | {" | ".join(LABELS[k] for k in FAULTS)} | False alarms |
|---|{"---|" * len(FAULTS)}---|
{other_table}

## Errors of the virtual tracer

One sigma, drawn again for every sweep. That is pessimistic for the gains: in one device most of
that error stays the same and cancels between fingerprint and test.

| Quantity | Value |
|---|---|
| Points per sweep | {STANDARD.instrument.points} |
| Lowest voltage the load reaches | {STANDARD.instrument.lowest_voltage_v} V |
| Voltage gain, current gain | {100 * STANDARD.instrument.voltage_gain_error:.1f} %, {100 * STANDARD.instrument.current_gain_error:.1f} % |
| Noise per point | {1000 * STANDARD.instrument.voltage_noise_v:.0f} mV, {1000 * STANDARD.instrument.current_noise_a:.0f} mA |
| Resolution | {1000 * STANDARD.instrument.voltage_step_v:.2f} mV, {1000 * STANDARD.instrument.current_step_a:.1f} mA |
| Irradiance, cell temperature | {100 * STANDARD.instrument.sensors.irradiance_error:.0f} %, {STANDARD.instrument.sensors.temperature_error_k:.0f} K |

## Not covered

- Two faults at the same time other than dirt and one more, shade of different depth on several cells,
  light that changes during a sweep.
- Ageing of the panel between fingerprint and test.
"""


def main() -> None:
    with Pool() as pool:
        first = run(STANDARD, LOSSES, DEVICES, REPEATS, pool)
        others = [(s, run(s, (0.05,), DEVICES // 2, REPEATS, pool)) for s in SETUPS]
    report = build_report(first, others)
    REPORT.write_text(report, encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
