from pathlib import Path
import re


REPO_ROOT = Path(__file__).resolve().parent


def test_buyer_dashboard_has_no_fabricated_trend_or_decorative_filters():
    dashboard = (REPO_ROOT / "apps/web/src/app/app/page.tsx").read_text(encoding="utf-8")

    assert "otdzenTrendFill" not in dashboard
    assert "<polyline" not in dashboard
    assert 'filters={["Active request", "Clean OTD", "Approvals"]}' not in dashboard


def test_authenticated_top_bar_has_no_decorative_search_control():
    app_shell = (REPO_ROOT / "packages/ui/src/components/app-shell.tsx").read_text(encoding="utf-8")

    assert 'type="search"' not in app_shell
    assert 'placeholder="Search"' not in app_shell


def test_request_intake_uses_inline_errors_instead_of_browser_alerts():
    intake = (REPO_ROOT / "apps/web/src/app/app/requests/new/page.tsx").read_text(encoding="utf-8")

    assert "alert(" not in intake
    assert "RequestFormErrors" in intake
    assert "setFormErrors(nextErrors)" in intake
    assert 'role="alert"' in intake
    assert "text-amber-200" not in intake


def test_request_workspace_danger_states_use_readable_text_colors():
    request_page = (REPO_ROOT / "apps/web/src/app/app/requests/[id]/page.tsx").read_text(encoding="utf-8")

    assert "text-rose-100" not in request_page
    assert "text-amber-100" not in request_page
    assert re.search(r"bg-sky-[^\"\s]+[^\"\n]*text-sky-(?:100|200)", request_page) is None
    assert re.search(r"bg-emerald-[^\"\s]+[^\"\n]*text-emerald-(?:100|200)", request_page) is None
    assert re.search(r"bg-fuchsia-[^\"\s]+[^\"\n]*text-fuchsia-(?:100|200)", request_page) is None
    assert re.search(r"bg-indigo-[^\"\s]+[^\"\n]*text-indigo-(?:100|200)", request_page) is None
    assert "bg-rose-50" in request_page
    assert "text-rose-800" in request_page
