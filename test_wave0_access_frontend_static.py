from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent


def _read(relative_path: str) -> str:
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


def test_operator_only_console_paths_are_checked_before_buyer_access():
    middleware = _read("apps/web/src/proxy.ts")

    for path in ("/app/dealers", "/app/operators", "/app/voice"):
        assert f'"{path}"' in middleware
        assert "pathname === path || pathname.startsWith(`${path}/`)" in middleware

    operator_guard = middleware.index("if (requiresOperatorSession(pathname))")
    general_session_guard = middleware.index("if ((await isValidBuyerSession(buyerToken)) || hasOperatorSession)")
    assert operator_guard < general_session_guard
    assert "new URL(OPERATOR_ACCESS_PATH" in middleware
    assert 'return NextResponse.json({ detail: "Unauthorized" }, { status: 401 });' in middleware


def test_approval_center_has_real_route_and_sidebar_entries():
    page = _read("apps/web/src/app/app/approvals/page.tsx")
    sidebar = _read("apps/web/src/components/WorkspaceSidebar.tsx")
    drawer = _read("apps/web/src/components/ZenGuideDrawer.tsx")

    assert 'fetchApiJson<ApprovalRecord[]>("/api/approvals?include_resolved=true")' in page
    assert "approvalsLoadFailed" in page
    assert "Your approvals could not be loaded." in page
    assert "Pending approvals" in page
    assert "Resolved approvals" in page
    assert "<ApprovalCard" in page
    assert sidebar.count('href: "/app/approvals"') >= 2
    assert "/app#approval-center" not in sidebar
    assert "/app#approval-queue" not in sidebar
    assert 'href="/app/approvals"' in drawer


def test_resolved_approval_cards_do_not_offer_decision_buttons():
    card = _read("apps/web/src/components/ApprovalCard.tsx")

    assert "const effectiveStatus = resolvedStatus ?? approval.status" in card
    assert 'const isPendingApproval = effectiveStatus === "pending"' in card
    assert "{isPendingApproval ? (" in card
    assert "approvalStatusLabel(effectiveStatus)" in card
    assert "router.refresh()" in card
