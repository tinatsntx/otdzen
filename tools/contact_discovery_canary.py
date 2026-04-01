from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from services.messaging.webchat_discovery.controls import (
    contact_discovery_canary_domain_cooldown_seconds,
    contact_discovery_canary_enabled,
    contact_discovery_canary_min_interval_seconds,
    contact_discovery_chat_fallback_enabled,
    contact_discovery_kill_switch_enabled,
)
from services.messaging.webchat_discovery.extraction import canonical_domain
from services.messaging.webchat_discovery.runner import run_contact_discovery_browser


logger = logging.getLogger("otdzen.contact_discovery.canary")


@dataclass(frozen=True)
class CanaryTarget:
    url: str
    dealer_domain: str | None = None
    alias_name: str = "OTDZEN Buyer Desk"
    alias_email: str | None = None


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _isoformat(value: datetime) -> str:
    return value.replace(microsecond=0).isoformat()


def _slug(value: str) -> str:
    cleaned = "".join(character if character.isalnum() else "-" for character in value.lower())
    collapsed = "-".join(part for part in cleaned.split("-") if part)
    return collapsed[:80] or "target"


def _default_prompt() -> str:
    return (
        "Hello, this is OTDZEN assisting a buyer with an active vehicle request. "
        "Please share the best direct sales or internet department email for written itemized quote requests."
    )


def _target_domain(target: CanaryTarget) -> str:
    return canonical_domain(target.dealer_domain or target.url) or urlparse(target.url).netloc.lower()


