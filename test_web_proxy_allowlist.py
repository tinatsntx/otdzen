"""Every browser-reachable ``/api/`` path literal in ``apps/web/src`` must resolve.

The Next catch-all proxy (``app/api/[...path]/route.ts``) 404s any path that is
not in its method-scoped allowlists. Dedicated route handlers under
``app/api/**/route.ts`` shadow the catch-all for their own paths. This test
scans the frontend source for ``fetch(...)``/``getApiUrl(...)``/``href``/
``action`` literals that traverse the proxy and asserts each one matches an
allowlist pattern or a dedicated route. Dynamic ``${...}`` segments are treated
as wildcards.
"""

from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent
WEB_SRC = REPO_ROOT / "apps" / "web" / "src"
PROXY_ROUTE = WEB_SRC / "app" / "api" / "[...path]" / "route.ts"

METHODS = ("GET", "POST", "PATCH", "DELETE")

CALL_RE = re.compile(
    r"(fetch|getApiUrl|getPublicApiUrl|fetchApiJson)"
    r"\s*\(\s*(?:`([^`]*)`|\"([^\"]*)\"|'([^']*)')"
)
ATTR_RE = re.compile(
    r"(href|action)\s*=\s*\{?\s*(?:`([^`]*)`|\"([^\"]*)\"|'([^']*)')"
)
ASSIGN_RE = re.compile(
    r"(?:const|let)\s+\w+\s*=\s*(?:`([^`]*(?:/api/)[^`]*)`|"
    r"\"([^\"]*(?:/api/)[^\"]*)\"|'([^']*(?:/api/)[^']*)')"
)
METHOD_RE = re.compile(r'method:\s*"(\w+)"')
EXPORT_RE = re.compile(r"export\s+(?:async\s+)?function\s+(\w+)")


def _proxy_allowlists() -> dict[str, list[list[str]]]:
    """Parse the allowlist regexes into per-method lists of segment patterns."""
    route_source = PROXY_ROUTE.read_text(encoding="utf-8")
    allowlists: dict[str, list[list[str]]] = {}
    for method in METHODS:
        match = re.search(
            r"ALLOWED_" + method + r"_PROXY_PATHS = \[(.*?)\];",
            route_source,
            re.S,
        )
        assert match, f"ALLOWED_{method}_PROXY_PATHS is missing from the proxy route"
        allowlists[method] = [
            _split_pattern_segments(raw)
            for raw in re.findall(r"/\^(.*?)\$/", match.group(1))
        ]
    return allowlists


def _split_pattern_segments(raw: str) -> list[str]:
    """Split a JS path regex on ``/`` and ``\\/`` separators outside ``[...]``."""
    segments: list[str] = []
    current: list[str] = []
    in_class = False
    index = 0
    while index < len(raw):
        char = raw[index]
        if char == "\\" and index + 1 < len(raw):
            if raw[index + 1] == "/" and not in_class:
                segments.append("".join(current))
                current = []
            else:
                current.append(raw[index : index + 2])
            index += 2
            continue
        if char == "[":
            in_class = True
        elif char == "]":
            in_class = False
        if char == "/" and not in_class:
            segments.append("".join(current))
            current = []
        else:
            current.append(char)
        index += 1
    segments.append("".join(current))
    return segments


def _dedicated_routes() -> list[tuple[list[str], set[str]]]:
    """Collect app/api/**/route.ts handlers as (segment template, methods)."""
    routes: list[tuple[list[str], set[str]]] = []
    api_root = WEB_SRC / "app" / "api"
    for route_file in sorted(api_root.rglob("route.ts")):
        relative = route_file.relative_to(api_root)
        segments = [part for part in relative.parts[:-1] if part != "[...path]"]
        if len(segments) != len(relative.parts) - 1:
            continue
        methods = {
            name.upper()
            for name in EXPORT_RE.findall(route_file.read_text(encoding="utf-8"))
            if name.upper() in METHODS
        }
        routes.append((segments, methods))
    return routes


def _call_segments(literal: str) -> list[str] | None:
    path = literal.split("?", 1)[0].split("#", 1)[0]
    if not path.startswith("/api/"):
        return None
    path = path[len("/api/"):]
    return path.split("/") if path else []


