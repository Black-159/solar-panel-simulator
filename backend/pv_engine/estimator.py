"""Five-parameter estimation from datasheet values.

Four STC values (Isc, Voc, Vmp, Imp) give four equations for five unknowns. The fifth is the
Voc temperature coefficient. Without it the ideality factor n is an assumption.

Instead of a five-dimensional Newton iteration that depends on its starting point, the system
is reduced to two nested scalar roots:

1. For a fixed n and Rs, the Isc, Voc and MPP equations are LINEAR in IL, I0 and 1/Rsh.
2. dP/dV = 0 at the MPP then fixes Rs for that n.
3. The datasheet beta_voc fixes n.

Both roots are scanned and bracketed, so no initial guess is needed.
"""

from dataclasses import dataclass
from math import exp, isfinite

import numpy as np
from scipy.optimize import brentq

from .errors import EngineError
from .model import (
    IRRADIANCE_REF_W_M2,
    T_CELL_REF_C,
    ZERO_CELSIUS_K,
    ReferenceParameters,
    saturation_current_ratio,
    thermal_voltage_v,
)
from .solver import simulate

# beta_voc is imposed as a finite difference over this step. De Soto reports that 1 to 10 K
# gives practically the same answer; 2 K is also what pvlib uses, so the fits are comparable.
BETA_STEP_K = 2.0

IDEALITY_MIN, IDEALITY_MAX = 0.5, 2.0
_IDEALITY_GRID = np.linspace(IDEALITY_MIN, IDEALITY_MAX, 151)
_RS_GRID_POINTS = 200
_RTOL = 4 * np.finfo(float).eps

# A fit counts as converged only if a full forward simulation returns the datasheet values.
FIT_TOLERANCE_REL = 1e-6


@dataclass(frozen=True)
class Datasheet:
    v_oc_v: float
    i_sc_a: float
    v_mp_v: float
    i_mp_a: float
    cells_in_series: int
    alpha_sc_a_per_k: float
    beta_voc_v_per_k: float | None = None

    def __post_init__(self) -> None:
        numbers = [self.v_oc_v, self.i_sc_a, self.v_mp_v, self.i_mp_a, self.alpha_sc_a_per_k]
        if self.beta_voc_v_per_k is not None:
            numbers.append(self.beta_voc_v_per_k)
        if not all(isfinite(x) for x in numbers):
            raise EngineError("datasheet values must be finite")
        if self.cells_in_series < 1:
            raise EngineError("cells_in_series must be at least 1")
        if not 0 < self.v_mp_v < self.v_oc_v:
            raise EngineError("Vmp must lie between 0 and Voc")
        if not 0 < self.i_mp_a < self.i_sc_a:
            raise EngineError("Imp must lie between 0 and Isc")
        if self.beta_voc_v_per_k is not None and self.beta_voc_v_per_k >= 0:
            raise EngineError("beta_voc must be negative for a silicon module (check the unit)")


@dataclass(frozen=True)
class FitResult:
    parameters: ReferenceParameters
    ideality_source: str  # "beta_voc" or "assumed"
    converged: bool
    # model minus datasheet, from a forward simulation at STC
    residuals: dict[str, float]
    max_relative_residual: float
    implied_beta_voc_v_per_k: float
    warnings: list[str]


@dataclass(frozen=True)
class _Candidate:
    a: float
    rs: float
    il: float
    i0: float
    gsh: float


def _linear_step(d: Datasheet, a: float, rs):
    """Solve for x0 = I0*exp(Voc/a) and Gsh at given a, Rs (Rs may be an array).

    Subtracting the Voc equation from the other two removes IL. Scaling I0 by exp(Voc/a)
    keeps the 2x2 system well conditioned: x0 is of the order of Isc, I0 is about 1e-10.
    """
    vd_sc, vd_mp = d.i_sc_a * rs, d.v_mp_v + d.i_mp_a * rs
    a11, a12 = -np.expm1((vd_sc - d.v_oc_v) / a), d.v_oc_v - vd_sc
    a21, a22 = -np.expm1((vd_mp - d.v_oc_v) / a), d.v_oc_v - vd_mp
    det = a11 * a22 - a12 * a21
    x0 = (d.i_sc_a * a22 - a12 * d.i_mp_a) / det
    gsh = (a11 * d.i_mp_a - a21 * d.i_sc_a) / det
    return x0, gsh


def _mpp_condition(d: Datasheet, a: float, rs):
    """Zero when dP/dV = 0 at (Vmp, Imp), i.e. g*(Vmp - Imp*Rs) = Imp."""
    x0, gsh = _linear_step(d, a, rs)
    g = x0 / a * np.exp((d.v_mp_v + d.i_mp_a * rs - d.v_oc_v) / a) + gsh
    return g * (d.v_mp_v - d.i_mp_a * rs) - d.i_mp_a


def _candidates(d: Datasheet, a: float) -> list[_Candidate]:
    """All Rs >= 0 that satisfy the four STC conditions for this a.

    1/Rsh may come out negative here. It is kept so that the search over n stays continuous,
    and rejected at the end.
    """
    # At Rs = (Voc - Vmp)/Imp the MPP diode voltage reaches Voc and the system is singular.
    rs_max = min((d.v_oc_v - d.v_mp_v) / d.i_mp_a, d.v_mp_v / d.i_mp_a)
    grid = np.linspace(0.0, rs_max * (1 - 1e-6), _RS_GRID_POINTS)
    with np.errstate(all="ignore"):
        f = _mpp_condition(d, a, grid)
    found = []
    for k in np.nonzero(np.isfinite(f[:-1]) & np.isfinite(f[1:]) & (f[:-1] * f[1:] < 0))[0]:
        rs = brentq(lambda r: _mpp_condition(d, a, r), grid[k], grid[k + 1], xtol=1e-15, rtol=_RTOL)
        x0, gsh = _linear_step(d, a, rs)
        # A sign change across a pole is not a root.
        if abs(_mpp_condition(d, a, rs)) > 1e-6 * d.i_mp_a or x0 <= 0:
            continue
        i0 = x0 * exp(-d.v_oc_v / a)
        il = i0 * np.expm1(d.v_oc_v / a) + gsh * d.v_oc_v
        found.append(_Candidate(a, float(rs), float(il), float(i0), float(gsh)))
    return found


