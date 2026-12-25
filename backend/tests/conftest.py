import json
from pathlib import Path

import pytest

from pv_engine import Datasheet, MeasuredCurve, ReferenceParameters


@pytest.fixture
def params():
    """Round made-up numbers for a 60-cell module. Not a real product."""
    return ReferenceParameters(
        photocurrent_a=9.0,
        saturation_current_a=1e-9,
        series_resistance_ohm=0.3,
        shunt_resistance_ohm=300.0,
        ideality_factor=1.1,
        cells_in_series=60,
        alpha_sc_a_per_k=0.004,
    )


@pytest.fixture
def sheet():
    """KC200GT datasheet values."""
    return Datasheet(32.9, 8.21, 26.3, 7.61, 54, 0.00318, -0.123)


FIELD = json.loads(
    (Path(__file__).resolve().parents[2] / "reference" / "field_curves.json").read_text("utf-8")
)["sets"]


def field_curve(c: dict) -> MeasuredCurve:
    return MeasuredCurve(c["v"], c["i"], c.get("g"), c.get("t"))


@pytest.fixture(scope="session")
def small_panel():
    """The size of a bench panel: about 20 W, 36 cells, two bypass diodes. Not a real product."""
    return ReferenceParameters(
        photocurrent_a=1.24,
        saturation_current_a=6e-10,
        series_resistance_ohm=0.6,
        shunt_resistance_ohm=600.0,
        ideality_factor=1.08,
        cells_in_series=36,
        alpha_sc_a_per_k=0.00062,
    )
