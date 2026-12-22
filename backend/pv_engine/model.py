"""Single-diode equation and De Soto translation. All parameters are module level.

Working with the diode voltage Vd = V + I*Rs makes both I(Vd) and V(Vd) explicit
(Bishop's method), so the implicit equation only has to be solved at special points.
"""

from dataclasses import dataclass
from math import exp, inf, isfinite

import numpy as np
from scipy import constants

from .errors import EngineError

BOLTZMANN_EV_PER_K = constants.value("Boltzmann constant in eV/K")
ZERO_CELSIUS_K = constants.zero_Celsius

IRRADIANCE_REF_W_M2 = 1000.0
T_CELL_REF_C = 25.0

# Crystalline silicon (De Soto 2006). Other technologies need other values.
EG_REF_EV = 1.121
EG_TEMP_COEFF_PER_K = -0.0002677


def thermal_voltage_v(t_cell_c: float) -> float:
    """kT/q of one junction. Numerically equal to kT expressed in eV."""
    return BOLTZMANN_EV_PER_K * (t_cell_c + ZERO_CELSIUS_K)


def _require_positive(**values: float) -> None:
    for name, value in values.items():
        if not (isfinite(value) and value > 0):
            raise EngineError(f"{name} must be a positive finite number, got {value}")


@dataclass(frozen=True)
class ReferenceParameters:
    """The five parameters at reference conditions, plus what is needed to translate them.

    Resistances are for the whole module (cell value times cells_in_series). The ideality
    factor belongs to one cell; the module sees it through modified_ideality_v = n*Ns*kT/q.
    """

    photocurrent_a: float
    saturation_current_a: float
    series_resistance_ohm: float
    shunt_resistance_ohm: float
    ideality_factor: float
    cells_in_series: int
    alpha_sc_a_per_k: float
    irradiance_ref_w_m2: float = IRRADIANCE_REF_W_M2
    t_cell_ref_c: float = T_CELL_REF_C

    def __post_init__(self) -> None:
        _require_positive(
            photocurrent_a=self.photocurrent_a,
            saturation_current_a=self.saturation_current_a,
            ideality_factor=self.ideality_factor,
            cells_in_series=self.cells_in_series,
            irradiance_ref_w_m2=self.irradiance_ref_w_m2,
        )
        # Rs = 0 and Rsh = inf are the ideal-cell limits, so they are allowed.
        if not (isfinite(self.series_resistance_ohm) and self.series_resistance_ohm >= 0):
            raise EngineError("series_resistance_ohm must be zero or positive")
        if not self.shunt_resistance_ohm > 0:
            raise EngineError("shunt_resistance_ohm must be positive")
        if not isfinite(self.alpha_sc_a_per_k):
            raise EngineError("alpha_sc_a_per_k must be finite")
        if not (isfinite(self.t_cell_ref_c) and self.t_cell_ref_c > -ZERO_CELSIUS_K):
            raise EngineError("t_cell_ref_c must be above absolute zero")

    @property
    def modified_ideality_v(self) -> float:
        return self.ideality_factor * self.cells_in_series * thermal_voltage_v(self.t_cell_ref_c)


@dataclass(frozen=True)
class OperatingParameters:
    """The five parameters at one irradiance and cell temperature."""

    photocurrent_a: float
    saturation_current_a: float
    series_resistance_ohm: float
    shunt_resistance_ohm: float
    modified_ideality_v: float

    @property
    def shunt_conductance_s(self) -> float:
        return 1.0 / self.shunt_resistance_ohm

    def current_a(self, diode_voltage_v):
        """I(Vd). expm1 keeps precision near Vd = 0, where exp(x) - 1 cancels."""
        return (
            self.photocurrent_a
            - self.saturation_current_a * np.expm1(diode_voltage_v / self.modified_ideality_v)
            - diode_voltage_v * self.shunt_conductance_s
        )

    def terminal_voltage_v(self, diode_voltage_v):
        return diode_voltage_v - self.current_a(diode_voltage_v) * self.series_resistance_ohm

    def junction_conductance_s(self, diode_voltage_v):
        """-dI/dVd: diode plus shunt conductance."""
        a = self.modified_ideality_v
        return (
            self.saturation_current_a / a * np.exp(diode_voltage_v / a) + self.shunt_conductance_s
        )

    def equation_residual_a(self, voltage_v, current_a):
        """How badly a (V, I) pair violates the single-diode equation, in amperes."""
        return self.current_a(voltage_v + current_a * self.series_resistance_ohm) - current_a


def saturation_current_ratio(t_cell_c: float, t_cell_ref_c: float) -> float:
    """I0(T) / I0(T_ref): the cubic term times the band gap exponential."""
    t, t_ref = t_cell_c + ZERO_CELSIUS_K, t_cell_ref_c + ZERO_CELSIUS_K
    eg = EG_REF_EV * (1 + EG_TEMP_COEFF_PER_K * (t - t_ref))
    return (t / t_ref) ** 3 * exp((EG_REF_EV / t_ref - eg / t) / BOLTZMANN_EV_PER_K)


def translate(
    ref: ReferenceParameters, irradiance_w_m2: float, t_cell_c: float
) -> OperatingParameters:
    """De Soto translation. The spectral (air mass) modifier is taken as 1."""
    if not (isfinite(irradiance_w_m2) and irradiance_w_m2 >= 0):
        raise EngineError(f"irradiance_w_m2 must be zero or positive, got {irradiance_w_m2}")
    if not (isfinite(t_cell_c) and t_cell_c > -ZERO_CELSIUS_K):
        raise EngineError(f"t_cell_c must be above absolute zero, got {t_cell_c}")

    sun = irradiance_w_m2 / ref.irradiance_ref_w_m2
    dt = t_cell_c - ref.t_cell_ref_c
    full_sun_photocurrent = ref.photocurrent_a + ref.alpha_sc_a_per_k * dt
    if full_sun_photocurrent <= 0:
        raise EngineError("alpha_sc makes the photocurrent non-positive at this cell temperature")
    saturation = ref.saturation_current_a * saturation_current_ratio(t_cell_c, ref.t_cell_ref_c)
    if not (isfinite(saturation) and saturation > 0):
        raise EngineError("saturation current is outside the representable range here")

    return OperatingParameters(
        photocurrent_a=sun * full_sun_photocurrent,
        saturation_current_a=saturation,
        series_resistance_ohm=ref.series_resistance_ohm,
        # Rsh grows as light fades; in the dark limit it is an open circuit.
        shunt_resistance_ohm=ref.shunt_resistance_ohm / sun if sun > 0 else inf,
        modified_ideality_v=ref.modified_ideality_v
        * (t_cell_c + ZERO_CELSIUS_K)
        / (ref.t_cell_ref_c + ZERO_CELSIUS_K),
    )
