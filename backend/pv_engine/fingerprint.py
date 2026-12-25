"""The parameters of one particular healthy panel, from its own measured curves.

A datasheet describes a product, not the panel on the bench: power is allowed to differ by several
percent, and the cables of the tracer add resistance the datasheet knows nothing about. Both look
like faults. A few curves taken while the panel is known to be healthy remove them.
"""

from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import least_squares

from .errors import EngineError
from .faults import HEALTHY, FaultyPanel, Layout
from .measurement import MeasuredCurve
from .model import ReferenceParameters, thermal_voltage_v

# Misfit of a healthy measured panel against the single-diode model, as a share of Isc and Voc.
# Taken from field data (docs/field-validation.md): it is the error of the model, not of a sensor.
MODEL_ERROR_CURRENT = 0.004
MODEL_ERROR_VOLTAGE = 0.001

UNKNOWN_TEMPERATURE_C, UNKNOWN_TEMPERATURE_ERROR_K = 45.0, 12.0
_NUISANCE_LIMIT = 5.0  # sensors are allowed to be wrong by this many sigma


@dataclass(frozen=True)
class Sensors:
    """One-sigma errors of the irradiance and cell temperature readings."""

    irradiance_error: float = 0.02  # relative
    temperature_error_k: float = 2.0

    def __post_init__(self) -> None:
        if not (0 < self.irradiance_error < 1 and 0 < self.temperature_error_k < 100):
            raise EngineError("sensor errors must be positive (irradiance error below 1)")


@dataclass(frozen=True)
class Fingerprint:
    parameters: ReferenceParameters
    misfit_a: float  # rms over all curves
    misfit_relative: float  # the same, as a share of each curve's Isc
    irradiance_ratio: float  # highest over lowest irradiance used
    warnings: list[str]


class Conditions:
    """Irradiance and temperature as fit variables: two numbers in units of the sensor error.

    Without an irradiance reading the panel serves as its own sensor: its short-circuit current
    sets the scale and may move freely. Dirt cannot be told from a cloudy sky in that case.
    """

    def __init__(self, curve: MeasuredCurve, ref: ReferenceParameters, sensors: Sensors):
        self.irradiance_known = curve.irradiance_w_m2 is not None
        if self.irradiance_known:
            self.g, self.g_error = curve.irradiance_w_m2, sensors.irradiance_error
        else:
            # The median of the flat part. A single spike must not set the scale.
            flat = curve.voltage_v <= 0.25 * curve.voltage_v.max()
            lit = float(np.median(curve.current_a[flat] if flat.any() else curve.current_a))
            lit = max(lit, 1e-6 * ref.photocurrent_a)
            self.g = ref.irradiance_ref_w_m2 * lit / ref.photocurrent_a
            self.g_error = 0.05
        if curve.t_cell_c is not None:
            self.t, self.t_error = curve.t_cell_c, sensors.temperature_error_k
        else:
            self.t, self.t_error = UNKNOWN_TEMPERATURE_C, UNKNOWN_TEMPERATURE_ERROR_K

    def at(self, x) -> tuple[float, float]:
        return self.g * (1 + self.g_error * x[0]), self.t + self.t_error * x[1]

    def penalty(self, x) -> np.ndarray:
        """Cost of claiming that the sensors are wrong. An unknown irradiance costs nothing."""
        return np.array([x[0] if self.irradiance_known else 0.0, x[1]])

    def light_claim(self, irradiance_w_m2: float) -> float:
        """How many sigma this irradiance lies above the reading."""
        return (irradiance_w_m2 / self.g - 1) / self.g_error

    @property
    def limits(self) -> tuple[list[float], list[float]]:
        wide = _NUISANCE_LIMIT if self.irradiance_known else 15.0
        darkest = min(wide, 0.9 / self.g_error)  # a very poor sensor must not make light negative
        return [-darkest, -_NUISANCE_LIMIT], [wide, _NUISANCE_LIMIT]


def point_errors(voltage_v: np.ndarray, current_a: np.ndarray) -> np.ndarray:
    """Expected misfit of each point in amperes. On the steep side a small voltage error is large
    in current, so the two are combined along the slope of the curve."""
    with np.errstate(divide="ignore", invalid="ignore"):  # two points at the same voltage
        slope = np.abs(np.gradient(current_a, voltage_v, edge_order=1))
    slope = np.where(np.isfinite(slope), slope, 0.0)
    flat = MODEL_ERROR_CURRENT * current_a.max()
    return np.hypot(flat, slope * MODEL_ERROR_VOLTAGE * voltage_v.max())


