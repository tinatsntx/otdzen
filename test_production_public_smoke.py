from __future__ import annotations

from urllib.parse import urlparse

from services.evaluation.production_public_smoke import (
    DEFAULT_API_BASE_URL,
    DEFAULT_WEB_BASE_URL,
    ProductionPublicSmokeConfig,
    PublicSmokeHttpResponse,
    config_from_env,
    run_production_public_smoke,
)


class FakeTransport:
    def __init__(self, responses: dict[str, PublicSmokeHttpResponse]):
        self.responses = responses
        self.calls: list[
            tuple[str, str, dict[str, str], bytes | None, float]
        ] = []

    def __call__(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout_seconds: float,
    ) -> PublicSmokeHttpResponse:
        self.calls.append((method, url, headers, body, timeout_seconds))
        parsed = urlparse(url)
        key = f"{parsed.netloc}{parsed.path}"
        return self.responses[key]


def test_production_public_smoke_passes_get_only_public_and_denial_probes() -> None:
    transport = FakeTransport(
        {
            "api.example.test/health": PublicSmokeHttpResponse(status_code=200, payload={"status": "ok"}, text='{"status":"ok"}'),
            "www.example.test/": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Upload my quote A dealer worksheet goes in. A clean OTD board comes out. Run sample teardown Apply for the $99 Texas pilot Start deal check</html>",
            ),
            "www.example.test/audit": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Start with the quote you already have. Upload or paste a dealer quote.</html>",
            ),
            "www.example.test/sample-teardown": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Watch a messy dealer quote become a clean OTD board. 2025 Toyota Camry XSE AWD Approval wall preview</html>",
            ),
            "www.example.test/dealer-fee-checker": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Check dealer fees before they become your deal. Mandatory, optional, suspicious, or unclear. Upload my quote</html>",
            ),
            "www.example.test/out-the-door-price-calculator": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Estimate the real price before the dealership visit. Dealer-controlled fees subtotal This is an estimate, not tax, legal, or financing advice.</html>",
            ),
            "api.example.test/api/admin/autopilot-execution-providers": PublicSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
                text='{"detail":"Forbidden"}',
            ),
            "api.example.test/api/checkout-sessions": PublicSmokeHttpResponse(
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
    assert report.endpoint_count == 8
    assert report.passed_count == 8
    assert [call[0] for call in transport.calls] == [
        "GET",
        "GET",
        "GET",
        "GET",
        "GET",
        "GET",
        "GET",
        "POST",
    ]
    assert [urlparse(call[1]).path for call in transport.calls] == [
        "/health",
        "/",
        "/audit",
        "/sample-teardown",
        "/dealer-fee-checker",
        "/out-the-door-price-calculator",
        "/api/admin/autopilot-execution-providers",
        "/api/checkout-sessions",
    ]
    checkout_call = transport.calls[-1]
    assert checkout_call[2] == {"Content-Type": "application/json"}
    assert checkout_call[3] == (
        b'{"package_id":"deal_check_pass",'
        b'"idempotency_key":"production-public-smoke-denial"}'
    )


def test_production_public_smoke_fails_on_missing_public_copy() -> None:
    transport = FakeTransport(
        {
            "api.example.test/health": PublicSmokeHttpResponse(status_code=200, payload={"status": "ok"}, text='{"status":"ok"}'),
            "www.example.test/": PublicSmokeHttpResponse(status_code=200, text="<html>Audit my quote</html>"),
            "www.example.test/audit": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Start with the quote you already have. Upload or paste a dealer quote.</html>",
            ),
            "www.example.test/sample-teardown": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Watch a messy dealer quote become a clean OTD board. 2025 Toyota Camry XSE AWD Approval wall preview</html>",
            ),
            "www.example.test/dealer-fee-checker": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Check dealer fees before they become your deal. Mandatory, optional, suspicious, or unclear. Upload my quote</html>",
            ),
            "www.example.test/out-the-door-price-calculator": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Estimate the real price before the dealership visit. Dealer-controlled fees subtotal This is an estimate, not tax, legal, or financing advice.</html>",
            ),
            "api.example.test/api/admin/autopilot-execution-providers": PublicSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
                text='{"detail":"Forbidden"}',
            ),
            "api.example.test/api/checkout-sessions": PublicSmokeHttpResponse(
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
    assert home.missing_texts == [
        "Upload my quote",
        "A dealer worksheet goes in. A clean OTD board comes out.",
        "Run sample teardown",
        "Apply for the $99 Texas pilot",
        "Start deal check",
    ]
    assert any("public_home" in failure for failure in report.failures)


def test_production_public_smoke_fails_when_admin_endpoint_is_public() -> None:
    transport = FakeTransport(
        {
            "api.example.test/health": PublicSmokeHttpResponse(status_code=200, payload={"status": "ok"}, text='{"status":"ok"}'),
            "www.example.test/": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Upload my quote A dealer worksheet goes in. A clean OTD board comes out. Run sample teardown Apply for the $99 Texas pilot Start deal check</html>",
            ),
            "www.example.test/audit": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Start with the quote you already have. Upload or paste a dealer quote.</html>",
            ),
            "www.example.test/sample-teardown": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Watch a messy dealer quote become a clean OTD board. 2025 Toyota Camry XSE AWD Approval wall preview</html>",
            ),
            "www.example.test/dealer-fee-checker": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Check dealer fees before they become your deal. Mandatory, optional, suspicious, or unclear. Upload my quote</html>",
            ),
            "www.example.test/out-the-door-price-calculator": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Estimate the real price before the dealership visit. Dealer-controlled fees subtotal This is an estimate, not tax, legal, or financing advice.</html>",
            ),
            "api.example.test/api/admin/autopilot-execution-providers": PublicSmokeHttpResponse(
                status_code=200,
                payload={"providers": []},
                text='{"providers":[]}',
            ),
            "api.example.test/api/checkout-sessions": PublicSmokeHttpResponse(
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
    denial = next(endpoint for endpoint in report.endpoints if endpoint.name == "admin_registry_without_credentials")
    assert denial.reason == "Expected HTTP 403, got HTTP 200."


def test_public_smoke_ignores_generic_build_time_base_url_env(monkeypatch) -> None:
    monkeypatch.setenv("NEXT_PUBLIC_SITE_URL", "http://127.0.0.1:3000")
    monkeypatch.setenv("OTDZEN_API_BASE_URL", "http://127.0.0.1:8000")
    monkeypatch.delenv("OTDZEN_PUBLIC_SMOKE_WEB_URL", raising=False)
    monkeypatch.delenv("OTDZEN_PUBLIC_SMOKE_API_URL", raising=False)

    config = config_from_env()

    assert config.web_base_url == DEFAULT_WEB_BASE_URL
    assert config.api_base_url == DEFAULT_API_BASE_URL


def test_production_public_smoke_optionally_probes_unpaid_entitlement_without_writes() -> None:
    session_cookie = "signed-session-cookie"
    transport = FakeTransport(
        {
            "api.example.test/health": PublicSmokeHttpResponse(
                status_code=200,
                payload={"status": "ok"},
                text='{"status":"ok"}',
            ),
            "www.example.test/": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Upload my quote A dealer worksheet goes in. A clean OTD board comes out. Run sample teardown Apply for the $99 Texas pilot Start deal check</html>",
            ),
            "www.example.test/audit": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Start with the quote you already have. Upload or paste a dealer quote.</html>",
            ),
            "www.example.test/sample-teardown": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Watch a messy dealer quote become a clean OTD board. 2025 Toyota Camry XSE AWD Approval wall preview</html>",
            ),
            "www.example.test/dealer-fee-checker": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Check dealer fees before they become your deal. Mandatory, optional, suspicious, or unclear. Upload my quote</html>",
            ),
            "www.example.test/out-the-door-price-calculator": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Estimate the real price before the dealership visit. Dealer-controlled fees subtotal This is an estimate, not tax, legal, or financing advice.</html>",
            ),
            "api.example.test/api/admin/autopilot-execution-providers": PublicSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
                text='{"detail":"Forbidden"}',
            ),
            "api.example.test/api/checkout-sessions": PublicSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
                text='{"detail":"Forbidden"}',
            ),
            "api.example.test/api/checkout-sessions/availability": PublicSmokeHttpResponse(
                status_code=200,
                payload={
                    "checkout_available": True,
                    "buyer_allowed": True,
                    "rollout_mode": "public",
                    "checkout_mode": "live",
                },
                text='{"checkout_available":true,"buyer_allowed":true}',
            ),
            "api.example.test/api/vehicle-requests/42/closing-audits": PublicSmokeHttpResponse(
                status_code=402,
                payload={
                    "detail": {
                        "code": "entitlement_required",
                        "message": "A qualifying paid purchase is required",
                    }
                },
                text='{"detail":{"code":"entitlement_required"}}',
            ),
        }
    )

    report = run_production_public_smoke(
        ProductionPublicSmokeConfig(
            api_base_url="https://api.example.test",
            web_base_url="https://www.example.test",
            buyer_session_cookie=session_cookie,
            entitlement_request_id=42,
        ),
        transport=transport,
    )

    assert report.passed is True
    assert report.read_only is True
    assert report.external_provider_called is False
    assert report.endpoint_count == 10
    availability = next(
        endpoint
        for endpoint in report.endpoints
        if endpoint.name == "checkout_availability_for_buyer"
    )
    assert availability.method == "GET"
    assert availability.status_code == 200
    availability_call = transport.calls[-2]
    assert availability_call[0] == "GET"
    assert availability_call[2]["Cookie"] == (
        f"otdzen_buyer_session={session_cookie}"
    )
    entitlement = next(
        endpoint
        for endpoint in report.endpoints
        if endpoint.name == "closing_audit_without_entitlement"
    )
    assert entitlement.method == "POST"
    assert entitlement.status_code == 402
    assert entitlement.response_summary["detail"]["code"] == "entitlement_required"

    entitlement_call = transport.calls[-1]
    assert entitlement_call[0] == "POST"
    assert entitlement_call[2]["Cookie"] == (
        f"otdzen_buyer_session={session_cookie}"
    )
    assert entitlement_call[2]["Content-Type"].startswith(
        "multipart/form-data; boundary="
    )
    assert entitlement_call[3] is not None
    assert b'filename="empty.txt"' in entitlement_call[3]
    assert session_cookie not in report.model_dump_json()


