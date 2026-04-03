from __future__ import annotations

import re
from dataclasses import dataclass


SUBJECT_PREFIX_PATTERN = re.compile(r"^(?:(?:re|fw|fwd)\s*:\s*)+", re.IGNORECASE)
MESSAGE_ID_PATTERN = re.compile(r"<[^<>\s]+>")


@dataclass(frozen=True)
class OutboundThreadHeaders:
    subject: str
    in_reply_to: str | None
    references: str | None


def normalize_subject_line(value: str | None) -> str | None:
    if not value:
        return None
    collapsed = re.sub(r"\s+", " ", value.strip())
    normalized = SUBJECT_PREFIX_PATTERN.sub("", collapsed)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized.lower() or None


def canonical_message_id(value: str | None) -> str | None:
    raw_value = (value or "").strip()
    if not raw_value:
        return None
    if raw_value.startswith("<") and raw_value.endswith(">"):
        return raw_value
    return f"<{raw_value.strip('<>')}>"


def message_id_variants(value: str | None) -> set[str]:
    canonical = canonical_message_id(value)
    if canonical is None:
        return set()
    stripped = canonical.strip("<>")
    return {canonical, stripped}


def split_references(value: str | None) -> list[str]:
    raw_value = (value or "").strip()
    if not raw_value:
        return []
    matched = MESSAGE_ID_PATTERN.findall(raw_value)
    if matched:
        return _dedupe_preserving_order(canonical_message_id(item) for item in matched if item)
    tokens = re.split(r"[\s,]+", raw_value)
    return _dedupe_preserving_order(canonical_message_id(item) for item in tokens if item)


def build_reference_chain(*, previous_references: str | None, parent_message_id: str | None) -> str | None:
    values = split_references(previous_references)
    parent = canonical_message_id(parent_message_id)
    if parent:
        values.append(parent)
    deduped = _dedupe_preserving_order(values)
    return " ".join(deduped) if deduped else None


def build_outbound_thread_headers(
    *,
    subject: str | None,
    parent_subject: str | None,
    parent_message_id: str | None,
    previous_references: str | None,
) -> OutboundThreadHeaders:
    base_subject = (subject or "").strip() or (parent_subject or "").strip() or "OTDZEN request"
    normalized_parent = normalize_subject_line(parent_subject)
    normalized_base = normalize_subject_line(base_subject)
    resolved_subject = base_subject
    if parent_message_id:
        reply_base = parent_subject or base_subject
        if normalized_parent and normalized_base and normalized_parent != normalized_base:
            resolved_subject = parent_subject or base_subject
        elif not re.match(r"^\s*re\s*:", base_subject, flags=re.IGNORECASE):
            resolved_subject = f"Re: {reply_base}"
    return OutboundThreadHeaders(
        subject=resolved_subject,
        in_reply_to=canonical_message_id(parent_message_id),
        references=build_reference_chain(
            previous_references=previous_references,
            parent_message_id=parent_message_id,
        ),
    )


def _dedupe_preserving_order(values: list[str | None] | tuple[str | None, ...] | set[str] | list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        normalized = (value or "").strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped
