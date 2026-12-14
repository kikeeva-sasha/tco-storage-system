"""Контрольные примеры финансовой модели."""

from decimal import Decimal as D
import pytest
from app.schemas import ScenarioIn, OptionIn
from app.services.tco_calculator import calculate


def calc(n=1, v=100, g=0, kind="local", **values):
    """Вычислить один вариант."""
    return calculate(
        ScenarioIn(
            name="Тест", storage_period_months=n, data_volume_gb=v, growth_rate=g
        ),
        OptionIn(storage_type=kind, **values),
    )


@pytest.mark.parametrize("months", [1, 2, 12, 36, 120, 600])
def test_constant(months):
    r = calc(
        months,
        equipment_cost=75,
        power_watts=100,
        tariff_electricity=2,
        backup_cost=7,
        maintenance_cost=3,
    )
    assert r.total_cost == 75 + months * 156
    assert r.energy_consumption_kwh == 73 * months
    assert (
        sum(r.cost_breakdown.values())
        == r.total_cost
        == D(r.monthly_costs[-1]["cumulative"])
    )


@pytest.mark.parametrize("v", [0, 1, 100, 99999])
def test_growth(v):
    assert (
        calc(3, v, "0.1", "cloud", cloud_price_per_gb_month=2).total_cost
        == D("6.62") * v
    )


@pytest.mark.parametrize(
    "n,total", [(1, "33.33"), (2, "66.67"), (3, "100"), (80, "100")]
)
def test_depreciation(n, total):
    assert calc(n, equipment_cost=100, depreciation_months=3).total_cost == D(total)


def test_transfer():
    assert (
        calc(
            kind="cloud", price_per_gb_out=3, egress_share=".5", data_transfer_cost=5
        ).total_cost
        == 155
    )


def test_zero():
    assert (
        calc(
            12, 0, kind="cloud", storage_cost=10, cloud_price_per_gb_month=5
        ).total_cost
        == 120
    )


def test_rounding():
    assert calc(2, 1, kind="cloud", cloud_price_per_gb_month=".005").total_cost == D(
        ".02"
    )
