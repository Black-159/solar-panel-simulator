"""Request and response bodies. Every field name carries its unit."""

from dataclasses import asdict
from math import inf

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from pv_engine import Datasheet, Fault, MeasuredCurve, ReferenceParameters, Sensors, Shade


class Strict(BaseModel):
    # A misspelled field must fail loudly instead of silently falling back to a default.
    model_config = ConfigDict(extra="forbid")


class DatasheetIn(Strict):
    v_oc_v: FiniteFloat = Field(gt=0, le=2000)
    i_sc_a: FiniteFloat = Field(gt=0, le=100)
    v_mp_v: FiniteFloat = Field(gt=0, le=2000)
    i_mp_a: FiniteFloat = Field(gt=0, le=100)
    cells_in_series: int = Field(ge=1, le=1000)
    alpha_sc_a_per_k: FiniteFloat = Field(ge=-1, le=1)
    beta_voc_v_per_k: FiniteFloat | None = Field(default=None, ge=-10, lt=0)

    def to_engine(self) -> Datasheet:
        return Datasheet(**self.model_dump())


class FitRequest(Strict):
    datasheet: DatasheetIn
    assumed_ideality_factor: FiniteFloat | None = Field(
        default=None, description="Only when beta_voc is unknown. The result is then an assumption."
    )


class ParametersBody(Strict):
    """Module-level parameters at reference conditions; ideality_factor is per cell."""

    photocurrent_a: FiniteFloat = Field(gt=0, le=100)
    saturation_current_a: FiniteFloat = Field(ge=1e-30, le=1)
    series_resistance_ohm: FiniteFloat = Field(ge=0, le=1000)
    shunt_resistance_ohm: FiniteFloat = Field(gt=0, le=1e12)
    ideality_factor: FiniteFloat = Field(ge=0.1, le=5)
    cells_in_series: int = Field(ge=1, le=1000)
    alpha_sc_a_per_k: FiniteFloat = Field(ge=-1, le=1)
    irradiance_ref_w_m2: FiniteFloat = Field(default=1000.0, gt=0, le=2000)
    t_cell_ref_c: FiniteFloat = Field(default=25.0, ge=-40, le=100)

    def to_engine(self) -> ReferenceParameters:
        return ReferenceParameters(**self.model_dump())


class FitResponse(BaseModel):
    parameters: ParametersBody
    ideality_source: str
    converged: bool
    residuals: dict[str, float]
    max_relative_residual: float
    implied_beta_voc_v_per_k: float
    warnings: list[str]


class SimulateRequest(Strict):
    parameters: ParametersBody
    irradiance_w_m2: FiniteFloat = Field(ge=0, le=1500)
    t_cell_c: FiniteFloat = Field(ge=-40, le=100, description="Cell temperature, not ambient")
    area_m2: FiniteFloat | None = Field(default=None, gt=0, le=100)


class SolveOut(BaseModel):
    converged: bool
    iterations: int
    residual: float
    residual_unit: str


class SimulateResponse(BaseModel):
    irradiance_w_m2: float
    t_cell_c: float
    v_oc_v: float
    i_sc_a: float
    v_mp_v: float
    i_mp_a: float
    p_max_w: float
    fill_factor: float | None
    efficiency: float | None
    voltage_v: list[float]
    current_a: list[float]
    power_w: list[float]
    converged: bool
    max_curve_residual_a: float
    solves: dict[str, SolveOut]
    warnings: list[str]


class ModuleOut(BaseModel):
    id: str
    manufacturer: str
    model: str
    technology: str
    area_m2: float
    source_url: str
    source_note: str
    datasheet: DatasheetIn


# --- Faults, measured curves and diagnosis ---

MAX_POINTS = 20_000
MAX_CURVES = 20


class ShadeBody(Strict):
    fraction: FiniteFloat = Field(ge=0, le=1, description="Share of the light lost, 1 is dark")
    groups: int = Field(default=1, ge=1, le=20)
    cells: int = Field(default=1, ge=1, le=1000)


class FaultBody(Strict):
    series_ohm: FiniteFloat = Field(default=0, ge=0, le=1000)
    leak_ohm: FiniteFloat | None = Field(default=None, ge=0.01, le=1e9, description="null: no leak")
    dirt: FiniteFloat = Field(default=0, ge=0, le=0.95)
    shade: ShadeBody | None = None
    shorted_groups: int = Field(default=0, ge=0, le=20)

    def to_engine(self) -> Fault:
        return Fault(
            series_ohm=self.series_ohm, leak_ohm=inf if self.leak_ohm is None else self.leak_ohm,
            dirt=self.dirt, shade=Shade(**self.shade.model_dump()) if self.shade else None,
            shorted_groups=self.shorted_groups,
        )


class FaultRequest(Strict):
    parameters: ParametersBody
    irradiance_w_m2: FiniteFloat = Field(ge=0, le=1500)
    t_cell_c: FiniteFloat = Field(ge=-40, le=100, description="Cell temperature, not ambient")
    bypass_diodes: int = Field(default=3, ge=0, le=20, description="0 when the panel has none")
    fault: FaultBody = FaultBody()


