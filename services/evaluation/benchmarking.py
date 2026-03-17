from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from packages.db.models import VehicleRequest
from services.pricing.money import cents_to_float, clamp_cents, money_to_cents


@dataclass(frozen=True)
class DealCandidate:
    quote_id: int
    conversation_id: int
    dealer_name: str
    clean_otd_cents: int
    quoted_otd_cents: int
    suspicious_fees_cents: int
    parse_confidence: float


@dataclass(frozen=True)
class BenchmarkSnapshotValues:
    sample_size: int
    best_clean_otd_cents: int
    median_clean_otd_cents: int
    target_low_otd_cents: int
    target_high_otd_cents: int
    strong_deal_threshold_cents: int
    walk_away_threshold_cents: int
    recommended_next_counter_cents: int
    summary: dict[str, int | float | str]


def _median(sorted_values: Sequence[int]) -> int:
    if not sorted_values:
        return 0
    middle = len(sorted_values) // 2
    if len(sorted_values) % 2 == 1:
        return sorted_values[middle]
    return (sorted_values[middle - 1] + sorted_values[middle]) // 2


def build_benchmark_snapshot(
    request: VehicleRequest,
    candidates: Sequence[DealCandidate],
) -> BenchmarkSnapshotValues:
    target_cents = money_to_cents(request.target_otd)

    if not candidates:
        target_high = target_cents
        target_low = max(target_high - 50000, 0)
        return BenchmarkSnapshotValues(
            sample_size=0,
            best_clean_otd_cents=target_cents,
            median_clean_otd_cents=target_cents,
            target_low_otd_cents=target_low,
            target_high_otd_cents=target_high,
            strong_deal_threshold_cents=target_high + 25000,
            walk_away_threshold_cents=target_high + 150000,
            recommended_next_counter_cents=max(target_high - 25000, 0),
            summary={
                "mode": "target_only",
                "spread_cents": 0,
                "suspicious_quote_count": 0,
            },
        )

    ordered = sorted(candidates, key=lambda candidate: candidate.clean_otd_cents)
    clean_values = [candidate.clean_otd_cents for candidate in ordered]
    best_clean = clean_values[0]
    median_clean = _median(clean_values)
    spread = clean_values[-1] - best_clean
    suspicious_quote_count = sum(1 for candidate in ordered if candidate.suspicious_fees_cents > 0)

    range_width = clamp_cents(max(spread // 3, 25000), lower=25000, upper=150000)
    target_high = min(target_cents, best_clean) if target_cents else best_clean
    if target_high <= 0:
        target_high = best_clean
    target_low = max(target_high - range_width, 0)

    strong_deal_threshold = target_high + clamp_cents(range_width // 2, lower=15000, upper=50000)
    walk_away_threshold = max(
        target_cents + 100000,
        best_clean + 75000,
        median_clean + clamp_cents(spread // 2, lower=50000, upper=150000),
    )
    counter_step = clamp_cents(max(spread // 4, 15000), lower=15000, upper=75000)
    recommended_next_counter = max(min(best_clean - counter_step, target_high), target_low)

    return BenchmarkSnapshotValues(
        sample_size=len(ordered),
        best_clean_otd_cents=best_clean,
        median_clean_otd_cents=median_clean,
        target_low_otd_cents=target_low,
        target_high_otd_cents=target_high,
        strong_deal_threshold_cents=strong_deal_threshold,
        walk_away_threshold_cents=walk_away_threshold,
        recommended_next_counter_cents=recommended_next_counter,
        summary={
            "mode": "quotes",
            "spread_cents": spread,
            "best_quote_id": ordered[0].quote_id,
            "suspicious_quote_count": suspicious_quote_count,
            "median_minus_best_cents": max(median_clean - best_clean, 0),
        },
    )


def benchmark_to_payload(snapshot_id: int, request_id: int, values: BenchmarkSnapshotValues) -> dict[str, object]:
    return {
        "id": snapshot_id,
        "vehicle_request_id": request_id,
        "sample_size": values.sample_size,
        "best_clean_otd": cents_to_float(values.best_clean_otd_cents),
        "median_clean_otd": cents_to_float(values.median_clean_otd_cents),
        "target_low_otd": cents_to_float(values.target_low_otd_cents),
        "target_high_otd": cents_to_float(values.target_high_otd_cents),
        "strong_deal_threshold": cents_to_float(values.strong_deal_threshold_cents),
        "walk_away_threshold": cents_to_float(values.walk_away_threshold_cents),
        "recommended_next_counter": cents_to_float(values.recommended_next_counter_cents),
        "summary_json": values.summary,
    }
