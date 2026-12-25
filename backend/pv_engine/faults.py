"""A panel with faults: shade behind bypass diodes, bad connections, leakage, dirt.

solver.py treats the module as one large diode. That stops working once the cells differ, so
here the module is a string of cells. The current is the same in every cell of a string, which
makes it the natural parameter: at a given current each cell has its own voltage, the voltages
add up, and a bypass diode clamps the group of cells it protects.

Without a fault the result equals solver.simulate; tests/test_faults.py checks that.
Equations and sources: docs/fault-model.md.
"""

from dataclasses import dataclass
from math import inf, isfinite

import numpy as np

from .errors import EngineError
from .model import OperatingParameters, ReferenceParameters, translate
from .solver import _root

# Close to the median over the measured curves of a shaded panel (docs/field-validation.md,
# section 4). A share of the 1000 W/m2 photocurrent, so it carries over to cells of another size.
REVERSE_LEAKAGE_PER_V = 0.0066

# Silicon cells start to break down somewhere beyond this reverse voltage. Only the ohmic leakage
# below it is modelled. Bypass diodes over 24 cells or fewer keep a shaded cell out of that range.
REVERSE_VOLTAGE_LIMIT_V = 15.0

_NEWTON_TOLERANCE_V = 1e-14
_NEWTON_RTOL = 8 * np.finfo(float).eps  # a dark cell can sit at -100 V, where 1e-14 V is rounding
_NEWTON_MAX_ITERATIONS = 100
_GRID_POINTS = 400


@dataclass(frozen=True)
class Layout:
    """How the cells are wired. A group is the set of cells behind one bypass diode."""

    bypass_diodes: int = 3  # 0 = none, as on many small panels
    bypass_drop_v: float = 0.5
    reverse_leakage_per_v: float = REVERSE_LEAKAGE_PER_V

    def __post_init__(self) -> None:
        if self.bypass_diodes < 0:
            raise EngineError("bypass_diodes must be zero or positive")
        if not (isfinite(self.bypass_drop_v) and self.bypass_drop_v >= 0):
            raise EngineError("bypass_drop_v must be zero or positive")
        if not (isfinite(self.reverse_leakage_per_v) and self.reverse_leakage_per_v > 0):
            raise EngineError("reverse_leakage_per_v must be positive")

    @property
    def groups(self) -> int:
        return max(1, self.bypass_diodes)

    def cells_per_group(self, cells_in_series: int) -> int:
        if cells_in_series % self.groups:
            raise EngineError(
                f"{cells_in_series} cells cannot be split evenly over {self.groups} bypass diodes"
            )
        return cells_in_series // self.groups


@dataclass(frozen=True)
class Shade:
    """The same number of equally shaded cells in one or more groups."""

    fraction: float  # share of the light the shaded cells lose, 0 to 1
    groups: int = 1
    cells: int = 1  # shaded cells in each of those groups


@dataclass(frozen=True)
class Fault:
    """Everything that can be wrong at once. The default is a healthy panel."""

    series_ohm: float = 0.0  # bad connector or cable, outside the module
    leak_ohm: float = inf  # current path across the module terminals
    dirt: float = 0.0  # share of the light the whole module loses, 0 to 1
    shade: Shade | None = None
    shorted_groups: int = 0  # groups lost to a bypass diode that failed as a short circuit

    def __post_init__(self) -> None:
        if not (isfinite(self.series_ohm) and self.series_ohm >= 0):
            raise EngineError("series_ohm must be zero or positive")
        if not self.leak_ohm > 0:
            raise EngineError("leak_ohm must be positive")
        if not 0 <= self.dirt < 1:
            raise EngineError("dirt must be at least 0 and below 1")
        if self.shorted_groups < 0:
            raise EngineError("shorted_groups must be zero or positive")
        if self.shade is not None:
            if not 0 <= self.shade.fraction <= 1:
                raise EngineError("the shaded fraction must lie between 0 and 1")
            if self.shade.groups < 1 or self.shade.cells < 1:
                raise EngineError("shade needs at least one group and one cell")


HEALTHY = Fault()


@dataclass(frozen=True)
class Peak:
    """A local maximum of the P-V curve."""

    v_v: float
    i_a: float
    p_w: float
    bypassed_groups: int


@dataclass(frozen=True)
class HotCell:
    """A shaded cell driven backwards by the others. It absorbs power instead of making it."""

    reverse_voltage_v: float
    power_w: float


