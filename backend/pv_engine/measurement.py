"""A measured I-V curve: checks, thinning and characteristic points. No panel model in here."""

from dataclasses import dataclass

import numpy as np

from .errors import EngineError

MIN_POINTS = 10


@dataclass(frozen=True)
class MeasuredCurve:
    """Points in order of rising voltage. Irradiance and temperature are None if not measured."""

    voltage_v: np.ndarray
    current_a: np.ndarray
    irradiance_w_m2: float | None = None
    t_cell_c: float | None = None

    def __post_init__(self) -> None:
        v = np.asarray(self.voltage_v, dtype=float)
        i = np.asarray(self.current_a, dtype=float)
        if v.ndim != 1 or v.shape != i.shape:
            raise EngineError("voltage and current must be two lists of the same length")
        if not (np.all(np.isfinite(v)) and np.all(np.isfinite(i))):
            raise EngineError("the curve contains values that are not numbers")
        order = np.argsort(v, kind="stable")
        object.__setattr__(self, "voltage_v", v[order])
        object.__setattr__(self, "current_a", i[order])
        if np.count_nonzero(self._inside) < MIN_POINTS:
            raise EngineError(
                f"a curve needs at least {MIN_POINTS} points with positive voltage and current"
            )
        if not (v[order[-1]] > 0 and i[(v >= 0) & (i >= 0)].max() > 0):
            raise EngineError("the curve shows no voltage or no current")
        if self.irradiance_w_m2 is not None and not self.irradiance_w_m2 > 0:
            raise EngineError("the measured irradiance must be positive")

    @property
    def _inside(self) -> np.ndarray:
        return (self.voltage_v >= 0) & (self.current_a >= 0)

    def thinned(self, points: int = 60) -> tuple[np.ndarray, np.ndarray]:
        """At most `points` averages, spread evenly along the curve.

        A tracer puts most of its samples where the load moves slowly. Without this step those
        parts would dominate a fit. V/Voc - I/Isc grows steadily along the curve, so equal bins
        of it treat the flat, the bent and the steep part alike, and averaging removes noise.
        """
        v, i = self.voltage_v[self._inside], self.current_a[self._inside]
        along = v / v.max() - i / i.max()
        edges = np.linspace(along.min(), along.max(), points + 1)
        bins = np.clip(np.digitize(along, edges) - 1, 0, points - 1)
        count = np.bincount(bins, minlength=points)
        used = count > 0
        v_mean = np.bincount(bins, v, points)[used] / count[used]
        i_mean = np.bincount(bins, i, points)[used] / count[used]
        order = np.argsort(v_mean, kind="stable")
        return v_mean[order], i_mean[order]


@dataclass(frozen=True)
class CharacteristicPoints:
    v_oc_v: float
    i_sc_a: float
    v_mp_v: float
    i_mp_a: float
    p_max_w: float
    fill_factor: float
    # Lowest measured voltage as a share of Voc, and lowest current as a share of Isc. A load
    # with resistance cannot reach a true short circuit, so both ends may be extrapolated.
    voltage_gap: float
    current_gap: float


def characteristic_points(curve: MeasuredCurve) -> CharacteristicPoints:
    """Voc, Isc and the MPP from the measured points alone."""
    # Many tracers sweep a little past both ends, and the first samples there can be spikes.
    v, i = curve.voltage_v[curve._inside], curve.current_a[curve._inside]
    flat = v <= v.min() + 0.15 * v.max()
    if np.count_nonzero(flat) < 2 or v.min() > 0.5 * v.max():
        raise EngineError("the curve does not come close enough to short circuit to find Isc")
    i_sc = np.polyfit(v[flat], i[flat], 1)[-1]

    i_low, i_top = i.min(), np.median(i[flat])
    if i_low > 0.5 * i_top:
        raise EngineError("the curve does not come close enough to open circuit to find Voc")
    near = (curve.voltage_v > 0) & (np.abs(curve.current_a - i_low) <= 0.25 * i_top)
    v_near, i_near = curve.voltage_v[near], curve.current_a[near]
    if v_near.size < 3:  # even voltage steps leave few points on the steep part
        last = np.argsort(i, kind="stable")[:3]
        v_near, i_near = v[last], i[last]
    v_oc = np.polyfit(i_near, v_near, 2)[-1]

    v_mp, p_max = _power_maximum(v, i)
    return CharacteristicPoints(
        v_oc_v=float(v_oc), i_sc_a=float(i_sc), v_mp_v=v_mp, i_mp_a=p_max / v_mp, p_max_w=p_max,
        fill_factor=p_max / float(v_oc * i_sc),
        voltage_gap=float(v.min() / v_oc), current_gap=float(i_low / i_sc),
    )


def _power_maximum(v: np.ndarray, i: np.ndarray) -> tuple[float, float]:
    """MPP from a fourth-order polynomial through the points around it, the way ASTM E1036 does.

    The largest single product V*I would count noise as extra power.
    """
    power = v * i
    k = int(np.argmax(power))
    near = (v > 0.75 * v[k]) & (v < 1.15 * v[k]) & (i > 0.75 * i[k]) & (i < 1.15 * i[k])
    if np.count_nonzero(near) >= 8:
        top = np.polynomial.Polynomial.fit(v[near], power[near], 4)
        flat = top.deriv().roots()
        flat = flat[np.abs(flat.imag) < 1e-9].real
        flat = flat[(flat >= v[near].min()) & (flat <= v[near].max())]
        if flat.size:
            best = float(flat[np.argmax(top(flat))])
            # A shaded panel can have a kink next to its maximum, which no polynomial follows.
            samples = power[max(k - 1, 0) : k + 2].mean()
            if abs(top(best) / samples - 1) < 0.004:
                return best, float(top(best))
    return float(v[k]), float(power[k])