def _pattern_segment_matches(pattern_segment: str, call_segment: str) -> bool:
    if "${" in call_segment:
        return True
    if pattern_segment == r"\d+":
        return call_segment.isdigit()
    if pattern_segment == "[^/]+":
        return True
    literal = pattern_segment.replace("\\/", "/").replace("\\.", ".")
    return literal == call_segment


def _path_matches(segments: list[str], template: list[str]) -> bool:
    if len(segments) != len(template):
        return False
    return all(
        _pattern_segment_matches(pattern_segment, call_segment)
        for pattern_segment, call_segment in zip(template, segments)
    )


def _dedicated_route_covers(
    segments: list[str],
    dedicated: list[tuple[list[str], set[str]]],
) -> bool:
    for route_segments, _methods in dedicated:
        if len(route_segments) != len(segments):
            continue
        if all(
            (route_seg.startswith("[") and route_seg.endswith("]"))
            or route_seg == call_seg
            or "${" in call_seg
            for route_seg, call_seg in zip(route_segments, segments)
        ):
            return True
    return False


def _allowlist_covers(
    segments: list[str],
    methods: set[str],
    allowlists: dict[str, list[list[str]]],
) -> bool:
    candidate_methods = methods or {"GET"}
    for method in candidate_methods:
        for pattern in allowlists.get(method, []):
            if _path_matches(segments, pattern):
                return True
    return False


def _collect_browser_api_literals() -> list[tuple[str, int, str, set[str]]]:
    findings: list[tuple[str, int, str, set[str]]] = []
    for source_file in sorted(WEB_SRC.rglob("*")):
        if source_file.suffix not in {".ts", ".tsx"}:
            continue
        relative = source_file.relative_to(WEB_SRC).as_posix()
        if relative.startswith("app/api/"):
            continue
        text = source_file.read_text(encoding="utf-8")
        is_client = '"use client"' in text[:300] or "'use client'" in text[:300]

        for match in CALL_RE.finditer(text):
            fn = match.group(1)
            literal = next(g for g in match.groups()[1:] if g is not None)
            if fn in {"getPublicApiUrl", "fetchApiJson"}:
                continue
            if fn == "getApiUrl" and not is_client:
                continue
            line = text[: match.start()].count("\n") + 1
            window = text[match.end(): match.end() + 400]
            methods = set(METHOD_RE.findall(window))
            findings.append((relative, line, literal, methods))

        for match in ASSIGN_RE.finditer(text):
            literal = next(g for g in match.groups() if g is not None)
            line = text[: match.start()].count("\n") + 1
            window = text[match.end(): match.end() + 500]
            methods = set(METHOD_RE.findall(window))
            findings.append((relative, line, literal, methods))

        for match in ATTR_RE.finditer(text):
            literal = next(g for g in match.groups()[1:] if g is not None)
            line = text[: match.start()].count("\n") + 1
            methods = {"POST"} if match.group(1) == "action" else {"GET"}
            findings.append((relative, line, literal, methods))

    return findings


def test_every_browser_api_path_is_allowlisted_or_dedicated() -> None:
    allowlists = _proxy_allowlists()
    dedicated = _dedicated_routes()
    failures: list[str] = []

    for relative, line, literal, methods in _collect_browser_api_literals():
        segments = _call_segments(literal)
        if segments is None:
            continue
        if _dedicated_route_covers(segments, dedicated):
            continue
        if not _allowlist_covers(segments, methods, allowlists):
            failures.append(
                f"{relative}:{line} `{literal}` has no proxy allowlist entry "
                f"or dedicated route handler"
            )

    assert not failures, "Browser-visible /api/ calls that cannot resolve:\n" + "\n".join(
        failures
    )


def test_pilot_panel_paths_are_allowlisted() -> None:
    allowlists = _proxy_allowlists()

    get_paths = ["/".join(pattern) for pattern in allowlists["GET"]]
    post_paths = ["/".join(pattern) for pattern in allowlists["POST"]]

    for pattern in (
        r"pilot/requests/\d+",
        r"pilot/engagements/\d+",
        r"pilot/engagements/\d+/report",
        r"pilot/engagements/\d+/report\.pdf",
    ):
        assert pattern in get_paths, f"missing GET allowlist pattern: {pattern}"
    for pattern in (
        r"pilot/requests/\d+/eligibility",
        r"pilot/requests/\d+/accept",
        r"pilot/engagements/\d+/cancel",
    ):
        assert pattern in post_paths, f"missing POST allowlist pattern: {pattern}"