def _beta_residual(d: Datasheet, c: _Candidate) -> float:
    """Current at the Voc that beta_voc predicts for T_ref + step. Zero when beta matches."""
    t2 = T_CELL_REF_C + BETA_STEP_K
    v2 = d.v_oc_v + d.beta_voc_v_per_k * BETA_STEP_K
    a2 = c.a * (t2 + ZERO_CELSIUS_K) / (T_CELL_REF_C + ZERO_CELSIUS_K)
    i02 = c.i0 * saturation_current_ratio(t2, T_CELL_REF_C)
    return c.il + d.alpha_sc_a_per_k * BETA_STEP_K - i02 * np.expm1(v2 / a2) - c.gsh * v2


def _solve_with_beta(d: Datasheet, a_per_n: float) -> list[_Candidate]:
    def branch(a: float) -> _Candidate | None:
        found = _candidates(d, a)
        return found[0] if len(found) == 1 else None

    def residual(a: float) -> float:
        c = branch(a)
        if c is None:
            raise EngineError("the four STC conditions lost their solution during the search")
        return _beta_residual(d, c)

    solutions, previous = [], None
    for a in _IDEALITY_GRID * a_per_n:
        c = branch(a)
        current = None if c is None else (a, _beta_residual(d, c))
        if previous and current and previous[1] * current[1] <= 0:
            root = brentq(residual, previous[0], current[0], xtol=1e-15, rtol=_RTOL)
            solutions.append(branch(root))
        previous = current
    return solutions


def fit_datasheet(d: Datasheet, assumed_ideality_factor: float | None = None) -> FitResult:
    """Estimate the five parameters. Give either beta_voc or an assumed n, never both."""
    if (d.beta_voc_v_per_k is None) == (assumed_ideality_factor is None):
        raise EngineError(
            "four STC values do not fix five parameters: give either beta_voc or an assumed "
            "ideality factor (not both)"
        )
    a_per_n = d.cells_in_series * thermal_voltage_v(T_CELL_REF_C)
    if assumed_ideality_factor is None:
        source, candidates = "beta_voc", _solve_with_beta(d, a_per_n)
    else:
        if not IDEALITY_MIN <= assumed_ideality_factor <= IDEALITY_MAX:
            raise EngineError(
                f"assumed ideality factor must be between {IDEALITY_MIN} and {IDEALITY_MAX}"
            )
        source, candidates = "assumed", _candidates(d, assumed_ideality_factor * a_per_n)

    if not candidates:
        raise EngineError(
            "no single-diode solution reproduces these datasheet values "
            f"(ideality factor searched from {IDEALITY_MIN} to {IDEALITY_MAX})"
        )
    physical = [c for c in candidates if c.gsh > 0 and c.il > 0]
    if not physical:
        raise EngineError(
            "the datasheet values require a negative shunt resistance; solution rejected"
        )
    if len(physical) > 1:
        raise EngineError("more than one physical solution fits these values; result is ambiguous")
    c = physical[0]

    params = ReferenceParameters(
        photocurrent_a=c.il,
        saturation_current_a=c.i0,
        series_resistance_ohm=c.rs,
        shunt_resistance_ohm=1.0 / c.gsh,
        ideality_factor=c.a / a_per_n,
        cells_in_series=d.cells_in_series,
        alpha_sc_a_per_k=d.alpha_sc_a_per_k,
    )
    return _verify(d, params, source)


def _verify(d: Datasheet, params: ReferenceParameters, source: str) -> FitResult:
    """Judge the fit by simulating it, not by the residual the root finder reports."""
    stc = simulate(params, IRRADIANCE_REF_W_M2, T_CELL_REF_C, curve_points=2)
    warm = simulate(params, IRRADIANCE_REF_W_M2, T_CELL_REF_C + BETA_STEP_K, curve_points=2)
    implied_beta = (warm.v_oc_v - stc.v_oc_v) / BETA_STEP_K
    pairs = {
        "v_oc_v": (stc.v_oc_v, d.v_oc_v),
        "i_sc_a": (stc.i_sc_a, d.i_sc_a),
        "v_mp_v": (stc.v_mp_v, d.v_mp_v),
        "i_mp_a": (stc.i_mp_a, d.i_mp_a),
    }
    if d.beta_voc_v_per_k is not None:
        pairs["beta_voc_v_per_k"] = (implied_beta, d.beta_voc_v_per_k)
    worst = max(abs(model / sheet - 1) for model, sheet in pairs.values())

    warnings = []
    if source == "assumed":
        warnings.append(
            "Ideality factor is an ASSUMPTION: without beta_voc, a range of values fits the "
            "four STC points equally well."
        )
    if params.ideality_factor < 1:
        warnings.append(
            "Fitted ideality factor is below 1. This is a product of the fit, not a physical claim."
        )
    return FitResult(
        parameters=params,
        ideality_source=source,
        converged=worst < FIT_TOLERANCE_REL and stc.converged,
        residuals={name: model - sheet for name, (model, sheet) in pairs.items()},
        max_relative_residual=worst,
        implied_beta_voc_v_per_k=implied_beta,
        warnings=warnings,
    )
