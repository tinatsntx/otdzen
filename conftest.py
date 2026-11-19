"""Hermetic defaults, installed before application modules can load local .env files."""
import asyncio
import os

import pytest


# Tests must opt into individual integrations using monkeypatch, never host credentials.
for key in tuple(os.environ):
    if key.startswith(("OTDZEN_", "STRIPE_", "SENDGRID_", "TWILIO_", "OPENAI_", "VOICE_", "MAIL_", "EMAIL_", "IMAP_", "SMTP_", "LINEAR_", "GITHUB_USER_REPORT_")):
        os.environ.pop(key, None)
for key in ("RENDER", "ENVIRONMENT", "SESSION_COOKIE_SECRET"):
    os.environ.pop(key, None)
os.environ.update({
    "PYTHON_DOTENV_DISABLED": "1",
    "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
    "OTDZEN_API_INTERNAL_KEY": "isolated-test-key",
    "OTDZEN_DISABLE_BACKGROUND_WORKERS": "true",
    "OTDZEN_ENABLE_LLM_PARSER": "false",
    "OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED": "false",
    "OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH": "true",
})


@pytest.fixture(scope="session", autouse=True)
def isolated_default_database():
    from packages.db.database import Base, get_engine
    import packages.db.models  # noqa: F401

    async def prepare():
        async with get_engine().begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(prepare())


@pytest.fixture(autouse=True)
def isolated_rate_limits():
    """Each synthetic client scenario starts with its own rate-limit history."""
    from services.api.security import reset_rate_limit_store

    reset_rate_limit_store()
    yield
    reset_rate_limit_store()
