import sys
from unittest.mock import MagicMock
import pytest

@pytest.fixture(autouse=True)
def mock_heavy_dependencies():
    # Store original modules
    original_sqlalchemy = sys.modules.get('sqlalchemy')
    original_sqlalchemy_ext_asyncio = sys.modules.get('sqlalchemy.ext.asyncio')
    original_packages_db_models = sys.modules.get('packages.db.models')
    original_openai = sys.modules.get('openai')
    original_pydantic = sys.modules.get('pydantic')

    # Mock heavy dependencies
    sys.modules['sqlalchemy'] = MagicMock()
    sys.modules['sqlalchemy.ext.asyncio'] = MagicMock()
    sys.modules['packages.db.models'] = MagicMock()
    sys.modules['openai'] = MagicMock()
    sys.modules['pydantic'] = MagicMock()

    yield

    # Restore original modules safely
    if original_sqlalchemy:
        sys.modules['sqlalchemy'] = original_sqlalchemy
    else:
        sys.modules.pop('sqlalchemy', None)

    if original_sqlalchemy_ext_asyncio:
        sys.modules['sqlalchemy.ext.asyncio'] = original_sqlalchemy_ext_asyncio
    else:
        sys.modules.pop('sqlalchemy.ext.asyncio', None)

    if original_packages_db_models:
        sys.modules['packages.db.models'] = original_packages_db_models
    else:
        sys.modules.pop('packages.db.models', None)

    if original_openai:
        sys.modules['openai'] = original_openai
    else:
        sys.modules.pop('openai', None)

    if original_pydantic:
        sys.modules['pydantic'] = original_pydantic
    else:
        sys.modules.pop('pydantic', None)

    # We must also clear the imported inventory module so it can be re-imported cleanly next time
    sys.modules.pop('services.orchestrator.inventory', None)


class MockInventoryUnit:
    def __init__(self, advertised_price=None, msrp=None, vin=None, stock_number=None, listing_url=None):
        self.advertised_price = advertised_price
        self.msrp = msrp
        self.vin = vin
        self.stock_number = stock_number
        self.listing_url = listing_url

def test_inventory_sort_key_basic(mock_heavy_dependencies):
    from services.orchestrator.inventory import inventory_sort_key

    unit = MockInventoryUnit(advertised_price=30000.0, msrp=32000.0, vin="VIN123")
    assert inventory_sort_key(unit) == (30000.0, 32000.0, "vin123")

def test_inventory_sort_key_missing_prices(mock_heavy_dependencies):
    from services.orchestrator.inventory import inventory_sort_key

    unit = MockInventoryUnit(advertised_price=None, msrp=None, vin="VIN456")
    assert inventory_sort_key(unit) == (float("inf"), float("inf"), "vin456")

def test_inventory_sort_key_fallbacks(mock_heavy_dependencies):
    from services.orchestrator.inventory import inventory_sort_key

    unit1 = MockInventoryUnit(vin=None, stock_number="STK789")
    assert inventory_sort_key(unit1) == (float("inf"), float("inf"), "stk789")

    unit2 = MockInventoryUnit(vin=None, stock_number=None, listing_url="url-abc")
    assert inventory_sort_key(unit2) == (float("inf"), float("inf"), "url abc")

def test_inventory_sort_key_sorting_order(mock_heavy_dependencies):
    from services.orchestrator.inventory import inventory_sort_key

    u1 = MockInventoryUnit(advertised_price=30000, msrp=32000, vin="A")
    u2 = MockInventoryUnit(advertised_price=30000, msrp=31000, vin="B")
    u3 = MockInventoryUnit(advertised_price=29000, msrp=35000, vin="C")
    u4 = MockInventoryUnit(advertised_price=None, msrp=25000, vin="D")

    units = [u1, u2, u3, u4]
    sorted_units = sorted(units, key=inventory_sort_key)

    assert sorted_units == [u3, u2, u1, u4]
