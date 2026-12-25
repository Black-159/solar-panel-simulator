"""A virtual I-V tracer: what a real device would report for a simulated panel.

It answers questions before parts are bought (how good must the irradiance sensor be?) and it
gives the diagnosis something realistic to work on. The errors are drawn once per sweep for the
gains and sensors, and per point for the noise.
"""

from dataclasses import dataclass, field

import numpy as np

from .errors import EngineError
from .faults import HEALTHY, Fault, Layout, simulate_faulty
from .fingerprint import Sensors
from .measurement import MIN_POINTS, MeasuredCurve
from .model import ReferenceParameters


@dataclass(frozen=True)
class Instrument:
    """One-sigma errors and limits. The defaults describe a careful low-cost build."""

    points: int = 60
    lowest_voltage_v: float = 0.4  # shunt, transistor and cable keep the load away from 0 V
    voltage_gain_error: float = 0.002
    current_gain_error: float = 0.005  # mostly the tolerance of the shunt resistor
    voltage_noise_v: float = 0.005
    current_noise_a: float = 0.002
    voltage_step_v: float = 0.00125  # resolution of the converter
    current_step_a: float = 0.0001
    sensors: Sensors = field(default_factory=Sensors)

    def __post_init__(self) -> None:
        if self.points < MIN_POINTS:
            raise EngineError(f"a sweep needs at least {MIN_POINTS} points")
        others = (self.lowest_voltage_v, self.voltage_gain_error, self.current_gain_error,
                  self.voltage_noise_v, self.current_noise_a, self.voltage_step_v,
                  self.current_step_a)
        if not all(np.isfinite(x) and x >= 0 for x in others):
            raise EngineError("instrument errors and steps must be zero or positive")


def measure(
    ref: ReferenceParameters,
    irradiance_w_m2: float,
    t_cell_c: float,
    layout: Layout | None = None,
    fault: Fault = HEALTHY,
    instrument: Instrument | None = None,
    seed: int | None = None,
) -> MeasuredCurve:
    """One sweep. The same seed gives the same curve."""
    device, rng = instrument or Instrument(), np.random.default_rng(seed)
    truth = simulate_faulty(ref, irradiance_w_m2, t_cell_c, layout, fault)
    if truth.p_max_w == 0:
        raise EngineError("nothing to measure without light")
    if device.lowest_voltage_v > 0.5 * truth.v_oc_v:
        raise EngineError("the load cannot get low enough to sweep this panel")
    # Even steps along the curve, so the knee is covered as well as the two straight parts.
    along = truth.voltage_v / truth.v_oc_v - truth.current_a / truth.i_sc_a
    first = np.interp(device.lowest_voltage_v, truth.voltage_v, along)
    steps = np.linspace(first, along[-1], device.points)
    v, i = np.interp(steps, along, truth.voltage_v), np.interp(steps, along, truth.current_a)

    def read(x, gain_error: float, noise: float, step: float) -> np.ndarray:
        x = x * (1 + gain_error * rng.normal()) + noise * rng.normal(size=x.size)
        return np.round(x / step) * step if step > 0 else x

    return MeasuredCurve(
        read(v, device.voltage_gain_error, device.voltage_noise_v, device.voltage_step_v),
        read(i, device.current_gain_error, device.current_noise_a, device.current_step_a),
        round(irradiance_w_m2 * max(0.01, 1 + device.sensors.irradiance_error * rng.normal()), 1),
        round(t_cell_c + device.sensors.temperature_error_k * rng.normal(), 1),
    )
