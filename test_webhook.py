import asyncio

import pytest

from services.ingest.parser import parse_quote_text, summarize_quote_components


def test_parser_reconstructs_otd_when_email_only_has_components():
    raw_email_text = """
    MSRP is $54,900.
    Dealer discount is $1,250.
    Protection package is $699.
    Doc fee is $150.
    State tax is $3,200.
    Reg is $85.
    """

    result = asyncio.run(parse_quote_text(raw_email_text))
    totals = summarize_quote_components(result)

    assert result.out_the_door_total == pytest.approx(57784)
    assert totals.dealer_addons_total == pytest.approx(699)
    assert totals.doc_fee == pytest.approx(150)
    assert totals.tax == pytest.approx(3200)
    assert totals.registration == pytest.approx(85)
