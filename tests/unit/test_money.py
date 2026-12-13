from decimal import Decimal

from apps.core.money import (
    compute_stop_cost,
    decimal_from_float,
    quantize_cost,
    quantize_gallons,
    quantize_price,
)


def test_decimal_from_float_avoids_binary_noise() -> None:
    assert decimal_from_float(46.74) == Decimal("46.740000")
    assert quantize_gallons(46.74) == Decimal("46.740")


def test_quantize_price_and_cost_round_half_up() -> None:
    assert quantize_price(Decimal("3.0075")) == Decimal("3.008")
    assert quantize_price(Decimal("3.007333")) == Decimal("3.007")
    assert quantize_cost(Decimal("12.345")) == Decimal("12.35")


def test_compute_stop_cost_reconciles_displayed_price_and_gallons() -> None:
    price = quantize_price(Decimal("3.159"))
    gallons = quantize_gallons(48.05)
    assert compute_stop_cost(gallons, price) == Decimal("151.79")
