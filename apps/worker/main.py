from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import signal
from collections.abc import Awaitable, Callable
from typing import Any

from packages.db.database import AsyncSessionLocal
from apps.worker.jobs.autopilot_loop import (
    autopilot_loop_seconds,
    run_autopilot_worker_iteration,
)
from apps.worker.jobs.buyer_notifications import (
    buyer_notification_loop_seconds,
    run_buyer_notification_worker_iteration,
)
from services.api.audit import record_request_audit_event
from services.api.main import (
    auto_send_bootstrapped_messages,
    outbound_retry_seconds,
    poll_imap_inbox,
    run_contact_discovery_queue_iteration,
)
from services.messaging.adapter import email_adapter
from services.messaging.twilio_gateway import twilio_outbound_configured
from services.messaging.webchat_discovery.controls import (
    contact_discovery_batch_size,
    contact_discovery_chat_first_enabled,
    contact_discovery_loop_seconds,
)
from services.orchestrator.voice_escalation import (
    run_voice_contact_escalation_iteration as run_voice_escalation_iteration,
    voice_contact_escalation_batch_size,
    voice_contact_escalation_enabled,
    voice_contact_escalation_loop_seconds,
)


logger = logging.getLogger("otdzen.worker")


IterationCallback = Callable[[], Awaitable[dict[str, Any]]]


def _env_flag(name: str, *, default: bool) -> bool:
    raw_value = os.getenv(name, "").strip().lower()
    if not raw_value:
        return default
    return raw_value in {"1", "true", "yes", "on"}


def worker_imap_enabled() -> bool:
    return _env_flag("OTDZEN_WORKER_ENABLE_IMAP", default=True)


def worker_outbound_retry_enabled() -> bool:
    return _env_flag("OTDZEN_WORKER_ENABLE_OUTBOUND_RETRY", default=True)


def worker_contact_discovery_enabled() -> bool:
    return _env_flag("OTDZEN_WORKER_ENABLE_CONTACT_DISCOVERY", default=True)


def worker_voice_escalation_enabled() -> bool:
    return _env_flag("OTDZEN_WORKER_ENABLE_VOICE_ESCALATION", default=True)


def worker_autopilot_loop_enabled() -> bool:
    return _env_flag("OTDZEN_WORKER_ENABLE_AUTOPILOT_LOOP", default=False)


def worker_buyer_notifications_enabled() -> bool:
    return _env_flag(
        "OTDZEN_WORKER_ENABLE_BUYER_NOTIFICATIONS",
        default=True,
    )


def configure_logging() -> None:
    level_name = os.getenv("OTDZEN_LOG_LEVEL", "INFO").strip().upper() or "INFO"
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


async def run_imap_poll_iteration(*, max_messages: int = 20) -> dict[str, Any]:
    async with AsyncSessionLocal() as db:
        result = await poll_imap_inbox(db, request=None, max_messages=max_messages)
        if any(int(count or 0) for count in result.values()):
            await record_request_audit_event(
                db,
                None,
                event_type="messaging.imap_poll",
                entity_type="messaging",
                entity_id="imap",
                payload=result,
            )
            await db.commit()
        return result


async def run_outbound_retry_iteration() -> dict[str, Any]:
    async with AsyncSessionLocal() as db:
        sent_count = await auto_send_bootstrapped_messages(db, request=None, request_id=None)
        if sent_count > 0:
            await record_request_audit_event(
                db,
                None,
                event_type="messaging.outbound_retry",
                entity_type="messaging",
                entity_id="outbound",
                payload={"sent_count": sent_count},
            )
        await db.commit()
        return {"sent_count": sent_count}


async def run_contact_discovery_iteration() -> dict[str, Any]:
    async with AsyncSessionLocal() as db:
        result = await run_contact_discovery_queue_iteration(
            db,
            request=None,
            max_runs=contact_discovery_batch_size(),
        )
        if result.get("runs_started", 0) > 0 or result.get("queued_candidates", 0) > 0:
            await record_request_audit_event(
                db,
                None,
                event_type="messaging.contact_discovery",
                entity_type="messaging",
                entity_id="contact_discovery",
                payload=result,
            )
        await db.commit()
        return result


