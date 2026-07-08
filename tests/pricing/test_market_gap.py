from decimal import Decimal
from services.pricing.market_gap import calculate_market_gap


def test_calculate_market_gap():
    # Regular case
    assert calculate_market_gap(Decimal("100"), Decimal("50")) == Decimal("1")
    assert calculate_market_gap(Decimal("110"), Decimal("100")) == Decimal("0.1")

    # Negative target price
    assert calculate_market_gap(Decimal("-10"), Decimal("100")) == Decimal("-1.1")

    # Zero division case 1: average_price is 0
    assert calculate_market_gap(Decimal("100"), Decimal("0")) == Decimal("0")

    # Zero division case 2: average_price is negative
    assert calculate_market_gap(Decimal("100"), Decimal("-10")) == Decimal("0")