def fit_fingerprint(
    curves: list[MeasuredCurve],
    start: ReferenceParameters,
    sensors: Sensors | None = None,
    points: int = 60,
) -> Fingerprint:
    """Fit the five parameters to all curves together, starting from the datasheet fit.

    cells_in_series and alpha_sc are taken from `start`; curves alone do not determine them.
    """
    if not curves:
        raise EngineError("a fingerprint needs at least one curve of the healthy panel")
    sensors, layout = sensors or Sensors(), Layout(bypass_diodes=0)
    thinned = [c.thinned(points) for c in curves]
    errors = [point_errors(v, i) for v, i in thinned]
    conditions = [Conditions(c, start, sensors) for c in curves]
    volts_per_n = start.cells_in_series * thermal_voltage_v(start.t_cell_ref_c)
    v_oc_start = start.modified_ideality_v * np.log1p(
        start.photocurrent_a / start.saturation_current_a
    )

    def parameters(x) -> ReferenceParameters:
        # Voc stands in for I0: I0 and n move together over many decades, Voc and n do not.
        photo, v_oc, rs, log_rsh, n = x[:5]
        i0 = (photo - v_oc / np.exp(log_rsh)) / np.expm1(v_oc / (n * volts_per_n))
        return replace(
            start, photocurrent_a=float(photo), saturation_current_a=float(max(i0, 1e-300)),
            series_resistance_ohm=float(rs), shunt_resistance_ohm=float(np.exp(log_rsh)),
            ideality_factor=float(n),
        )

    def misfits(x) -> list[np.ndarray]:
        ref = parameters(x)
        return [
            FaultyPanel(ref, *c.at(x[5 + 2 * k:]), layout, HEALTHY).current_at_voltages(v) - i
            for k, (c, (v, i)) in enumerate(zip(conditions, thinned, strict=True))
        ]

    def residuals(x) -> np.ndarray:
        parts = [m / e for m, e in zip(misfits(x), errors, strict=True)]
        parts += [c.penalty(x[5 + 2 * k:]) for k, c in enumerate(conditions)]
        if not any(c.irradiance_known for c in conditions):
            # Nothing fixes the scale of the light, so the datasheet photocurrent does.
            parts.append(np.array([(x[0] / start.photocurrent_a - 1) / 1e-3]))
        return np.concatenate(parts)

    r_char = v_oc_start / start.photocurrent_a
    log_rsh = np.log(np.clip(start.shunt_resistance_ohm, 5 * r_char, 1e5 * r_char))
    first = [start.photocurrent_a, v_oc_start, max(start.series_resistance_ohm, 1e-3 * r_char),
             log_rsh, start.ideality_factor]
    low = [0.5 * first[0], 0.8 * first[1], 0.0, np.log(3 * r_char), 0.6]
    high = [1.5 * first[0], 1.2 * first[1], r_char, np.log(2e5 * r_char), 2.0]
    for c in conditions:
        low, high = low + c.limits[0], high + c.limits[1]
    x0 = np.array(first + [0.0] * (2 * len(curves)))
    scale = np.array([0.1 * first[0], 0.02 * first[1], 0.05 * r_char, 1.0, 0.1]
                     + [1.0] * (2 * len(curves)))
    fit = least_squares(residuals, np.clip(x0, low, high), bounds=(low, high), x_scale=scale)
    if not fit.success:
        raise EngineError("the fingerprint fit did not converge")

    final = misfits(fit.x)
    share = [m / i.max() for m, (_, i) in zip(final, thinned, strict=True)]
    light = [c.at(fit.x[5 + 2 * k:])[0] for k, c in enumerate(conditions)]
    ratio = max(light) / min(light)
    warnings = []
    if ratio < 2:
        warnings.append(
            "The curves cover a narrow range of irradiance. Series resistance and ideality factor "
            "are then hard to tell apart; add a curve at half the light or less."
        )
    return Fingerprint(
        parameters=parameters(fit.x),
        misfit_a=float(np.sqrt(np.mean(np.concatenate(final) ** 2))),
        misfit_relative=float(np.sqrt(np.mean(np.concatenate(share) ** 2))),
        irradiance_ratio=float(ratio),
        warnings=warnings,
    )