async def run_voice_escalation_worker_iteration() -> dict[str, Any]:
    async with AsyncSessionLocal() as db:
        result = await run_voice_escalation_iteration(
            db,
            max_runs=voice_contact_escalation_batch_size(),
        )
        if result.get("calls_started", 0) > 0 or result.get("queued_candidates", 0) > 0:
            await record_request_audit_event(
                db,
                None,
                event_type="messaging.voice_contact_escalation",
                entity_type="messaging",
                entity_id="voice_contact_escalation",
                payload=result,
            )
        await db.commit()
        return result


async def _run_loop(
    *,
    loop_name: str,
    stop_event: asyncio.Event,
    interval_seconds: Callable[[], float],
    iteration: IterationCallback,
) -> None:
    logger.info("worker.loop_started %s", json.dumps({"loop": loop_name}, sort_keys=True))
    while not stop_event.is_set():
        try:
            result = await iteration()
            logger.info(
                "worker.loop_iteration %s",
                json.dumps({"loop": loop_name, "result": result}, sort_keys=True, default=str),
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Worker loop failed: %s", loop_name)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=max(float(interval_seconds()), 1.0))
        except asyncio.TimeoutError:
            continue


def _install_signal_handlers(stop_event: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()

    def _request_stop() -> None:
        if not stop_event.is_set():
            stop_event.set()

    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, _request_stop)
        except NotImplementedError:
            signal.signal(signum, lambda *_args: _request_stop())


async def run_worker(*, once: bool = False, max_messages: int = 20) -> None:
    from services.pilot.readiness import worker_readiness
    logger.info("worker.pilot_readiness %s", json.dumps(worker_readiness(), sort_keys=True))
    stop_event = asyncio.Event()
    _install_signal_handlers(stop_event)

    enabled_loops: list[str] = []
    tasks: list[asyncio.Task[None]] = []

    if worker_imap_enabled():
        if email_adapter.imap_enabled:
            enabled_loops.append("imap")
            if once:
                imap_result = await run_imap_poll_iteration(max_messages=max_messages)
                logger.info(
                    "worker.run_once_result %s",
                    json.dumps({"loop": "imap", "result": imap_result}, sort_keys=True, default=str),
                )
            else:
                tasks.append(
                    asyncio.create_task(
                        _run_loop(
                            loop_name="imap",
                            stop_event=stop_event,
                            interval_seconds=lambda: float(email_adapter.imap_poll_seconds),
                            iteration=lambda: run_imap_poll_iteration(max_messages=max_messages),
                        )
                    )
                )
        else:
            logger.warning("worker.loop_skipped %s", json.dumps({"loop": "imap", "reason": "not_configured"}))

    if worker_outbound_retry_enabled():
        if email_adapter.is_configured() or twilio_outbound_configured():
            enabled_loops.append("outbound_retry")
            if once:
                outbound_result = await run_outbound_retry_iteration()
                logger.info(
                    "worker.run_once_result %s",
                    json.dumps({"loop": "outbound_retry", "result": outbound_result}, sort_keys=True, default=str),
                )
            else:
                tasks.append(
                    asyncio.create_task(
                        _run_loop(
                            loop_name="outbound_retry",
                            stop_event=stop_event,
                            interval_seconds=lambda: float(outbound_retry_seconds()),
                            iteration=run_outbound_retry_iteration,
                        )
                    )
                )
        else:
            logger.warning(
                "worker.loop_skipped %s",
                json.dumps({"loop": "outbound_retry", "reason": "no_outbound_provider"}),
            )

    if worker_buyer_notifications_enabled():
        if email_adapter.is_configured():
            enabled_loops.append("buyer_notifications")
            if once:
                notification_result = (
                    await run_buyer_notification_worker_iteration()
                )
                logger.info(
                    "worker.run_once_result %s",
                    json.dumps(
                        {
                            "loop": "buyer_notifications",
                            "result": notification_result,
                        },
                        sort_keys=True,
                        default=str,
                    ),
                )
            else:
                tasks.append(
                    asyncio.create_task(
                        _run_loop(
                            loop_name="buyer_notifications",
                            stop_event=stop_event,
                            interval_seconds=buyer_notification_loop_seconds,
                            iteration=run_buyer_notification_worker_iteration,
                        )
                    )
                )
        else:
            logger.warning(
                "worker.loop_skipped %s",
                json.dumps(
                    {
                        "loop": "buyer_notifications",
                        "reason": "email_not_configured",
                    }
                ),
            )

    if worker_contact_discovery_enabled():
        if contact_discovery_chat_first_enabled():
            enabled_loops.append("contact_discovery")
            if once:
                contact_discovery_result = await run_contact_discovery_iteration()
                logger.info(
                    "worker.run_once_result %s",
                    json.dumps(
                        {"loop": "contact_discovery", "result": contact_discovery_result},
                        sort_keys=True,
                        default=str,
                    ),
                )
            else:
                tasks.append(
                    asyncio.create_task(
                        _run_loop(
                            loop_name="contact_discovery",
                            stop_event=stop_event,
                            interval_seconds=contact_discovery_loop_seconds,
                            iteration=run_contact_discovery_iteration,
                        )
                    )
                )
        else:
            logger.warning(
                "worker.loop_skipped %s",
                json.dumps({"loop": "contact_discovery", "reason": "chat_first_disabled"}),
            )

    if worker_voice_escalation_enabled():
        if voice_contact_escalation_enabled():
            enabled_loops.append("voice_contact_escalation")
            if once:
                voice_result = await run_voice_escalation_worker_iteration()
                logger.info(
                    "worker.run_once_result %s",
                    json.dumps(
                        {"loop": "voice_contact_escalation", "result": voice_result},
                        sort_keys=True,
                        default=str,
                    ),
                )
            else:
                tasks.append(
                    asyncio.create_task(
                        _run_loop(
                            loop_name="voice_contact_escalation",
                            stop_event=stop_event,
                            interval_seconds=voice_contact_escalation_loop_seconds,
                            iteration=run_voice_escalation_worker_iteration,
                        )
                    )
                )
        else:
            logger.warning(
                "worker.loop_skipped %s",
                json.dumps({"loop": "voice_contact_escalation", "reason": "disabled"}),
            )

    if _env_flag("OTDZEN_WORKER_ENABLE_DATA_RETENTION", default=False):
        async def run_data_retention_loop_iteration() -> dict[str, Any]:
            from services.privacy.retention import run_data_retention_iteration

            async with AsyncSessionLocal() as session:
                return await run_data_retention_iteration(session)

        enabled_loops.append("data_retention")
        if once:
            retention_result = await run_data_retention_loop_iteration()
            logger.info(
                "worker.run_once_result %s",
                json.dumps({"loop": "data_retention", "result": retention_result}, sort_keys=True, default=str),
            )
        else:
            tasks.append(
                asyncio.create_task(
                    _run_loop(
                        loop_name="data_retention",
                        stop_event=stop_event,
                        interval_seconds=lambda: float(
                            os.getenv("OTDZEN_RETENTION_LOOP_SECONDS", "86400") or 86400
                        ),
                        iteration=run_data_retention_loop_iteration,
                    )
                )
            )

    if worker_autopilot_loop_enabled():
        enabled_loops.append("autopilot_stub_loop")
        if once:
            autopilot_result = await run_autopilot_worker_iteration()
            logger.info(
                "worker.run_once_result %s",
                json.dumps(
                    {
                        "loop": "autopilot_stub_loop",
                        "result": autopilot_result,
                    },
                    sort_keys=True,
                    default=str,
                ),
            )
        else:
            tasks.append(
                asyncio.create_task(
                    _run_loop(
                        loop_name="autopilot_stub_loop",
                        stop_event=stop_event,
                        interval_seconds=autopilot_loop_seconds,
                        iteration=run_autopilot_worker_iteration,
                    )
                )
            )

    if not enabled_loops:
        logger.warning("worker.idle %s", json.dumps({"reason": "no_configured_loops"}, sort_keys=True))
        if once:
            return
        await stop_event.wait()
        return

    logger.info(
        "worker.started %s",
        json.dumps({"loops": enabled_loops, "once": once, "max_messages": max_messages}, sort_keys=True),
    )

    if once:
        return

    try:
        await stop_event.wait()
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("worker.stopped %s", json.dumps({"loops": enabled_loops}, sort_keys=True))


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run OTDZEN background worker loops")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run each enabled worker loop once and then exit",
    )
    parser.add_argument(
        "--max-messages",
        type=int,
        default=20,
        help="Maximum inbound IMAP messages to process per poll iteration",
    )
    return parser


def main() -> None:
    configure_logging()
    from services.observability import init_sentry

    init_sentry("worker")
    parser = build_arg_parser()
    args = parser.parse_args()
    asyncio.run(run_worker(once=bool(args.once), max_messages=max(int(args.max_messages), 1)))


if __name__ == "__main__":
    main()
