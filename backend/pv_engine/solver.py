"""Characteristic points and curves of the single-diode model."""

from dataclasses import dataclass
from math import isfinite, log1p

import numpy as np
from scipy.optimize import brentq

from .errors import EngineError
from .model import OperatingParameters, ReferenceParameters, translate

# Brent stops at xtol + rtol*|x|. 1e-13 V on a ~30 V root is a few ulp, i.e. as far as double
# precision goes; the cost is one or two extra iterations.
_XTOL_V = 1e-13
_RTOL = 4 * np.finfo(float).eps
_MAX_ITERATIONS = 200

# Every plotted point must satisfy the diode equation to this level (docs/handoff.md, section 4).
RESIDUAL_LIMIT_A = 1e-9

DEFAULT_CURVE_POINTS = 301


@dataclass(frozen=True)
class SolveStatus:
    converged: bool
    iterations: int
    residual: float
    residual_unit: str


@dataclass(frozen=True)
class SimulationResult:
    v_oc_v: float
    i_sc_a: float
    v_mp_v: float
    i_mp_a: float
    p_max_w: float
    fill_factor: float | None  # None where undefined, never 0 or NaN
    efficiency: float | None
    voltage_v: np.ndarray
    current_a: np.ndarray
    power_w: np.ndarray
    converged: bool
    max_curve_residual_a: float
    solves: dict[str, SolveStatus]
    operating: OperatingParameters


def _root(function, low: float, high: float):
    """Brent on a bracket the physics guarantees, so it cannot diverge like Newton can."""
    if low == high:
        return low, True, 0
    f_low, f_high = function(low), function(high)
    # A bracket end that is itself the root can miss the sign change by one rounding error.
    if f_low * f_high > 0:
        end, value = (low, f_low) if abs(f_low) < abs(f_high) else (high, f_high)
        if abs(value) < 1e-10:
            return end, True, 0
        raise EngineError("root is not bracketed; the parameter combination is not physical")
    x, info = brentq(
        function, low, high, xtol=_XTOL_V, rtol=_RTOL, maxiter=_MAX_ITERATIONS,
        full_output=True, disp=False,
    )
    return x, info.converged, info.iterations


def _solve_open_circuit(p: OperatingParameters):
    # Without a shunt, I = 0 at a*ln(1 + IL/I0). A shunt only lowers that.
    upper = p.modified_ideality_v * log1p(p.photocurrent_a / p.saturation_current_a)
    return _root(p.current_a, 0.0, upper)


def current_at_voltage(p: OperatingParameters, voltage_v: float) -> float:
    """I at a terminal voltage between 0 and Voc."""
    vd_oc, _, _ = _solve_open_circuit(p)
    if not 0 <= voltage_v <= vd_oc * (1 + 1e-12):
        raise EngineError("voltage_v must lie between 0 and Voc")
    vd, converged, _ = _root(
        lambda x: p.terminal_voltage_v(x) - voltage_v, min(voltage_v, vd_oc), vd_oc
    )
    if not converged:
        raise EngineError("current solve did not converge")
    return float(p.current_a(vd))


def _dark_result(p: OperatingParameters) -> SimulationResult:
    # Separate branch: with no photocurrent the formulas below would divide 0 by 0.
    zero = np.zeros(1)
    return SimulationResult(
        v_oc_v=0.0, i_sc_a=0.0, v_mp_v=0.0, i_mp_a=0.0, p_max_w=0.0,
        fill_factor=None, efficiency=None,
        voltage_v=zero, current_a=zero, power_w=zero,
        converged=True, max_curve_residual_a=0.0, solves={}, operating=p,
    )


def simulate(
    ref: ReferenceParameters,
    irradiance_w_m2: float,
    t_cell_c: float,
    area_m2: float | None = None,
    curve_points: int = DEFAULT_CURVE_POINTS,
) -> SimulationResult:
    if area_m2 is not None and not (isfinite(area_m2) and area_m2 > 0):
        raise EngineError("area_m2 must be positive when given")
    if curve_points < 2:
        raise EngineError("curve_points must be at least 2")
    p = translate(ref, irradiance_w_m2, t_cell_c)
    if irradiance_w_m2 == 0:
        return _dark_result(p)

    vd_oc, oc_ok, oc_iter = _solve_open_circuit(p)
    # Short circuit: V(Vd) = 0. V rises monotonically from -IL*Rs at Vd = 0 to Voc.
    vd_sc, sc_ok, sc_iter = _root(p.terminal_voltage_v, 0.0, vd_oc)

    def power_slope(vd: float) -> float:
        # dP/dVd = I*dV/dVd + V*dI/dVd. Finding its zero keeps full precision; minimising -P
        # would lose half the digits because P is flat at the maximum.
        g = p.junction_conductance_s(vd)
        return p.current_a(vd) * (1 + g * p.series_resistance_ohm) - p.terminal_voltage_v(vd) * g

    vd_mp, mp_ok, mp_iter = _root(power_slope, vd_sc, vd_oc)

    v_oc, i_sc = float(vd_oc), float(p.current_a(vd_sc))
    v_mp, i_mp = float(p.terminal_voltage_v(vd_mp)), float(p.current_a(vd_mp))
    p_max = v_mp * i_mp

    # Even steps in Vd put more samples per volt on the flat part and still resolve the knee.
    # The exact MPP is inserted so the marker always lies on the drawn curve.
    vd = np.sort(np.append(np.linspace(vd_sc, vd_oc, curve_points), vd_mp))
    voltage, current = p.terminal_voltage_v(vd), p.current_a(vd)
    voltage[0], current[-1] = 0.0, 0.0  # remove rounding noise such as V = -1e-15
    curve_residual = float(np.max(np.abs(p.equation_residual_a(voltage, current))))

    solves = {
        "v_oc": SolveStatus(oc_ok, oc_iter, float(p.equation_residual_a(v_oc, 0.0)), "A"),
        "i_sc": SolveStatus(sc_ok, sc_iter, float(p.equation_residual_a(0.0, i_sc)), "A"),
        "mpp": SolveStatus(mp_ok, mp_iter, float(power_slope(vd_mp)), "W/V"),
    }
    return SimulationResult(
        v_oc_v=v_oc, i_sc_a=i_sc, v_mp_v=v_mp, i_mp_a=i_mp, p_max_w=p_max,
        fill_factor=p_max / (v_oc * i_sc),
        efficiency=None if area_m2 is None else p_max / (irradiance_w_m2 * area_m2),
        voltage_v=voltage, current_a=current, power_w=voltage * current,
        converged=oc_ok and sc_ok and mp_ok and curve_residual < RESIDUAL_LIMIT_A,
        max_curve_residual_a=curve_residual, solves=solves, operating=p,
    )
