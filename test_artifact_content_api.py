import asyncio

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import FinanceMode, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import Artifact, Buyer, VehicleRequest
from services.api.main import app


def test_request_artifact_content_endpoint_streams_pdf(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", active=True)
                request = VehicleRequest(
                    id=11,
                    buyer_id=buyer.id,
                    purchase_state="TX",
                    make="Toyota",
                    model="RAV4",
                    trim="XLE",
                    year_range="2026",
                    drivetrain="AWD",
                    msrp_cap=45000,
                    target_otd=42000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=150,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                artifact = Artifact(
                    id="artifact_pdf_source",
                    vehicle_request_id=request.id,
                    conversation_id=None,
                    filename="dealer quote.pdf",
                    content_type="application/pdf",
                    size_bytes=13,
                    sha256="sha",
                    extracted_text="Vehicle price and OTD total.",
                    uploaded_by_email="dealer@example.com",
                    blob_bytes=b"%PDF-1.4\n%%EOF",
                )
                session.add_all([buyer, request, artifact])
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = TestClient(app, base_url="https://api.otdzen.app")
            response = client.get(
                "/api/artifacts/artifact_pdf_source/content",
                headers={
                    "x-otdzen-internal-key": "topsecret",
                    "x-otdzen-buyer-id": "1",
                    "x-otdzen-buyer-email": "buyer@example.com",
                    "x-otdzen-buyer-name": "Buyer",
                },
            )

            assert response.status_code == 200
            assert response.headers["content-type"] == "application/pdf"
            assert response.headers["content-disposition"] == 'inline; filename="dealer quote.pdf"'
            assert response.content == b"%PDF-1.4\n%%EOF"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
