"""Failure accounting uses only synthetic documents and an isolated database."""
import asyncio
from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
import pytest
from sqlalchemy import select

from packages.core.enums import ClosingAuditStatus
from packages.db.database import get_db
from packages.db.models import Artifact, AuditEvent, ClosingAudit, EntitlementUsage
from services.api.main import app
from services.api.security import reset_rate_limit_store
from services.billing.entitlements import consume_entitlement
from services.ingest.artifacts import extract_text_from_artifact
from test_package_entitlement_enforcement import (
    _buyer_headers, _client, _engine_session, _seed_buyer, _seed_paid_purchase, _seed_request,
)


def scanned_pdf():
    # A genuine image-only PDF page: an image XObject, with no text layer.
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=200)
    image = DecodedStreamObject()
    image.set_data(b"\x80\x80\x80")
    image.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
                  NameObject("/Width"): NumberObject(1), NameObject("/Height"): NumberObject(1),
                  NameObject("/ColorSpace"): NameObject("/DeviceRGB"), NameObject("/BitsPerComponent"): NumberObject(8)})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): writer._add_object(image)})})
    content = DecodedStreamObject()
    content.set_data(b"q 600 0 0 200 0 0 cm /Im0 Do Q")
    page[NameObject("/Contents")] = writer._add_object(content)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


@pytest.fixture(autouse=True)
def isolated_closing(monkeypatch):
    reset_rate_limit_store()
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
    monkeypatch.setenv("OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED", "true")

    def forbidden_ocr(*_args, **_kwargs):
        pytest.fail("Synthetic PDF and text tests must not call image OCR")

    monkeypatch.setattr("services.ingest.artifacts._extract_image_text", forbidden_ocr)
    yield
    reset_rate_limit_store()


async def with_purchase(scenario, *, package_id="deal_check_pass", status="paid"):
    engine, factory = await _engine_session()

    async def override_db():
        async with factory() as db:
            yield db

    try:
        async with factory() as db:
            await _seed_buyer(db)
            request = await _seed_request(db)
            purchase = await _seed_paid_purchase(db, buyer_id=1, package_id=package_id,
                                                vehicle_request_id=request.id)
            purchase.status = status
            if status == "refunded":
                purchase.entitlement_status = "revoked"
            await db.commit()
        app.dependency_overrides[get_db] = override_db
        await scenario(factory, purchase.id)
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def post_closing(client, file):
    return client.post("/api/vehicle-requests/1/closing-audits", headers=_buyer_headers(),
                       files={"file": file}, data={"expected_total_due": "33800"})


@pytest.mark.parametrize("package_id", ["deal_check_pass", "closing_shield_only"])
@pytest.mark.parametrize("kind", ["binary", "scanned_pdf"])
def test_failed_extraction_keeps_allowance_and_valid_retry_consumes_once(package_id, kind):
    async def scenario(factory, purchase_id):
        file = ("unreadable.bin", b"\x00\x01\x02", "application/octet-stream") if kind == "binary" else (
            "synthetic-scan.pdf", scanned_pdf(), "application/pdf")
        client = _client()
        for _ in range(2):
            failed = post_closing(client, file)
            assert failed.status_code == 400
        async with factory() as db:
            failures = (await db.execute(select(ClosingAudit))).scalars().all()
            assert len(failures) == 2
            assert all(audit.status == ClosingAuditStatus.FAILED and audit.needs_buyer_review for audit in failures)
            assert all(audit.upload_artifact_id for audit in failures)
            assert not (await db.execute(select(EntitlementUsage))).scalars().all()
            events = (await db.execute(select(AuditEvent).where(AuditEvent.event_type == "closing_audit.parse_failed"))).scalars().all()
            assert len(events) == 2
            assert all("blob_bytes" not in event.payload_json for event in events)

        assert "No scan allowance was used" in failed.json()["detail"]
        assert "text-based PDF" in failed.json()["detail"]
        assert "Scanned PDFs are not supported" in failed.json()["detail"]

        success = post_closing(client, ("worksheet.txt", "Customer cash due on delivery $33,800\nDoc fee $225\nSales tax $1,900\n", "text/plain"))
        assert success.status_code == 200, success.text
        assert success.json()["status"] != "failed"
        async with factory() as db:
            usages = (await db.execute(select(EntitlementUsage))).scalars().all()
            assert sorted(usage.capability for usage in usages) == ["closing_shield", "document_scan"]
            assert all(usage.units == 1 and usage.resource_id == str(success.json()["id"]) for usage in usages)
            # A retried consumption for this same completed audit is idempotent.
            again = await consume_entitlement(db, buyer_id=1, purchase_id=purchase_id,
                vehicle_request_id=1, capability="document_scan", resource_type="closing_audit",
                resource_id=str(success.json()["id"]), idempotency_key=f"document_scan:closing_audit:{success.json()['id']}")
            assert again.id == next(usage.id for usage in usages if usage.capability == "document_scan")
            await db.commit()

    asyncio.run(with_purchase(scenario, package_id=package_id))


