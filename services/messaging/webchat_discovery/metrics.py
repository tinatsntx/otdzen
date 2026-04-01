from __future__ import annotations

from collections import Counter
from threading import Lock


_COUNTER_LOCK = Lock()
_COUNTERS: Counter[str] = Counter()


def increment_metric(name: str, value: int = 1) -> None:
    with _COUNTER_LOCK:
        _COUNTERS[name] += value


def metric_snapshot() -> dict[str, int]:
    with _COUNTER_LOCK:
        return dict(sorted(_COUNTERS.items()))


def reset_metrics() -> None:
    with _COUNTER_LOCK:
        _COUNTERS.clear()