@dataclass(frozen=True)
class FaultResult:
    v_oc_v: float
    i_sc_a: float
    v_mp_v: float  # of the highest peak
    i_mp_a: float
    p_max_w: float
    fill_factor: float | None
    peaks: tuple[Peak, ...]  # from the Voc side to the Isc side
    hot_cell_at_mpp: HotCell | None
    hot_cell_worst: HotCell | None  # once the string current forces the bypass diode to conduct
    voltage_v: np.ndarray
    current_a: np.ndarray
    power_w: np.ndarray
    converged: bool
    max_curve_residual_a: float
    warnings: list[str]

    @property
    def tracker_stops_at(self) -> Peak | None:
        """Where a tracker that climbs from Voc settles: at the first peak, not the best one."""
        return self.peaks[0] if self.peaks else None


class _Cell:
    """One cell: the module parameters divided by the number of cells in series."""

    def __init__(self, p: OperatingParameters, cells: int, reverse_conductance_s: float):
        self.il, self.i0 = p.photocurrent_a, p.saturation_current_a
        self.rs, self.a = p.series_resistance_ohm / cells, p.modified_ideality_v / cells
        self.g_forward, self.g_reverse = cells * p.shunt_conductance_s, reverse_conductance_s

    def current_a(self, diode_voltage_v):
        """I(Vd) for a forward biased cell, the explicit direction."""
        vd = np.asarray(diode_voltage_v, dtype=float)
        return self.il - self.i0 * np.expm1(vd / self.a) - vd * self.g_forward

    def diode_voltage_v(self, current_a):
        """Vd(I) by Newton. Above the photocurrent the cell is reverse biased and only leaks.

        The current is a concave, falling function of Vd. From any start right of the root
        Newton therefore walks left onto it and cannot overshoot. The diode alone and the shunt
        alone each give such a start; the smaller one is closer.
        """
        surplus = self.il - np.asarray(current_a, dtype=float)
        g = np.where(surplus >= 0, self.g_forward, self.g_reverse)
        with np.errstate(divide="ignore", invalid="ignore"):
            shunt_only = np.where(g > 0, surplus / g, inf)
            diode_only = self.a * np.log1p(np.maximum(surplus, 0.0) / self.i0)
        vd = np.where(surplus > 0, np.minimum(diode_only, shunt_only), np.minimum(shunt_only, 0.0))
        for _ in range(_NEWTON_MAX_ITERATIONS):
            growth = self.i0 * np.exp(vd / self.a)
            step = (surplus - (growth - self.i0) - vd * g) / (growth / self.a + g)
            vd = vd + step
            if np.all(np.abs(step) <= _NEWTON_TOLERANCE_V + _NEWTON_RTOL * np.abs(vd)):
                return vd
        raise EngineError("cell voltage did not converge")

    def voltage_and_slope(self, current_a):
        """V and dV/dI."""
        vd = self.diode_voltage_v(current_a)
        g = np.where(np.asarray(current_a) <= self.il, self.g_forward, self.g_reverse)
        conductance = self.i0 / self.a * np.exp(vd / self.a) + g
        return vd - current_a * self.rs, -1 / conductance - self.rs

    def residual_a(self, current_a):
        """How badly the solved voltage violates the cell equation, in amperes."""
        vd = self.diode_voltage_v(current_a)
        g = np.where(np.asarray(current_a) <= self.il, self.g_forward, self.g_reverse)
        return self.il - self.i0 * np.expm1(vd / self.a) - vd * g - current_a


@dataclass(frozen=True)
class _Group:
    """`count` identical groups of cells, each behind its own bypass diode."""

    count: int
    bright: _Cell
    bright_cells: int
    shaded: _Cell | None
    shaded_cells: int
    clamp_v: float

    @property
    def dark(self) -> bool:
        return self.bright_cells == 0 and self.shaded is not None and self.shaded.il == 0

    def free_voltage_and_slope(self, current_a):
        v, s = self.bright.voltage_and_slope(current_a)
        v, s = self.bright_cells * v, self.bright_cells * s
        if self.shaded is not None:
            v_shaded, s_shaded = self.shaded.voltage_and_slope(current_a)
            v, s = v + self.shaded_cells * v_shaded, s + self.shaded_cells * s_shaded
        return v, s

    def voltage_and_slope(self, current_a):
        v, s = self.free_voltage_and_slope(current_a)
        bypassed = v < self.clamp_v
        return np.where(bypassed, self.clamp_v, v), np.where(bypassed, 0.0, s)


