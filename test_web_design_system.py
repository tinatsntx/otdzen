"""Design-system guardrails: tokenized palette, no full-page reloads or
blocking confirms, and a real mobile navigation surface."""

from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent
WEB_SRC = REPO_ROOT / "apps" / "web" / "src"

# 6/8-digit hexes are unambiguous colors. 3/4-digit hexes only count inside
# Tailwind arbitrary values like `bg-[#fff]` — `#3769` in a street address or
# `#abc` in prose must not trip the rule.
RAW_HEX_RE = re.compile(
    r"(?:\[\s*#[0-9a-fA-F]{3,4}\s*\]|#[0-9a-fA-F]{6,8}(?![0-9a-zA-Z]))"
)


def _tsx_files():
    return sorted(WEB_SRC.rglob("*.tsx")) + sorted(WEB_SRC.rglob("*.ts"))


def test_no_raw_hex_literals_in_component_source() -> None:
    failures: list[str] = []
    for path in _tsx_files():
        text = path.read_text(encoding="utf-8")
        for match in RAW_HEX_RE.finditer(text):
            line = text[: match.start()].count("\n") + 1
            if path == WEB_SRC / "app" / "layout.tsx" and match.group(0).lower() == "#0f172a":
                continue
            failures.append(
                f"{path.relative_to(WEB_SRC)}:{line} raw hex {match.group(0)}"
            )
    assert not failures, "Raw hex colors must use globals.css tokens:\n" + "\n".join(failures)


def test_no_full_page_reload_or_blocking_confirm() -> None:
    failures: list[str] = []
    for path in _tsx_files():
        relative = path.relative_to(WEB_SRC)
        text = path.read_text(encoding="utf-8")
        for banned in ("location.reload(", "window.confirm(", "window.alert("):
            if banned in text:
                line = text[: text.index(banned)].count("\n") + 1
                failures.append(f"{relative}:{line} uses banned call {banned}")
    assert not failures, "Banned imperative browser calls:\n" + "\n".join(failures)


def test_globals_css_defines_tokens_used_by_components() -> None:
    css = (WEB_SRC / "app" / "globals.css").read_text(encoding="utf-8")
    used_tokens: set[str] = set()
    for path in _tsx_files():
        used_tokens.update(re.findall(r"var\(--([a-z0-9-]+)\)", path.read_text(encoding="utf-8"), re.I))

    missing = sorted(
        token for token in used_tokens
        if f"--{token}:" not in css
        # Third-party/Next tokens and runtime-injected vars.
        and token not in {"font-inter", "font-geist-sans", "font-geist-mono"}
        and not token.startswith("geist")
    )
    assert not missing, f"Component tokens missing from globals.css: {missing}"


def test_app_shell_has_real_mobile_navigation() -> None:
    shell = (REPO_ROOT / "packages" / "ui" / "src" / "components" / "app-shell.tsx").read_text(
        encoding="utf-8"
    )
    css = (WEB_SRC / "app" / "globals.css").read_text(encoding="utf-8")
    assert "app-sidebar__mobile-menu" in shell
    assert "app-sidebar__mobile-nav" in shell
    assert 'scope === "mobile"' in shell
    assert "max-width: 899px" in css
    assert "app-sidebar__mobile-menu" in css


def test_compare_board_has_mobile_card_layout() -> None:
    board = (WEB_SRC / "components" / "CompareBoard.tsx").read_text(encoding="utf-8")
    assert "lg:hidden" in board
    assert "hidden overflow-x-auto lg:block" in board
