try:
    import sqlalchemy
except ImportError:
    import sys
    from unittest.mock import MagicMock

    # Mock all the heavy dependencies before importing
    sys.modules["sqlalchemy"] = MagicMock()
    sys.modules["sqlalchemy.ext"] = MagicMock()
    sys.modules["sqlalchemy.ext.asyncio"] = MagicMock()
    sys.modules["sqlalchemy.orm"] = MagicMock()
    sys.modules["sqlalchemy.dialects"] = MagicMock()
    sys.modules["sqlalchemy.dialects.postgresql"] = MagicMock()

    # We might also need to mock pydantic if models use it
    sys.modules["pydantic"] = MagicMock()

from decimal import Decimal  # noqa: E402
from services.billing.membership import buyer_membership_tier, BuyerMembershipTier  # noqa: E402


def test_buyer_membership_tier_standard():
    assert buyer_membership_tier(0, 0) == BuyerMembershipTier.STANDARD
    assert buyer_membership_tier(999.99, 1) == BuyerMembershipTier.STANDARD


def test_buyer_membership_tier_gold():
    assert buyer_membership_tier(1000.0, 0) == BuyerMembershipTier.GOLD
    assert buyer_membership_tier(0, 2) == BuyerMembershipTier.GOLD
    assert buyer_membership_tier(4999.99, 4) == BuyerMembershipTier.GOLD


def test_buyer_membership_tier_platinum():
    assert buyer_membership_tier(5000.0, 0) == BuyerMembershipTier.PLATINUM
    assert buyer_membership_tier(0, 5) == BuyerMembershipTier.PLATINUM
    assert buyer_membership_tier(9999.99, 9) == BuyerMembershipTier.PLATINUM


def test_buyer_membership_tier_diamond():
    assert buyer_membership_tier(10000.0, 0) == BuyerMembershipTier.DIAMOND
    assert buyer_membership_tier(0, 10) == BuyerMembershipTier.DIAMOND
    assert buyer_membership_tier(15000.0, 15) == BuyerMembershipTier.DIAMOND


def test_buyer_membership_tier_types():
    assert buyer_membership_tier(Decimal("1000.0"), 0) == BuyerMembershipTier.GOLD
    assert buyer_membership_tier(5000, 0) == BuyerMembershipTier.PLATINUM
    assert buyer_membership_tier(10000.0, 0) == BuyerMembershipTier.DIAMOND


def test_buyer_membership_tier_combined():
    # High spend, low deals
    assert buyer_membership_tier(10000.0, 1) == BuyerMembershipTier.DIAMOND
    # Low spend, high deals
    assert buyer_membership_tier(100.0, 10) == BuyerMembershipTier.DIAMOND
    # Borderline cases
    assert buyer_membership_tier(4999.99, 5) == BuyerMembershipTier.PLATINUM
    assert buyer_membership_tier(5000.0, 4) == BuyerMembershipTier.PLATINUM
