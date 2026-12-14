"""Помесячная оценка TCO в рублях. Все денежные операции выполняются в Decimal."""

from decimal import ROUND_HALF_UP
from decimal import Decimal as D

from app.schemas import Advice, Calculation, OptionIn, ResultOut, ScenarioIn


def money(value: D) -> D:
    """Округлить до ближайшей копейки."""
    return value.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def calculate(s: ScenarioIn, o: OptionIn) -> Calculation:
    """Считать первый месяц при t=0, покупку учитывать ровно один раз.

    Амортизация равна разности накопленных сумм на соседних границах.
    Удельная энергия облака информационная, электричество включено в тариф.
    """
    local = o.storage_type == "local"
    totals = dict.fromkeys(
        ["equipment", "storage", "electricity", "maintenance", "backup", "transfer"],
        D(0),
    )
    rows = []
    running = energy = avoidable = D(0)
    life = o.depreciation_months or 1
    for t in range(s.storage_period_months):
        v = s.data_volume_gb * (1 + s.growth_rate) ** t
        kwh = o.power_watts * 730 / 1000 + v * o.kwh_per_gb_month
        equipment = (
            money(o.equipment_cost * (t + 1) / life)
            - money(o.equipment_cost * t / life)
            if t < life
            else D(0)
        )
        variable = v * (
            o.cloud_price_per_gb_month
            + o.egress_share * o.price_per_gb_out
            + o.kwh_per_gb_month * o.tariff_electricity
        )
        costs = dict(
            equipment=equipment,
            storage=money(o.storage_cost + v * o.cloud_price_per_gb_month),
            electricity=money(o.electricity_cost + kwh * o.tariff_electricity)
            if local
            else D(0),
            maintenance=money(o.maintenance_cost),
            backup=money(o.backup_cost),
            transfer=money(
                o.data_transfer_cost + v * o.egress_share * o.price_per_gb_out
            ),
        )
        for key, value in costs.items():
            totals[key] += value
        subtotal = sum(costs.values(), D(0))
        running += subtotal
        energy += kwh
        avoidable += variable * s.excess_share
        rows.append(
            dict(
                month=t + 1,
                volume_gb=str(round(v, 9)),
                energy=str(round(kwh, 9)),
                cost=str(subtotal),
                cumulative=str(running),
                items={k: str(x) for k, x in costs.items()},
            )
        )
    return Calculation(
        total_cost=running,
        energy_consumption_kwh=round(energy, 9),
        cost_breakdown=totals,
        monthly_costs=rows,
        impact=dict(
            attributed_cost=money(running * s.excess_share),
            attributed_energy=round(energy * s.excess_share, 9),
            potential_saving=min(running, money(avoidable)),
            releasable_gb=round(s.data_volume_gb * s.excess_share, 9),
        ),
    )


def recommend(results: list[ResultOut]) -> Advice:
    """Сравнить накопленные суммы, отметить равенство и смену лидера."""
    if len(results) < 2:
        return Advice(
            winner=None,
            savings=0,
            crossings=[],
            message="Добавьте второй вариант для сравнения.",
        )
    a, b = results
    diff = a.total_cost - b.total_cost
    winner = (a if diff < 0 else b).storage_type if diff else None
    label = {
        "local": "Локальное хранилище дешевле",
        "cloud": "Облако дешевле",
        None: "Стоимость одинакова",
    }[winner]
    crossings = []
    last = None
    for x, y in zip(a.monthly_costs, b.monthly_costs, strict=True):
        gap = D(x["cumulative"]) - D(y["cumulative"])
        if (gap == 0 and last != 0) or (last and last * gap < 0):
            crossings.append(x["month"])
        last = gap
    return Advice(winner=winner, savings=abs(diff), crossings=crossings, message=label)
