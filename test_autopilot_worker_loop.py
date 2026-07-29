from __future__ import annotations

import asyncio

import pytest

from apps.worker import main as worker


def _disable_other_loops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OTDZEN_WORKER_ENABLE_IMAP", "false")
    monkeypatch.setenv("OTDZEN_WORKER_ENABLE_OUTBOUND_RETRY", "false")
    monkeypatch.setenv("OTDZEN_WORKER_ENABLE_CONTACT_DISCOVERY", "false")
    monkeypatch.setenv("OTDZEN_WORKER_ENABLE_VOICE_ESCALATION", "false")


def test_worker_once_runs_stub_autopilot_iteration_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _disable_other_loops(monkeypatch)
    monkeypatch.setenv("OTDZEN_WORKER_ENABLE_AUTOPILOT_LOOP", "true")
    calls = 0

    async def fake_iteration() -> dict[str, int]:
        nonlocal calls
        calls += 1
        return {"runs_seen": 0, "external_provider_calls": 0}

    monkeypatch.setattr(
        worker,
        "run_autopilot_worker_iteration",
        fake_iteration,
    )
    asyncio.run(worker.run_worker(once=True))
    assert calls == 1


def test_worker_autopilot_loop_is_disabled_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _disable_other_loops(monkeypatch)
    monkeypatch.delenv("OTDZEN_WORKER_ENABLE_AUTOPILOT_LOOP", raising=False)
    calls = 0

    async def fake_iteration() -> dict[str, int]:
        nonlocal calls
        calls += 1
        return {}

    monkeypatch.setattr(
        worker,
        "run_autopilot_worker_iteration",
        fake_iteration,
    )
    asyncio.run(worker.run_worker(once=True))
    assert calls == 0