def test_production_public_smoke_rejects_wrong_entitlement_denial_code() -> None:
    session_cookie = "signed-session-cookie"

    class WrongDenialTransport(FakeTransport):
        def __call__(
            self,
            method: str,
            url: str,
            headers: dict[str, str],
            body: bytes | None,
            timeout_seconds: float,
        ) -> PublicSmokeHttpResponse:
            parsed = urlparse(url)
            if parsed.path.endswith("/closing-audits"):
                self.calls.append(
                    (method, url, headers, body, timeout_seconds)
                )
                return PublicSmokeHttpResponse(
                    status_code=402,
                    payload={
                        "detail": {
                            "code": "entitlement_exhausted",
                            "message": "No scans remain",
                        }
                    },
                    text='{"detail":{"code":"entitlement_exhausted"}}',
                )
            return super().__call__(
                method,
                url,
                headers,
                body,
                timeout_seconds,
            )

    transport = WrongDenialTransport(
        {
            "api.example.test/health": PublicSmokeHttpResponse(
                status_code=200,
                payload={"status": "ok"},
                text='{"status":"ok"}',
            ),
            "www.example.test/": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Upload my quote A dealer worksheet goes in. A clean OTD board comes out. Run sample teardown Apply for the $99 Texas pilot Start deal check</html>",
            ),
            "www.example.test/audit": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Start with the quote you already have. Upload or paste a dealer quote.</html>",
            ),
            "www.example.test/sample-teardown": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Watch a messy dealer quote become a clean OTD board. 2025 Toyota Camry XSE AWD Approval wall preview</html>",
            ),
            "www.example.test/dealer-fee-checker": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Check dealer fees before they become your deal. Mandatory, optional, suspicious, or unclear. Upload my quote</html>",
            ),
            "www.example.test/out-the-door-price-calculator": PublicSmokeHttpResponse(
                status_code=200,
                text="<html>Estimate the real price before the dealership visit. Dealer-controlled fees subtotal This is an estimate, not tax, legal, or financing advice.</html>",
            ),
            "api.example.test/api/admin/autopilot-execution-providers": PublicSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
                text='{"detail":"Forbidden"}',
            ),
            "api.example.test/api/checkout-sessions": PublicSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
                text='{"detail":"Forbidden"}',
            ),
            "api.example.test/api/checkout-sessions/availability": PublicSmokeHttpResponse(
                status_code=200,
                payload={
                    "checkout_available": True,
                    "buyer_allowed": True,
                    "rollout_mode": "public",
                    "checkout_mode": "live",
                },
                text='{"checkout_available":true,"buyer_allowed":true}',
            ),
        }
    )

    report = run_production_public_smoke(
        ProductionPublicSmokeConfig(
            api_base_url="https://api.example.test",
            web_base_url="https://www.example.test",
            buyer_session_cookie=session_cookie,
            entitlement_request_id=42,
        ),
        transport=transport,
    )

    assert report.passed is False
    entitlement = report.endpoints[-1]
    assert entitlement.reason == (
        "Expected error detail code 'entitlement_required', "
        "got 'entitlement_exhausted'."
    )


def test_production_public_smoke_redacts_cookie_from_failures_and_summaries() -> None:
    session_cookie = "super-secret-session-cookie"

    class SecretEchoTransport:
        def __call__(
            self,
            method: str,
            url: str,
            headers: dict[str, str],
            body: bytes | None,
            timeout_seconds: float,
        ) -> PublicSmokeHttpResponse:
            raise RuntimeError(
                f"request failed with cookie {headers.get('Cookie', session_cookie)}"
            )

    report = run_production_public_smoke(
        ProductionPublicSmokeConfig(
            api_base_url="https://api.example.test",
            web_base_url="https://www.example.test",
            buyer_session_cookie=session_cookie,
            entitlement_request_id=42,
        ),
        transport=SecretEchoTransport(),
    )

    serialized = report.model_dump_json()
    assert session_cookie not in serialized
    assert "[REDACTED]" in serialized
