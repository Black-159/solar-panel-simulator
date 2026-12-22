"""Request and response bodies. Every field name carries its unit."""

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from pv_engine import Datasheet, ReferenceParameters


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
