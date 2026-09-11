"""Buyer-facing error surfaces and copy guardrails.

Every route group must declare an error boundary, a loading state, and a
not-found state so a failed fetch never renders as a silent empty page. Raw
``{JSON.stringify(`` dumps and operator jargon are banned from buyer-facing
UI source.
"""

from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent
WEB_SRC = REPO_ROOT / "apps" / "web" / "src"
APP_DIR = WEB_SRC / "app"

# Jargon that is acceptable for operators but must never ship in buyer-facing
# copy under app/ pages or shared components.
BANNED_BUYER_STRINGS = (
    "Stub email state",
    "Technical payload",
    "no-op execution",
    "noop rehearsal",
)

# Buyer-facing subtrees. Operator-only surfaces under app/app/admin/ and the
# operators/voice consoles may use technical vocabulary.
BUYER_FACING_GLOBS = (
    APP_DIR,
    WEB_SRC / "components",
)


def _iter_source_files():
    for root in BUYER_FACING_GLOBS:
        for path in sorted(root.rglob("*")):
            if path.suffix not in {".ts", ".tsx"}:
                continue
            relative = path.relative_to(WEB_SRC).as_posix()
            if relative.startswith("app/api/"):
                continue
            yield path, relative


def test_route_groups_declare_error_loading_and_not_found_boundaries() -> None:
    for group in (APP_DIR, APP_DIR / "app"):
        for filename in ("error.tsx", "not-found.tsx"):
            path = group / filename
            assert path.exists(), f"missing boundary file: {path.relative_to(REPO_ROOT)}"
    assert (APP_DIR / "app" / "loading.tsx").exists(), "missing app/loading.tsx"


def test_no_raw_json_dumps_in_buyer_facing_pages() -> None:
    failures: list[str] = []
    for path, relative in _iter_source_files():
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\{JSON\.stringify\(", text):
            line = text[: match.start()].count("\n") + 1
            failures.append(f"{relative}:{line} renders a raw JSON.stringify dump")
    assert not failures, "Raw JSON dumps in buyer-facing UI:\n" + "\n".join(failures)


def test_banned_buyer_jargon_is_absent() -> None:
    failures: list[str] = []
    for path, relative in _iter_source_files():
        if relative.startswith("app/app/admin/") or relative in {
            "components/OperatorAutomationConsole.tsx",
            "components/OperatorAutopilotQueue.tsx",
        }:
            continue
        text = path.read_text(encoding="utf-8")
        for banned in BANNED_BUYER_STRINGS:
            if banned in text:
                line = text[: text.index(banned)].count("\n") + 1
                failures.append(f"{relative}:{line} contains banned copy: {banned!r}")
    assert not failures, "Banned buyer-facing copy found:\n" + "\n".join(failures)


def test_server_api_strict_variant_exists_and_pages_use_it() -> None:
    server_api = (WEB_SRC / "lib" / "server-api.ts").read_text(encoding="utf-8")
    assert "class ApiRequestError" in server_api
    assert "fetchApiJsonStrict" in server_api

    request_detail = (APP_DIR / "app" / "requests" / "[id]" / "page.tsx").read_text(
        encoding="utf-8"
    )
    assert "fetchApiJsonStrict" in request_detail
    assert "notFound()" in request_detail

    # The primary resource on these list pages must fail into the error
    # boundary rather than rendering a fake empty list.
    for relative in (
        "app/app/requests/page.tsx",
        "app/app/compare/page.tsx",
        "app/app/dealers/page.tsx",
        "app/app/operators/page.tsx",
        "app/app/voice/page.tsx",
        "app/app/pilot/[id]/page.tsx",
    ):
        text = (WEB_SRC / relative).read_text(encoding="utf-8")
        assert "fetchApiJsonStrict" in text, f"{relative} must use the strict fetcher"
