from packages.core.enums import FeeLineType
from packages.schemas.core import FeeLineOut
from services.pricing.clean_otd import compute_clean_otd


def test_disputed_mandatory_addon_is_not_an_agreed_discount():
    value = compute_clean_otd(quoted_otd=42000, fees=[FeeLineOut(
        type=FeeLineType.ADDON, label="Mandatory protection", amount=1000,
        is_mandatory=True, is_suspicious=True,
    )])
    assert value.quoted_otd_cents == 4200000
    assert value.clean_otd_cents == 4200000
    assert value.suspicious_fees_cents == 100000
    assert value.optional_addons_cents == 0


def test_optional_scenario_preserves_the_written_total():
    value = compute_clean_otd(quoted_otd=42000, fees=[FeeLineOut(
        type=FeeLineType.ADDON, label="Optional protection", amount=1000,
        is_mandatory=False, is_suspicious=True,
    )])
    assert value.quoted_otd_cents == 4200000
    assert value.clean_otd_cents == 4100000
