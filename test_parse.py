import asyncio

import pytest

from packages.core.enums import FeeLineType
from services.ingest.parser import parse_quote_text


def test_parse_quote_extracts_core_economics():
    raw_email_text = """
    Hi there,
    Thanks for reaching out about the 4Runner TRD Pro.
    Vehicle Price: $52,000
    We currently have a $1,000 dealer discount on this model.
    Doc Fee: $150
    State Tax: $3,200
    Registration: $85
    We also require our Protection Package which is $899.
    Your total out-the-door price is $55,334.
    """

    result = asyncio.run(parse_quote_text(raw_email_text))

    assert result.vehicle_price == pytest.approx(52000)
    assert result.dealer_discount == pytest.approx(1000)
    assert result.out_the_door_total == pytest.approx(55334)
    assert result.parse_confidence >= 0.8
    assert result.is_ambiguous is False

    fee_types = {fee.type for fee in result.fees}
    assert FeeLineType.DOC in fee_types
    assert FeeLineType.TAX in fee_types
    assert FeeLineType.REGISTRATION in fee_types
    assert FeeLineType.ADDON in fee_types


def test_parse_quote_uses_toyota_net_amount_due_instead_of_model_year():
    raw_pdf_text = """
    5/15/26 - 1:04 PM
    Pat Lobb Toyota of McKinney
    Your Cash Estimate
    VIN 2T36DRBV7TC005922
    2026 RAV4 XLE Premium
    $42,097 Est. Net Amount Due1
    $0 Cash Offer Included Taxes & Fees included.
    Your Cost
    Base MSRP 2 $36,100
    Installed Packages & Accessories $1,515
    Vehicle Protection Premium Package $599
    Delivery Processing and Handling $1,595
    Optional Accessories 6 $0
    State Tax $2,451
    """

    result = asyncio.run(parse_quote_text(raw_pdf_text))

    assert result.vehicle_price == pytest.approx(36100)
    assert result.out_the_door_total == pytest.approx(42097)
    assert result.parse_confidence >= 0.8
    assert result.is_ambiguous is False
