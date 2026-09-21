"""Issue tracker adapters. Never log provider responses, credentials, or report text."""

from dataclasses import dataclass, field
import json
import os
import re
from urllib.parse import urlsplit

import httpx

from packages.db.models import UserReport


class DeliveryUnavailable(Exception):
    pass


class DeliveryFailed(Exception):
    def __init__(self, *, unknown: bool):
        self.unknown = unknown
        super().__init__("User report delivery failed")


@dataclass(frozen=True)
class DeliveryConfig:
    provider: str
    token: str = field(repr=False)
    app_url: str
    team_id: str = ""
    project_id: str = ""
    label_id: str = ""
    repository: str = ""


def delivery_config() -> DeliveryConfig:
    app_url = os.getenv("OTDZEN_APP_URL", "").strip().rstrip("/")
    try:
        url = urlsplit(app_url)
    except ValueError:
        raise DeliveryUnavailable() from None
    if (
        not url.hostname or url.username or url.password or url.query or url.fragment
        or url.path or (url.scheme != "https" and not (
            url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
        ))
    ):
        raise DeliveryUnavailable()

    token = os.getenv("LINEAR_API_KEY", "").strip()
    if token:
        ids = [os.getenv(name, "").strip() for name in (
            "LINEAR_TEAM_ID", "LINEAR_PROJECT_ID", "LINEAR_USER_REPORT_LABEL_ID",
        )]
        if not all(ids):
            raise DeliveryUnavailable()
        return DeliveryConfig("linear", token, app_url, *ids)

    token = os.getenv("GITHUB_USER_REPORT_TOKEN", "").strip()
    repository = os.getenv("GITHUB_USER_REPORT_REPOSITORY", "").strip()
    if not token or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise DeliveryUnavailable()
    return DeliveryConfig("github", token, app_url, repository=repository)


def report_title(report: UserReport) -> str:
    return (" ".join(report.note.split()) or f"User report: {report.route}")[:120]


def report_description(report: UserReport, config: DeliveryConfig) -> str:
    # Indented code prevents user-supplied Markdown/mentions from becoming actions.
    metadata = json.dumps({
        "contractVersion": 1,
        "reportId": report.id,
        "route": report.route,
        "appVersion": report.app_version,
        "platform": report.platform,
        "note": report.note,
    }, ensure_ascii=True, indent=2)
    return (
        "In-app user report\n\nPriority: Medium\n\n"
        + "\n".join("    " + line for line in metadata.splitlines())
        + f"\n\n[View screenshot (OTDZEN sign-in required)]({config.app_url}/api/user-reports/{report.id}/screenshot)\n"
    )


async def create_issue(report: UserReport, config: DeliveryConfig) -> str:
    body = report_description(report, config)
    title = report_title(report)
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        if config.provider == "linear":
            # UUIDs are configured for team DEV, project OTDZEN, label user-report.
            # Priority is deliberately fixed: clients cannot request High/Urgent.
            response = await _post(client, "https://api.linear.app/graphql", {
                "Authorization": config.token,
            }, {
                "query": "mutation UserReport($input: IssueCreateInput!) { issueCreate(input: $input) { success issue { id } } }",
                "variables": {"input": {
                    "id": report.id,
                    "teamId": config.team_id,
                    "projectId": config.project_id,
                    "labelIds": [config.label_id],
                    "priority": 3,
                    "title": title,
                    "description": body,
                }},
            })
            result = _json(response)
            data = result.get("data")
            created = data.get("issueCreate") if isinstance(data, dict) else None
            issue = created.get("issue") if isinstance(created, dict) else None
            issue_id = issue.get("id") if isinstance(issue, dict) else None
            if result.get("errors") or not isinstance(created, dict) or created.get("success") is not True or not isinstance(issue_id, str) or not 1 <= len(issue_id) <= 100:
                raise DeliveryFailed(unknown=True)
        else:
            response = await _post(client, f"https://api.github.com/repos/{config.repository}/issues", {
                "Authorization": f"Bearer {config.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }, {"title": title, "body": body, "labels": ["user-report"]})
            result = _json(response)
            issue_id = result.get("number")
            if response.status_code != 201 or not isinstance(issue_id, int) or issue_id < 1:
                raise DeliveryFailed(unknown=True)
    return str(issue_id)


async def _post(client: httpx.AsyncClient, url: str, headers: dict, payload: dict) -> httpx.Response:
    try:
        response = await client.post(url, headers=headers, json=payload)
    except httpx.RequestError:
        raise DeliveryFailed(unknown=True) from None
    if response.is_error or response.is_redirect:
        # Timeouts/5xx can occur after creation. Never retry an ambiguous write.
        raise DeliveryFailed(unknown=response.status_code >= 500 or response.status_code == 408)
    return response


def _json(response: httpx.Response) -> dict:
    try:
        result = response.json()
        if isinstance(result, dict):
            return result
    except ValueError:
        pass
    raise DeliveryFailed(unknown=True)