def load_canary_allowlist(path: str | Path) -> list[CanaryTarget]:
    allowlist_path = Path(path)
    raw_text = allowlist_path.read_text(encoding="utf-8").strip()
    if not raw_text:
        return []
    if allowlist_path.suffix.lower() == ".json":
        payload = json.loads(raw_text)
        if not isinstance(payload, list):
            raise ValueError("Canary allowlist JSON must be a list")
        targets: list[CanaryTarget] = []
        for item in payload:
            if isinstance(item, str):
                targets.append(CanaryTarget(url=item.strip()))
            elif isinstance(item, dict):
                url = str(item.get("url", "")).strip()
                if not url:
                    continue
                targets.append(
                    CanaryTarget(
                        url=url,
                        dealer_domain=str(item.get("dealer_domain", "")).strip() or None,
                        alias_name=str(item.get("alias_name", "")).strip() or "OTDZEN Buyer Desk",
                        alias_email=str(item.get("alias_email", "")).strip() or None,
                    )
                )
        return targets
    return [
        CanaryTarget(url=line.strip())
        for line in raw_text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def _load_state(state_path: Path) -> dict[str, str]:
    if not state_path.exists():
        return {}
    try:
        payload = json.loads(state_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    return {str(key): str(value) for key, value in payload.items()}


def _write_state(state_path: Path, state: dict[str, str]) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(dict(sorted(state.items())), indent=2), encoding="utf-8")


def _build_summary_report(records: list[dict[str, Any]]) -> dict[str, Any]:
    outcome_counts = Counter(record["outcome"] for record in records)
    failure_counts = Counter(
        record["failure_class"] for record in records if record.get("failure_class")
    )
    return {
        "generated_at": _isoformat(_utcnow()),
        "total_runs": len(records),
        "outcomes": dict(sorted(outcome_counts.items())),
        "failure_classes": dict(sorted(failure_counts.items())),
        "runs": records,
    }


def _summary_markdown(summary: dict[str, Any]) -> str:
    lines = [
        "# Contact Discovery Canary Report",
        "",
        f"- Generated at: {summary['generated_at']}",
        f"- Total runs: {summary['total_runs']}",
        "",
        "## Outcomes",
    ]
    for outcome, count in summary["outcomes"].items():
        lines.append(f"- {outcome}: {count}")
    lines.extend(["", "## Failure Classes"])
    if summary["failure_classes"]:
        for failure_class, count in summary["failure_classes"].items():
            lines.append(f"- {failure_class}: {count}")
    else:
        lines.append("- none")
    lines.extend(["", "## Runs", "", "| Outcome | Failure Class | URL | Email | Elapsed (s) | Artifact Dir |", "| --- | --- | --- | --- | ---: | --- |"])
    for run in summary["runs"]:
        lines.append(
            f"| {run['outcome']} | {run.get('failure_class') or ''} | {run['url']} | "
            f"{run.get('discovered_email') or ''} | {run['elapsed_seconds']:.2f} | {run['artifact_dir']} |"
        )
    return "\n".join(lines) + "\n"


async def run_contact_discovery_canary(
    *,
    allowlist_path: str | Path,
    output_dir: str | Path = "output/contact-discovery-canary",
    capture_trace: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    if contact_discovery_kill_switch_enabled():
        raise RuntimeError("Contact discovery kill switch is enabled")
    if not contact_discovery_canary_enabled():
        raise RuntimeError("Contact discovery canary is disabled outside staging")

    targets = load_canary_allowlist(allowlist_path)
    if not targets:
        raise ValueError("No canary targets were loaded from the allowlist")

    output_root = Path(output_dir)
    run_root = output_root / _utcnow().strftime("%Y%m%d-%H%M%S")
    state_path = output_root / "state.json"
    state = _load_state(state_path)
    min_interval = contact_discovery_canary_min_interval_seconds()
    domain_cooldown = contact_discovery_canary_domain_cooldown_seconds()
    alias_email = os.getenv("EMAIL_FROM", "quotes@otdzen.com")
    records: list[dict[str, Any]] = []
    last_run_started_at: float | None = None

    for index, target in enumerate(targets):
        if contact_discovery_kill_switch_enabled():
            raise RuntimeError("Contact discovery kill switch was enabled during the canary run")

        if last_run_started_at is not None and min_interval > 0:
            elapsed = asyncio.get_running_loop().time() - last_run_started_at
            if elapsed < min_interval:
                await asyncio.sleep(min_interval - elapsed)

        domain = _target_domain(target)
        now = _utcnow()
        artifact_dir = run_root / f"{index + 1:02d}-{_slug(domain)}"
        elapsed_seconds = 0.0
        last_seen_raw = state.get(domain)
        if not force and last_seen_raw:
            try:
                last_seen = datetime.fromisoformat(last_seen_raw)
            except ValueError:
                last_seen = None
            if last_seen is not None:
                seconds_since_last_run = (now - last_seen).total_seconds()
                if seconds_since_last_run < domain_cooldown:
                    records.append(
                        {
                            "url": target.url,
                            "dealer_domain": domain,
                            "outcome": "skipped",
                            "failure_class": "domain_cooldown",
                            "discovered_email": None,
                            "elapsed_seconds": elapsed_seconds,
                            "artifact_dir": str(artifact_dir),
                            "artifacts": [],
                        }
                    )
                    continue

        last_run_started_at = asyncio.get_running_loop().time()
        prompt_text = _default_prompt()
        started_at = asyncio.get_running_loop().time()
        result = await run_contact_discovery_browser(
            entry_url=target.url,
            dealer_domain=target.dealer_domain or domain,
            prompt_text=prompt_text,
            alias_name=target.alias_name,
            alias_email=target.alias_email or alias_email,
            alias_phone=None,
            enable_chat_fallback=contact_discovery_chat_fallback_enabled(),
            capture_trace=capture_trace,
        )
        elapsed_seconds = asyncio.get_running_loop().time() - started_at
        artifact_dir.mkdir(parents=True, exist_ok=True)
        artifact_records: list[str] = []
        for artifact in result.artifacts:
            artifact_path = artifact_dir / artifact.filename
            artifact_path.write_bytes(artifact.blob_bytes)
            artifact_records.append(str(artifact_path))
        if result.transcript_entries:
            transcript_path = artifact_dir / "transcript.json"
            transcript_path.write_text(
                json.dumps(
                    [
                        {
                            "role": entry.role,
                            "text": entry.text,
                            "timestamp": _isoformat(entry.timestamp.replace(tzinfo=UTC))
                            if entry.timestamp is not None
                            else None,
                            "extracted_emails": entry.extracted_emails,
                            "metadata": entry.metadata,
                        }
                        for entry in result.transcript_entries
                    ],
                    indent=2,
                ),
                encoding="utf-8",
            )
            artifact_records.append(str(transcript_path))
        outcome = "success" if result.contact_email is not None else "failure"
        record = {
            "url": target.url,
            "dealer_domain": domain,
            "outcome": outcome,
            "failure_class": None if outcome == "success" else result.status,
            "discovered_email": result.contact_email.value if result.contact_email is not None else None,
            "elapsed_seconds": round(elapsed_seconds, 3),
            "artifact_dir": str(artifact_dir),
            "artifacts": artifact_records,
            "final_url": result.final_url,
            "chat_widget_origin": result.chat_widget_origin,
            "metrics": result.metrics_json,
        }
        logger.info("contact_discovery.canary_run_summary %s", json.dumps(record, sort_keys=True))
        records.append(record)
        state[domain] = _isoformat(now)
        _write_state(state_path, state)

    summary = _build_summary_report(records)
    summary_path = run_root / "summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    markdown_path = run_root / "summary.md"
    markdown_path.write_text(_summary_markdown(summary), encoding="utf-8")
    return {
        "summary_path": str(summary_path),
        "markdown_path": str(markdown_path),
        "report": summary,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run staging canaries for dealer contact discovery")
    parser.add_argument("--allowlist", required=True, help="Path to a newline or JSON allowlist of dealership URLs")
    parser.add_argument(
        "--output-dir",
        default="output/contact-discovery-canary",
        help="Directory for screenshots, traces, transcripts, and the summary report",
    )
    parser.add_argument("--no-trace", action="store_true", help="Disable Playwright trace capture")
    parser.add_argument("--force", action="store_true", help="Ignore per-domain cooldown and rerun immediately")
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()
    summary = asyncio.run(
        run_contact_discovery_canary(
            allowlist_path=args.allowlist,
            output_dir=args.output_dir,
            capture_trace=not args.no_trace,
            force=args.force,
        )
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