class FaultyPanel:
    """A panel under one set of conditions. Everything is a function of the string current."""

    def __init__(
        self, ref: ReferenceParameters, irradiance_w_m2: float, t_cell_c: float,
        layout: Layout, fault: Fault,
    ):
        cells = layout.cells_per_group(ref.cells_in_series)
        shade = fault.shade if fault.shade is not None and fault.shade.fraction > 0 else None
        shaded_groups = 0 if shade is None else shade.groups
        clean_groups = layout.groups - shaded_groups - fault.shorted_groups
        if fault.shorted_groups >= layout.groups:
            raise EngineError("at least one group must still work")
        if clean_groups < 0:
            raise EngineError("more groups are shaded or shorted than the panel has")
        if shade is not None and shade.cells > cells:
            raise EngineError(f"a group has only {cells} cells")

        light = irradiance_w_m2 * (1 - fault.dirt)
        reverse_s = layout.reverse_leakage_per_v * ref.photocurrent_a

        def cell(irradiance: float) -> _Cell:
            return _Cell(translate(ref, irradiance, t_cell_c), ref.cells_in_series, reverse_s)

        clamp = -layout.bypass_drop_v if layout.bypass_diodes else -inf
        self.bright, self.groups, self.shaded_group = cell(light), [], None
        if clean_groups:
            self.groups.append(_Group(clean_groups, self.bright, cells, None, 0, clamp))
        if shade is not None:
            self.shaded_group = _Group(
                shaded_groups, self.bright, cells - shade.cells,
                cell(light * (1 - shade.fraction)), shade.cells, clamp,
            )
            self.groups.append(self.shaded_group)
        self.leak_s, self.series_ohm = 1 / fault.leak_ohm, fault.series_ohm

    def terminal(self, string_current_a):
        """V, I and their slopes at the terminals, after the leak and the bad connection."""
        i = np.asarray(string_current_a, dtype=float)
        v, dv = np.zeros_like(i), np.zeros_like(i)
        for group in self.groups:
            v_group, s_group = group.voltage_and_slope(i)
            v, dv = v + group.count * v_group, dv + group.count * s_group
        i_out, di_out = i - v * self.leak_s, 1 - dv * self.leak_s
        return v - i_out * self.series_ohm, i_out, dv - di_out * self.series_ohm, di_out

    def current_at_voltages(self, voltage_v, points: int = 100) -> np.ndarray:
        """Terminal current at many voltages at once, for curve fitting.

        Interpolates between explicit points and then takes two Newton steps, which leaves an error
        far below any sensor. simulate_faulty is the exact path. The points run past Voc, so that a
        fit that starts with too low a Voc still sees which way to go.
        """
        target = np.asarray(voltage_v, dtype=float)
        grid = self._string_currents(-4 * self.bright.il, self.bright.il, points)
        v = self.terminal(grid)[0]
        order = np.argsort(v, kind="stable")
        string = np.interp(target, v[order], grid[order])
        reach = np.interp(string, grid, np.gradient(grid))  # never jump past the next point
        for _ in range(2):
            v, i_out, dv, di = self.terminal(string)
            # Where every group is bypassed the curve is flat in V and there is nothing to solve.
            step = np.where(dv < -1e-9, (target - v) / np.minimum(dv, -1e-9), 0.0)
            step = np.clip(step, -reach, reach)
            string = string + step
        return i_out + di * step

    def _string_currents(self, low_a: float, high_a: float, points: int) -> np.ndarray:
        """Currents that resolve the knee of every kind of cell: even steps in diode voltage."""
        kinds = [self.bright] + ([self.shaded_group.shaded] if self.shaded_group else [])
        parts = [np.array([low_a, high_a])]
        for kind in kinds:
            top = min(high_a, kind.il)
            if top > low_a:
                vd = np.linspace(*kind.diode_voltage_v(np.array([top, low_a])), points)
                parts.append(kind.current_a(vd))
            if high_a > kind.il:
                # Here the cell only leaks. The group reaches its bypass voltage within a small
                # part of an ampere, so the points crowd towards the start.
                start = max(kind.il, low_a)
                parts.append(start + (high_a - start) * np.linspace(0, 1, points // 3) ** 3)
        return np.unique(np.clip(np.concatenate(parts), low_a, high_a))

    def bypass_starts_a(self, low_a: float, high_a: float) -> float | None:
        """String current at which the bypass diode of the shaded group begins to conduct."""
        group = self.shaded_group
        if group is None or not isfinite(group.clamp_v):
            return None

        def margin(i: float) -> float:
            return float(group.free_voltage_and_slope(i)[0]) - group.clamp_v

        if margin(low_a) <= 0 or margin(high_a) >= 0:
            return None
        return _root(margin, low_a, high_a)[0]

    def hot_cell(self, string_current_a: float, bypass_starts_a: float | None) -> HotCell | None:
        if self.shaded_group is None:
            return None
        # Beyond this current the diode carries the difference and the cell sees no more.
        limit = inf if bypass_starts_a is None else bypass_starts_a
        i = min(string_current_a, limit)
        v = float(self.shaded_group.shaded.voltage_and_slope(i)[0])
        return HotCell(-v, -v * i) if v < 0 else None


def simulate_faulty(
    ref: ReferenceParameters,
    irradiance_w_m2: float,
    t_cell_c: float,
    layout: Layout | None = None,
    fault: Fault = HEALTHY,
) -> FaultResult:
    """Curve, every local power maximum and the heat in a shaded cell."""
    layout = layout or Layout()
    panel = FaultyPanel(ref, irradiance_w_m2, t_cell_c, layout, fault)
    top = panel.bright.il
    if top == 0 or all(group.dark for group in panel.groups):
        zero = np.zeros(1)
        return FaultResult(0.0, 0.0, 0.0, 0.0, 0.0, None, (), None, None, zero, zero, zero,
                           True, 0.0, ["No cell gets light: no curve."])

    def terminal(i: float) -> tuple[float, float, float, float]:
        return tuple(float(x) for x in panel.terminal(i))

    # Both ends are bracketed: V falls and I rises with the string current, and at the
    # photocurrent of the unshaded cells no group is left with a positive voltage.
    i_open, open_ok, _ = _root(lambda i: terminal(i)[1], 0.0, top)
    i_short, short_ok, _ = _root(lambda i: terminal(i)[0], i_open, top)
    kink = panel.bypass_starts_a(i_open, i_short)

    grid = panel._string_currents(i_open, i_short, _GRID_POINTS)
    if kink is not None:
        # On the kink itself rounding decides whether the diode conducts, and the slope jumps with
        # it. So the grid gets one point on each side instead.
        grid = grid[np.abs(grid - kink) > 2e-9 * kink]
        grid = np.append(grid, [kink * (1 - 1e-9), kink * (1 + 1e-9)])
        grid = np.unique(np.clip(grid, i_open, i_short))

    def power_slope(i: float) -> float:
        v, i_out, dv, di = terminal(i)
        return i_out * dv + v * di

    def maximum_between(low: float, high: float) -> tuple[float, bool]:
        # A maximum can sit on a grid point, where the slope is zero give or take rounding.
        if power_slope(low) <= 0:
            return low, True
        if power_slope(high) >= 0:
            return high, True
        at, ok, _ = _root(power_slope, low, high)
        return at, ok

    # Going from Voc to Isc, each change of slope from rising to falling is a local maximum. A
    # diode that starts to conduct bends the curve the other way, so no maximum sits on a kink.
    v, i_out, dv, di = panel.terminal(grid)
    slope = i_out * dv + v * di
    peaks, peaks_ok = [], True
    for k in np.nonzero((slope[:-1] > 0) & (slope[1:] <= 0))[0]:
        at, ok = maximum_between(float(grid[k]), float(grid[k + 1]))
        peaks_ok &= ok
        v_peak, i_peak, _, _ = terminal(at)
        bypassed = panel.shaded_group.count if kink is not None and at > kink else 0
        peaks.append((at, Peak(v_peak, i_peak, v_peak * i_peak, bypassed)))
    if not peaks:
        raise EngineError("no power maximum found; the fault leaves no usable curve")
    best_at, best = max(peaks, key=lambda item: item[1].p_w)

    grid = np.unique(np.append(grid, [at for at, _ in peaks]))
    v, i_out, _, _ = panel.terminal(grid)
    voltage, current = v[::-1].copy(), i_out[::-1].copy()  # rising voltage, like solver.simulate
    voltage[0], current[-1] = 0.0, 0.0  # remove rounding noise such as V = -1e-15
    cells = [panel.bright] + ([panel.shaded_group.shaded] if panel.shaded_group else [])
    residual = max(float(np.max(np.abs(c.residual_a(grid)))) for c in cells)

    worst = panel.hot_cell(i_short, kink)
    warnings = []
    if worst is not None and worst.reverse_voltage_v > REVERSE_VOLTAGE_LIMIT_V:
        warnings.append(
            f"The shaded cell sees {worst.reverse_voltage_v:.0f} V in reverse. Breakdown beyond "
            f"about {REVERSE_VOLTAGE_LIMIT_V:.0f} V is not modelled, so its heat is a rough figure."
        )
    v_oc, i_sc = float(voltage[-1]), float(current[0])
    return FaultResult(
        v_oc_v=v_oc, i_sc_a=i_sc, v_mp_v=best.v_v, i_mp_a=best.i_a, p_max_w=best.p_w,
        fill_factor=best.p_w / (v_oc * i_sc),
        peaks=tuple(peak for _, peak in peaks),
        hot_cell_at_mpp=panel.hot_cell(best_at, kink), hot_cell_worst=worst,
        voltage_v=voltage, current_a=current, power_w=voltage * current,
        converged=open_ok and short_ok and peaks_ok and residual < 1e-9,
        max_curve_residual_a=residual, warnings=warnings,
    )