class MeasureRequest(FaultRequest):
    points: int = Field(default=60, ge=10, le=2000)
    seed: int | None = Field(default=None, ge=0, le=2**32 - 1)


class PeakOut(BaseModel):
    v_v: float
    i_a: float
    p_w: float
    bypassed_groups: int


class HotCellOut(BaseModel):
    reverse_voltage_v: float
    power_w: float


class PanelCurve(BaseModel):
    v_oc_v: float
    i_sc_a: float
    v_mp_v: float
    i_mp_a: float
    p_max_w: float
    fill_factor: float | None
    voltage_v: list[float]
    current_a: list[float]
    power_w: list[float]


class FaultResponse(BaseModel):
    healthy: PanelCurve
    faulty: PanelCurve
    power_loss: float | None = Field(description="Share of Pmax lost; null without light")
    peaks: list[PeakOut]
    tracker_stops_at: PeakOut | None = Field(
        description="First maximum on the way down from Voc, where a simple tracker stays"
    )
    hot_cell_at_mpp: HotCellOut | None
    hot_cell_worst: HotCellOut | None
    converged: bool
    warnings: list[str]


class CurveBody(Strict):
    voltage_v: list[FiniteFloat] = Field(min_length=10, max_length=MAX_POINTS)
    current_a: list[FiniteFloat] = Field(min_length=10, max_length=MAX_POINTS)
    irradiance_w_m2: FiniteFloat | None = Field(default=None, gt=0, le=2000)
    t_cell_c: FiniteFloat | None = Field(default=None, ge=-60, le=150)

    def to_engine(self) -> MeasuredCurve:
        return MeasuredCurve(**self.model_dump())

    @classmethod
    def from_engine(cls, c: MeasuredCurve) -> "CurveBody":
        return cls(voltage_v=c.voltage_v.tolist(), current_a=c.current_a.tolist(),
                   irradiance_w_m2=c.irradiance_w_m2, t_cell_c=c.t_cell_c)


class SensorsBody(Strict):
    """One-sigma errors of the two readings that come with a curve."""

    irradiance_error: FiniteFloat = Field(default=0.02, ge=0.001, le=0.5)
    temperature_error_k: FiniteFloat = Field(default=2.0, ge=0.1, le=30)

    def to_engine(self) -> Sensors:
        return Sensors(**self.model_dump())


class DiagnoseRequest(Strict):
    parameters: ParametersBody = Field(
        description="The healthy panel. A fingerprint from /api/fingerprint, or a datasheet fit."
    )
    bypass_diodes: int = Field(default=3, ge=0, le=20)
    curve: CurveBody
    sensors: SensorsBody = SensorsBody()


class CharacteristicsOut(BaseModel):
    v_oc_v: float
    i_sc_a: float
    v_mp_v: float
    i_mp_a: float
    p_max_w: float
    fill_factor: float
    voltage_gap: float
    current_gap: float


class FaultOut(BaseModel):
    """Like FaultBody, without its limits: in weak light a fit may end at a million ohm."""

    series_ohm: float
    leak_ohm: float | None
    dirt: float
    shade: ShadeBody | None
    shorted_groups: int

    @classmethod
    def from_engine(cls, f: Fault) -> "FaultOut":
        return cls(
            series_ohm=f.series_ohm, leak_ohm=None if f.leak_ohm == inf else f.leak_ohm,
            dirt=f.dirt, shade=ShadeBody(**asdict(f.shade)) if f.shade else None,
            shorted_groups=f.shorted_groups,
        )


class ExplanationOut(BaseModel):
    name: str
    fault: FaultOut
    severity: float
    severity_error: float
    dirt_error: float
    power_loss: float
    misfit: float
    score: float
    irradiance_w_m2: float
    t_cell_c: float


class DiagnoseResponse(BaseModel):
    verdict: str
    confidence: str
    explanations: list[ExplanationOut]
    measured: CharacteristicsOut | None = Field(
        description="From the points alone; null if the sweep misses one end of the curve"
    )
    healthy_curve: PanelCurve
    best_curve: PanelCurve
    warnings: list[str]


class FingerprintRequest(Strict):
    parameters: ParametersBody = Field(description="Starting point, usually the datasheet fit")
    curves: list[CurveBody] = Field(min_length=1, max_length=MAX_CURVES)
    sensors: SensorsBody = SensorsBody()


class FingerprintResponse(BaseModel):
    parameters: ParametersBody
    misfit_a: float
    misfit_relative: float
    irradiance_ratio: float
    warnings: list[str]


class SampleOut(BaseModel):
    id: str
    truth: str
    severity: float | None
    curve: CurveBody


class SampleSetOut(BaseModel):
    id: str
    panel: str
    bypass_diodes: int
    credit: str
    doi: str
    licence: str
    parameters: ParametersBody
    samples: list[SampleOut]
