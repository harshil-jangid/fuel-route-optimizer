from decimal import ROUND_HALF_UP, Decimal

PRICE_QUANT = Decimal("0.001")
GALLON_QUANT = Decimal("0.001")
COST_QUANT = Decimal("0.01")


def decimal_from_float(value: float) -> Decimal:
    return Decimal(f"{value:.6f}")


def quantize_price(value: Decimal) -> Decimal:
    return value.quantize(PRICE_QUANT, rounding=ROUND_HALF_UP)


def quantize_gallons(value: float | Decimal) -> Decimal:
    dec = value if isinstance(value, Decimal) else decimal_from_float(value)
    return dec.quantize(GALLON_QUANT, rounding=ROUND_HALF_UP)


def quantize_cost(value: Decimal) -> Decimal:
    return value.quantize(COST_QUANT, rounding=ROUND_HALF_UP)


def compute_stop_cost(gallons: Decimal, price_per_gallon: Decimal) -> Decimal:
    return quantize_cost(gallons * price_per_gallon)
