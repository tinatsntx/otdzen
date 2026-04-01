from __future__ import annotations

from typing import Any

from tools.contact_discovery_canary import run_contact_discovery_canary


async def run_contact_discovery_canary_job(
    *,
    allowlist_path: str,
    output_dir: str = "output/contact-discovery-canary",
    capture_trace: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    return await run_contact_discovery_canary(
        allowlist_path=allowlist_path,
        output_dir=output_dir,
        capture_trace=capture_trace,
        force=force,
    )
