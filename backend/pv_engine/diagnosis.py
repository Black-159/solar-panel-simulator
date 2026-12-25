"""What is wrong with a panel, from one measured I-V curve.

Each possible fault is a version of the panel model with one extra unknown (two for shade). All of
them are fitted to the same points, together with small corrections to the irradiance and
temperature readings, and the one that explains the curve best wins. A fault is reported only if
it beats the healthy panel clearly and costs a noticeable share of the power. If no single fault
fits, each one is tried again on a dirty panel, because outdoors many panels are. If that does not
help either, the answer is "unexplained", not the least bad guess.

The method compares with the healthy state of the same panel, so `ref` should be a fingerprint
(fingerprint.py), not only a datasheet fit.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from math import exp, log

import numpy as np
from scipy.optimize import least_squares

from .faults import HEALTHY, Fault, FaultyPanel, Layout, Shade, simulate_faulty
from .fingerprint import Conditions, Sensors, point_errors
from .measurement import MeasuredCurve
from .model import ReferenceParameters

# Neighbouring points share the same model error, so a curve does not hold 60 independent facts.
# The misfit counts as if it came from this many.
INDEPENDENT_POINTS = 12
# Below this share of lost power the field curves of healthy panels already look "faulty".
MIN_POWER_LOSS = 0.02
# Rms misfit, in units of the expected error: below the first there is nothing left to explain,
# above the second no explanation is accepted.
GOOD_MISFIT, MAX_MISFIT = 1.2, 3.0
# How much better a fault must score than the healthy panel, and than the next fault.
CLEAR_LEAD, LIKELY_LEAD = 10.0, 4.0

NAMES = ("healthy", "bad_connection", "leakage", "dirt", "shade", "shorted_group")


@dataclass(frozen=True)
class Explanation:
    name: str  # one of NAMES
    fault: Fault
    severity: float  # ohm for resistances, share of light for dirt and shade, groups when shorted
    severity_error: float  # one sigma, from the fit and the sensor errors
    dirt_error: float  # one sigma of fault.dirt, if dirt comes on top of another fault
    power_loss: float  # share of Pmax lost against the healthy panel in the same light
    misfit: float  # rms in units of the expected error; about 1 is as good as it gets
    score: float  # lower is better
    irradiance_w_m2: float  # the reading after the correction this explanation needed
    t_cell_c: float
    layout: Layout  # with the leakage of the shaded cell that fitted, so the curve can be redrawn


@dataclass(frozen=True)
class Diagnosis:
    verdict: str  # "healthy", "fault" or "unexplained"
    confidence: str  # "high", "medium" or "low"
    best: Explanation
    explanations: list[Explanation]  # the best one of every kind, best first
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Kind:
    """One type of fault as a fit problem in x (besides the two sensor corrections)."""

    name: str
    build: Callable[[np.ndarray], Fault]
    leak_of: Callable[[np.ndarray], float] | None  # reverse leakage per volt, if it is fitted
    starts: list[list[float]]
    low: list[float]
    high: list[float]
    severity: Callable[[np.ndarray], float]
    prior: Callable[[np.ndarray], list[float]] = lambda x: []
    dirty: bool = False

    @property
    def price(self) -> float:
        """What the unknowns cost in the comparison. No fit of this kind can score lower."""
        return log(INDEPENDENT_POINTS) * len(self.low)

    def on_a_dirty_panel(self) -> "_Kind":
        """The same fault with less light on every cell. The share of dirt is the last unknown."""
        return replace(
            self, dirty=True, build=lambda x: replace(self.build(x[:-1]), dirt=float(x[-1])),
            starts=[[*start, dirt] for start in self.starts for dirt in (0.08, 0.3)],
            low=[*self.low, 0.0], high=[*self.high, 0.95],
        )


def _kinds(layout: Layout, r_char: float, irradiance_known: bool) -> list[_Kind]:
    """r_char = Vmp/Imp puts resistances of any panel on the same scale: a series resistance of
    x*r_char costs about the share x of the power, and so does a leak of r_char/x."""
    kinds = [
        _Kind("healthy", lambda x: HEALTHY, None, [[]], [], [], lambda x: 0.0),
        _Kind("bad_connection", lambda x: Fault(series_ohm=x[0] * r_char), None,
              [[0.02], [0.1], [0.4], [1.0]], [0.0], [3.0], lambda x: x[0] * r_char),
        _Kind("leakage", lambda x: Fault(leak_ohm=r_char / x[0]), None,
              [[0.02], [0.1], [0.4], [1.0]], [1e-6], [5.0], lambda x: r_char / x[0]),
    ]
    if irradiance_known:
        kinds.append(_Kind("dirt", lambda x: Fault(dirt=x[0]), None,
                           [[0.05], [0.2], [0.5]], [0.0], [0.95], lambda x: x[0]))
    typical = log(layout.reverse_leakage_per_v)
    for k in range(1, layout.groups + 1):
        kinds.append(_Kind(
            "shade", lambda x, k=k: Fault(shade=Shade(float(np.clip(x[0], 0, 1)), k)),
            lambda x: exp(x[1]), [[f, typical] for f in (0.05, 0.12, 0.25, 0.4, 0.6, 0.85)],
            [0.0, typical - 3], [1.0, typical + 3], lambda x: x[0],
            # How much a shaded cell leaks differs from cell to cell by about a factor of two.
            prior=lambda x: [(x[1] - typical) / 0.7],
        ))
    for k in range(1, layout.groups):
        kinds.append(_Kind("shorted_group", lambda x, k=k: Fault(shorted_groups=k), None, [[]],
                           [], [], lambda x, k=k: float(k)))
    return kinds


def diagnose(
    curve: MeasuredCurve,
    ref: ReferenceParameters,
    layout: Layout | None = None,
    sensors: Sensors | None = None,
    points: int = 60,
) -> Diagnosis:
    layout, sensors = layout or Layout(), sensors or Sensors()
    v, i = curve.thinned(points)
    expected_error = point_errors(v, i)
    conditions = Conditions(curve, ref, sensors)
    healthy = simulate_faulty(ref, *conditions.at([0.0, 0.0]), layout)
    r_char = healthy.v_mp_v / healthy.i_mp_a

    def panel_layout(kind: _Kind, x: np.ndarray) -> Layout:
        if kind.leak_of is None:
            return layout
        return replace(layout, reverse_leakage_per_v=kind.leak_of(x[2:]))

    def panel(kind: _Kind, x: np.ndarray) -> FaultyPanel:
        return FaultyPanel(ref, *conditions.at(x), panel_layout(kind, x), kind.build(x[2:]))

    def fit(kind: _Kind):
        def residuals(x: np.ndarray) -> np.ndarray:
            misfit = (panel(kind, x).current_at_voltages(v) - i) / expected_error
            weight = np.sqrt(INDEPENDENT_POINTS / v.size)
            return np.concatenate([weight * misfit, conditions.penalty(x), kind.prior(x[2:])])

        # A coarse scan first: shade has one local minimum per bypass diode and per depth.
        starts = [np.array([0.0, 0.0, *start]) for start in kind.starts]
        x0 = min(starts, key=lambda x: float(np.sum(residuals(x) ** 2)))
        low, high = conditions.limits
        # 1e-6 is a thousand times finer than any severity error and saves a sixth of the time.
        return least_squares(residuals, x0, bounds=(low + kind.low, high + kind.high),
                             x_scale="jac", ftol=1e-6, xtol=1e-6, max_nfev=60)

    def explain(kind: _Kind) -> Explanation:
        best = fit(kind)
        g, t = conditions.at(best.x)
        x, fault = best.x[2:], kind.build(best.x[2:])
        wiring = panel_layout(kind, best.x)

        def power(of: Fault) -> float:
            return simulate_faulty(ref, g, t, wiring, of).p_max_w

        severity_error, dirt_error = _errors(best, kind)
        return Explanation(
            name=kind.name, fault=fault, severity=float(kind.severity(x)),
            severity_error=severity_error, dirt_error=dirt_error,
            power_loss=0.0 if fault == HEALTHY else 1 - power(fault) / power(HEALTHY),
            misfit=float(np.sqrt(np.sum(best.fun[:v.size] ** 2) / INDEPENDENT_POINTS)),
            score=float(2 * best.cost + kind.price), irradiance_w_m2=float(g), t_cell_c=float(t),
            layout=wiring,
        )

    kinds = _kinds(layout, r_char, conditions.irradiance_known)
    explanations = [explain(kind) for kind in kinds]
    best = min(explanations, key=lambda e: e.score)
    if conditions.irradiance_known and (
        best.misfit > GOOD_MISFIT or conditions.light_claim(best.irradiance_w_m2) < -2
    ):
        # Two faults always fit better than one, so together they must win clearly.
        limit = best.score - LIKELY_LEAD
        dirty = [k.on_a_dirty_panel() for k in kinds if k.name not in ("healthy", "dirt")]
        explanations += [
            e for e in (explain(k) for k in dirty if k.price < limit)
            if e.score < limit and _own_loss(e, ref) >= MIN_POWER_LOSS
        ]
    best_of_each = {e.name: e for e in sorted(explanations, key=lambda e: -e.score)}
    return _judge(list(best_of_each.values()), conditions, curve)


def _own_loss(e: Explanation, ref: ReferenceParameters) -> float:
    """Power lost to the fault itself, against a panel that is only dirty."""
    where = (ref, e.irradiance_w_m2, e.t_cell_c, e.layout)
    only_dirt = simulate_faulty(*where, Fault(dirt=e.fault.dirt))
    return 1 - simulate_faulty(*where, e.fault).p_max_w / only_dirt.p_max_w


def _errors(solution, kind: _Kind) -> tuple[float, float]:
    """One sigma of the severity, in the unit it is reported in, and of the dirt on top."""
    if not kind.low:
        return 0.0, 0.0
    variance = np.diag(np.linalg.pinv(solution.jac.T @ solution.jac))
    sigma = np.sqrt(np.maximum(variance, 0.0))[2:]
    x = solution.x[2:]
    ahead = x.copy()
    ahead[0] += (step := 1e-4 * max(abs(x[0]), 1e-3))
    severity = abs(kind.severity(ahead) - kind.severity(x)) / step * sigma[0]
    return float(severity), float(sigma[-1]) if kind.dirty else 0.0


def _judge(explanations: list[Explanation], conditions: Conditions, curve: MeasuredCurve
           ) -> Diagnosis:
    healthy = next(e for e in explanations if e.name == "healthy")
    faults = sorted((e for e in explanations if e.name != "healthy"), key=lambda e: e.score)
    # A tiny fault can always polish the fit a little. It is not worth reporting.
    real = [e for e in faults if e.power_loss >= MIN_POWER_LOSS]

    best, verdict = healthy, "healthy"
    if real and healthy.score - real[0].score > LIKELY_LEAD:
        best, verdict = real[0], "fault"
    rivals = [e.score for e in [healthy, *real] if e is not best]
    lead = min(rivals) - best.score if rivals else np.inf
    confidence = "high" if lead > CLEAR_LEAD else "medium" if lead > LIKELY_LEAD else "low"
    if best.misfit > MAX_MISFIT:
        verdict, confidence = "unexplained", "low"

    warnings = []
    if not conditions.irradiance_known:
        warnings.append("No irradiance reading: dirt cannot be told from weak sunlight.")
    if curve.t_cell_c is None:
        warnings.append("No temperature reading: a warm panel and a voltage loss look alike.")
    order = sorted(explanations, key=lambda e: (e is not best, e.score))
    return Diagnosis(verdict, confidence, best, order, warnings)
