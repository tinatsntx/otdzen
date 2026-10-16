from services.orchestrator.inventory import inventory_sort_key


class MockInventoryUnit:
    def __init__(self, advertised_price=None, msrp=None, vin=None, stock_number=None, listing_url=None):
        self.advertised_price = advertised_price
        self.msrp = msrp
        self.vin = vin
        self.stock_number = stock_number
        self.listing_url = listing_url

def test_inventory_sort_key_basic():
    unit = MockInventoryUnit(advertised_price=30000.0, msrp=32000.0, vin="VIN123")
    assert inventory_sort_key(unit) == (30000.0, 32000.0, "vin123")

def test_inventory_sort_key_missing_prices():
    unit = MockInventoryUnit(advertised_price=None, msrp=None, vin="VIN456")
    assert inventory_sort_key(unit) == (float("inf"), float("inf"), "vin456")

def test_inventory_sort_key_fallbacks():
    unit1 = MockInventoryUnit(vin=None, stock_number="STK789")
    assert inventory_sort_key(unit1) == (float("inf"), float("inf"), "stk789")

    unit2 = MockInventoryUnit(vin=None, stock_number=None, listing_url="url-abc")
    assert inventory_sort_key(unit2) == (float("inf"), float("inf"), "url abc")

def test_inventory_sort_key_sorting_order():
    u1 = MockInventoryUnit(advertised_price=30000, msrp=32000, vin="A")
    u2 = MockInventoryUnit(advertised_price=30000, msrp=31000, vin="B")
    u3 = MockInventoryUnit(advertised_price=29000, msrp=35000, vin="C")
    u4 = MockInventoryUnit(advertised_price=None, msrp=25000, vin="D")

    units = [u1, u2, u3, u4]
    sorted_units = sorted(units, key=inventory_sort_key)

    assert sorted_units == [u3, u2, u1, u4]
