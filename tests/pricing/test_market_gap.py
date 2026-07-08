import sys
from decimal import Decimal
from unittest.mock import MagicMock

# Create mock objects
mock_module = MagicMock()

# Mock out modules that are not installed
sys.modules["sqlalchemy"] = mock_module
sys.modules["sqlalchemy.ext"] = mock_module
sys.modules["sqlalchemy.ext.asyncio"] = mock_module
sys.modules["sqlalchemy.orm"] = mock_module
sys.modules["pydantic"] = mock_module
sys.modules["fastapi"] = mock_module
sys.modules["openai"] = mock_module
sys.modules["tenacity"] = mock_module
sys.modules["redis"] = mock_module
sys.modules["boto3"] = mock_module
sys.modules["botocore"] = mock_module
sys.modules["botocore.exceptions"] = mock_module
sys.modules["jose"] = mock_module
sys.modules["passlib"] = mock_module
sys.modules["passlib.context"] = mock_module
sys.modules["twilio"] = mock_module
sys.modules["twilio.rest"] = mock_module
sys.modules["stripe"] = mock_module
sys.modules["anthropic"] = mock_module

# Also mock internal modules to prevent cascading dependency issues
import packages.core.time  # noqa: E402
packages.core.time = mock_module
sys.modules["packages.core.time"] = packages.core.time

import packages.db.models  # noqa: E402
packages.db.models = mock_module
sys.modules["packages.db.models"] = packages.db.models

import services.inventory.sourcing  # noqa: E402
services.inventory.sourcing = mock_module
sys.modules["services.inventory.sourcing"] = services.inventory.sourcing

from services.pricing.market_gap import calculate_market_gap  # noqa: E402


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