def test_scanned_pdf_has_no_ocr_fallback():
    assert extract_text_from_artifact(filename="synthetic-scan.pdf", content_type="application/pdf",
                                      blob_bytes=scanned_pdf(), enable_image_ocr=True) is None


def test_unreadable_retries_still_obey_write_rate_limit(monkeypatch):
    monkeypatch.setenv("OTDZEN_WRITE_RATE_LIMIT", "2")

    async def scenario(factory, _purchase_id):
        client = _client()
        responses = [post_closing(client, ("bad.bin", b"\x00\x01", "application/octet-stream")) for _ in range(3)]
        assert [r.status_code for r in responses] == [400, 400, 429]
        assert int(responses[-1].headers["retry-after"]) > 0
        async with factory() as db:
            assert len((await db.execute(select(ClosingAudit))).scalars().all()) == 2
            assert not (await db.execute(select(EntitlementUsage))).scalars().all()

    asyncio.run(with_purchase(scenario))


@pytest.mark.parametrize("status", ["pending", "refunded"])
def test_unpaid_or_refunded_buyer_cannot_use_failure_path(status):
    async def scenario(factory, _purchase_id):
        assert post_closing(_client(), ("bad.bin", b"\x00\x01", "application/octet-stream")).status_code == 402
        async with factory() as db:
            assert not (await db.execute(select(Artifact))).scalars().all()
            assert not (await db.execute(select(ClosingAudit))).scalars().all()
            assert not (await db.execute(select(EntitlementUsage))).scalars().all()

    asyncio.run(with_purchase(scenario, status=status))


def test_failed_upload_preserves_last_scan_and_exhaustion_still_blocks():
    async def scenario(factory, purchase_id):
        async with factory() as db:
            for index in range(4):
                await consume_entitlement(db, buyer_id=1, purchase_id=purchase_id, vehicle_request_id=1,
                    capability="document_scan", idempotency_key=f"prior:{index}", resource_type="artifact", resource_id=f"synthetic-{index}")
            await db.commit()
        client = _client()
        assert post_closing(client, ("bad.bin", b"\x00\x01", "application/octet-stream")).status_code == 400
        readable = ("last.txt", "Customer cash due on delivery $33,800\nDoc fee $225\nSales tax $1,900\n", "text/plain")
        assert post_closing(client, readable).status_code == 200
        exhausted = post_closing(client, readable)
        assert exhausted.status_code == 402
        assert exhausted.json()["detail"]["code"] == "entitlement_exhausted"
        async with factory() as db:
            usages = (await db.execute(select(EntitlementUsage).where(EntitlementUsage.capability == "document_scan"))).scalars().all()
            assert sum(usage.units for usage in usages) == 5

    asyncio.run(with_purchase(scenario))
