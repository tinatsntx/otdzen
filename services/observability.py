"""Sentry wiring shared by the API and worker processes.

Fail-closed: when ``OTDZEN_SENTRY_DSN`` is unset the process runs without
error reporting. Secrets are never sent — ``send_default_pii`` stays off.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def init_sentry(service_name: str) -> bool:
    dsn = os.getenv("OTDZEN_SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
        from sentry_sdk.integrations.logging import LoggingIntegration
    except ImportError:
        logger.warning("OTDZEN_SENTRY_DSN set but sentry-sdk is not installed")
        return False

    traces_sample_rate = float(os.getenv("OTDZEN_SENTRY_TRACES_SAMPLE_RATE", "0") or 0)
    sentry_sdk.init(
        dsn=dsn,
        environment=os.getenv("OTDZEN_SENTRY_ENVIRONMENT")
        or os.getenv("RENDER_ENV")
        or "production",
        release=os.getenv("RENDER_GIT_COMMIT") or os.getenv("GIT_SHA") or None,
        server_name=f"otdzen-{service_name}",
        send_default_pii=False,
        traces_sample_rate=traces_sample_rate,
        integrations=[
            LoggingIntegration(level=logging.WARNING, event_level=logging.ERROR),
        ],
    )
    return True
