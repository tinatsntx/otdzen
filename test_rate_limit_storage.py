import asyncio

import httpx
import pytest
from fastapi import FastAPI

from services.api import security


def test_dynamic_and_unknown_paths_share_bounded_route_buckets(monkeypatch):
    async def run():
        monkeypatch.setenv("OTDZEN_READ_RATE_LIMIT", "2")
        security.reset_rate_limit_store()
        app = FastAPI()
        app.add_middleware(security.RateLimitMiddleware)

        @app.get("/items/{item_id}")
        async def item(item_id: int):
            return {"id": item_id}

        @app.get("/other")
        async def other():
            return {}

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://localhost") as client:
            assert (await client.get("/items/1")).status_code == 200
            assert (await client.get("/items/2")).status_code == 200
            blocked = await client.get("/items/3")
            assert blocked.status_code == 429
            assert int(blocked.headers["retry-after"]) > 0
            assert (await client.get("/other")).status_code == 200
            for index in range(20):
                response = await client.get(f"/unknown/{index}")
                assert response.status_code == (404 if index < 2 else 429)
            assert len(security._rate_limit_store) == 3
    asyncio.run(run())


def test_expired_buckets_are_reclaimed_without_revisiting_each_key(monkeypatch):
    async def run():
        now = [1000.0]
        monkeypatch.setattr(security.time, "time", lambda: now[0])
        monkeypatch.setenv("OTDZEN_RATE_LIMIT_WINDOW_SECONDS", "60")
        security.reset_rate_limit_store()
        app = FastAPI()
        app.add_middleware(security.RateLimitMiddleware)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://localhost") as client:
            for index in range(8):
                await client.get("/unknown", headers={"x-forwarded-for": f"203.0.113.{index + 1}"})
            now[0] += 61
            await client.get("/another", headers={"x-forwarded-for": "203.0.113.99"})
            assert len(security._rate_limit_store) == 1
    asyncio.run(run())


def test_bucket_capacity_fails_closed_without_resetting_existing_allowances(monkeypatch):
    async def run():
        security.reset_rate_limit_store()
        monkeypatch.setattr(security, "MAX_RATE_LIMIT_BUCKETS", 2, raising=False)
        monkeypatch.setenv("OTDZEN_READ_RATE_LIMIT", "1")
        app = FastAPI()
        app.add_middleware(security.RateLimitMiddleware)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://localhost") as client:
            for ip in ("203.0.113.1", "203.0.113.2"):
                await client.get("/unknown", headers={"x-forwarded-for": ip})
            response = await client.get("/unknown", headers={"x-forwarded-for": "203.0.113.3"})
            assert response.status_code == 429
            assert len(security._rate_limit_store) == 2
            assert (await client.get("/unknown", headers={"x-forwarded-for": "203.0.113.1"})).status_code == 429
    asyncio.run(run())


@pytest.mark.parametrize("limit", [0, -1])
def test_disabled_read_quota_does_not_leave_empty_buckets(monkeypatch, limit):
    async def run():
        monkeypatch.setenv("OTDZEN_READ_RATE_LIMIT", str(limit))
        app = FastAPI()
        app.add_middleware(security.RateLimitMiddleware)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://localhost") as client:
            assert (await client.get("/unknown")).status_code == 429
            assert (await client.get("/unknown")).status_code == 429
            assert not security._rate_limit_store
            monkeypatch.setenv("OTDZEN_READ_RATE_LIMIT", "1")
            assert (await client.get("/unknown")).status_code == 404
            assert (await client.get("/unknown")).status_code == 429
    asyncio.run(run())
