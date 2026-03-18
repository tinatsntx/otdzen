import asyncio
from types import SimpleNamespace

from services.pricing.intake_guidance import (
    _normalize_source_title,
    _pdf_text_is_canadian_window_sticker,
    _source_url_is_non_us,
    intake_pricing_guidance_service,
)


def test_normalize_source_title_falls_back_for_gibberish_annotation_titles():
    title = "bîŠCÛlµjžàRïZËŧkÙhOĆÛ|ŘČĩ"
    url = "https://windowsticker.forddirect.com/windowsticker.pdf?vin=1FMCU9MN1TUA27843"

    assert _normalize_source_title(title, url) == "windowsticker.forddirect.com"


def test_source_url_is_non_us_rejects_canadian_domains():
    assert _source_url_is_non_us("https://ford.ca/suvs/escape")
    assert _source_url_is_non_us("https://vehicles.nrcan.gc.ca/vehicle-comparison")
    assert not _source_url_is_non_us("https://www.ford.com/suvs/escape")


def test_canadian_window_sticker_text_is_rejected():
    text = (
        "ford.ca Canada EnerGuide vehicles.nrcan.gc.ca "
        "THIS VEH. NOT INTENDED FOR SALE OR REGISTRATION IN US"
    )

    assert _pdf_text_is_canadian_window_sticker(text)


def test_extract_sources_skips_filtered_urls(monkeypatch):
    response = SimpleNamespace(
        output=[
            SimpleNamespace(
                type="message",
                content=[
                    SimpleNamespace(
                        type="output_text",
                        annotations=[
                            SimpleNamespace(
                                type="url_citation",
                                title="bîŠCÛlµjžàRïZËŧkÙhOĆÛ|ŘČĩ",
                                url="https://windowsticker.forddirect.com/windowsticker.pdf?vin=1FMCU9MN1TUA27843",
                            ),
                            SimpleNamespace(
                                type="url_citation",
                                title="2026 Ford Escape Prices, Reviews, and Pictures | Edmunds",
                                url="https://www.edmunds.com/ford/escape/2026/",
                            ),
                        ],
                    )
                ],
            )
        ]
    )

    async def fake_is_allowed_source(url: str) -> bool:
        return "forddirect" not in url

    monkeypatch.setattr(intake_pricing_guidance_service, "_is_allowed_source", fake_is_allowed_source)

    sources = asyncio.run(intake_pricing_guidance_service._extract_sources(response))

    assert len(sources) == 1
    assert sources[0].title == "2026 Ford Escape Prices, Reviews, and Pictures | Edmunds"
    assert sources[0].url == "https://www.edmunds.com/ford/escape/2026/"
