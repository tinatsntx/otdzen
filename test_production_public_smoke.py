from __future__ import annotations

from urllib.parse import urlparse

from services.evaluation.production_public_smoke import (
    ProductionPublicSmokeConfig,
    PublicSmokeHttpResponse,
    run_production_public_smoke,
)


class FakeTransport:
    def __init__(self, responses: dict[str, PublicSmokeHttpResponse]):
        self.responses = responses
        self.calls: list[tuple[str, float]] = []

    def __call__(self, url: str, timeout_seconds: float) -> PublicSmokeHttpResponse:
        self.calls.append((url, timeout_seconds))
        parsed = urlparse(url)
        key = f"{parsed.netloc}{parsed.path}"
        return self.responses[key]


def test_production_public_smoke_passes_get_only_public_and_denial_probes() -> None:
    transport = FakeTransport(
        {
            "api.example.test/health": PublicSmokeHttpResponse(status_code=200, payload={"status": "ok"}, text='{"status":"ok"}'),
            "www.example.test/": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Audit my quote Start Autopilot Buy Start deal check</html>",
            ),
            "www.example.test/audit": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Free Dealer Quote Audit Upload a dealer quote</html>",
            ),
            "api.example.test/api/admin/autopilot-execution-providers": PublicSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
                text='{"detail":"Forbidden"}',
            ),
        }
    )

    report = run_production_public_smoke(
        ProductionPublicSmokeConfig(
            api_base_url="https://api.example.test",
            web_base_url="https://www.example.test/",
        ),
        transport=transport,
    )

    assert report.status == "passed"
    assert report.passed is True
    assert report.read_only is True
    assert report.non_executing is True
    assert report.external_provider_called is False
    assert report.outbound_record_created is False
    assert report.live_outbound_enabled is False
    assert report.endpoint_count == 4
    assert report.passed_count == 4
    assert [urlparse(call[0]).path for call in transport.calls] == [
        "/health",
        "/",
        "/audit",
        "/api/admin/autopilot-execution-providers",
    ]


def test_production_public_smoke_fails_on_missing_public_copy() -> None:
    transport = FakeTransport(
        {
            "api.example.test/health": PublicSmokeHttpResponse(status_code=200, payload={"status": "ok"}, text='{"status":"ok"}'),
            "www.example.test/": PublicSmokeHttpResponse(status_code=200, text="<html>Audit my quote</html>"),
            "www.example.test/audit": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Free Dealer Quote Audit Upload a dealer quote</html>",
            ),
            "api.example.test/api/admin/autopilot-execution-providers": PublicSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
                text='{"detail":"Forbidden"}',
            ),
        }
    )

    report = run_production_public_smoke(
        ProductionPublicSmokeConfig(api_base_url="https://api.example.test", web_base_url="https://www.example.test"),
        transport=transport,
    )

    assert report.status == "failed"
    assert report.passed is False
    home = next(endpoint for endpoint in report.endpoints if endpoint.name == "public_home")
    assert home.missing_texts == ["Start Autopilot Buy", "Start deal check"]
    assert any("public_home" in failure for failure in report.failures)


def test_production_public_smoke_fails_when_admin_endpoint_is_public() -> None:
    transport = FakeTransport(
        {
            "api.example.test/health": PublicSmokeHttpResponse(status_code=200, payload={"status": "ok"}, text='{"status":"ok"}'),
            "www.example.test/": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Audit my quote Start Autopilot Buy Start deal check</html>",
            ),
            "www.example.test/audit": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Free Dealer Quote Audit Upload a dealer quote</html>",
            ),
            "api.example.test/api/admin/autopilot-execution-providers": PublicSmokeHttpResponse(
                status_code=200,
                payload={"providers": []},
                text='{"providers":[]}',
            ),
        }
    )

    report = run_production_public_smoke(
        ProductionPublicSmokeConfig(api_base_url="https://api.example.test", web_base_url="https://www.example.test"),
        transport=transport,
    )

    assert report.status == "failed"
    assert report.passed is False
    denial = next(endpoint for endpoint in report.endpoints if endpoint.name == "admin_registry_without_credentials")
    assert denial.reason == "Expected HTTP 403, got HTTP 200."
