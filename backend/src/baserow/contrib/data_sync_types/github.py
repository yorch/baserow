import re
from typing import Dict, List, Optional

import requests
from requests.exceptions import RequestException

from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.registries import (
    DataSyncProperty,
    DataSyncType,
)
from baserow.contrib.database.fields.rich_text_utils import (
    escape_user_file_references,
)
from baserow.core.utils import ChildProgressBuilder

from .models import GitHubIssuesDataSync
from .properties import (
    DateTimeSyncProperty,
    RichLongTextSyncProperty,
    TextSyncProperty,
    UniquePrimaryNumberSyncProperty,
    URLSyncProperty,
    get_nested,
    join_names,
    parse_iso_datetime,
    to_decimal,
)

GITHUB_API_BASE_URL = "https://api.github.com"
GITHUB_PAGE_SIZE = 50
GITHUB_REQUEST_TIMEOUT = 20


class GitHubIDProperty(UniquePrimaryNumberSyncProperty):
    pass


class GitHubTextProperty(TextSyncProperty):
    pass


class GitHubBodyProperty(RichLongTextSyncProperty):
    pass


class GitHubDateTimeProperty(DateTimeSyncProperty):
    pass


class GitHubURLProperty(URLSyncProperty):
    pass


class GitHubIssuesDataSyncType(DataSyncType):
    type = "github_issues"
    model_class = GitHubIssuesDataSync
    allowed_fields = [
        "github_issues_owner",
        "github_issues_repo",
        "github_issues_api_token",
    ]
    request_serializer_field_names = [
        "github_issues_owner",
        "github_issues_repo",
        "github_issues_api_token",
    ]
    # The token is write-only, so it's not included in the response.
    serializer_field_names = ["github_issues_owner", "github_issues_repo"]
    sensitive_fields = ["github_issues_api_token"]
    secret_field_dependencies = {
        "github_issues_api_token": ["github_issues_owner", "github_issues_repo"]
    }
    extending_sync_requires_secrets = True

    def get_properties(self, instance) -> List[DataSyncProperty]:
        return [
            GitHubIDProperty("id", "GitHub Issue ID"),
            GitHubTextProperty("title", "Title"),
            GitHubBodyProperty("body", "Body"),
            GitHubTextProperty("user", "User"),
            GitHubTextProperty("assignee", "Assignee"),
            GitHubTextProperty("assignees", "Assignees"),
            GitHubTextProperty("labels", "Labels"),
            GitHubTextProperty("state", "State"),
            GitHubDateTimeProperty("created_at", "Created At"),
            GitHubDateTimeProperty("updated_at", "Updated At"),
            GitHubDateTimeProperty("closed_at", "Closed At"),
            GitHubTextProperty("closed_by", "Closed By"),
            GitHubTextProperty("milestone", "Milestone"),
            GitHubURLProperty("url", "URL to Issue"),
        ]

    @staticmethod
    def _get_total_pages(response) -> int:
        link_header = response.headers.get("Link") or ""
        match = re.search(r'<[^>]*[?&]page=(\d+)[^>]*>;\s*rel="last"', link_header)
        return int(match.group(1)) if match else 1

    def _fetch_page(self, instance, page: int):
        url = (
            f"{GITHUB_API_BASE_URL}/repos/{instance.github_issues_owner}/"
            f"{instance.github_issues_repo}/issues"
        )
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {instance.github_issues_api_token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        params = {"page": page, "per_page": GITHUB_PAGE_SIZE, "state": "all"}
        try:
            response = requests.get(
                url, headers=headers, params=params, timeout=GITHUB_REQUEST_TIMEOUT
            )
        except RequestException as e:
            raise SyncError(f"Error fetching GitHub Issues: {e}")

        if not response.ok:
            try:
                message = response.json().get("message")
            except (ValueError, AttributeError):
                message = None
            if message:
                raise SyncError(message)
            raise SyncError("The request to GitHub did not return an OK response.")
        return response

    def get_all_rows(
        self,
        instance,
        progress_builder: Optional[ChildProgressBuilder] = None,
    ) -> List[Dict]:
        rows = []
        page = 1
        progress = None

        while True:
            response = self._fetch_page(instance, page)
            if progress is None:
                total_pages = self._get_total_pages(response)
                progress = ChildProgressBuilder.build(
                    progress_builder, child_total=total_pages
                )
            try:
                issues = response.json()
            except ValueError:
                raise SyncError("The request to GitHub did not return an OK response.")
            if not isinstance(issues, list) or len(issues) == 0:
                break

            for issue in issues:
                # The issues endpoint also returns pull requests. These are not
                # issues, so they're left out.
                if "pull_request" in issue:
                    continue
                rows.append(self._issue_to_row(instance, issue))

            progress.increment(by=1)
            page += 1

        return rows

    @staticmethod
    def _issue_to_row(instance, issue: dict) -> dict:
        number = issue.get("number")
        return {
            "id": to_decimal(number),
            "title": issue.get("title") or "",
            "body": escape_user_file_references(issue.get("body") or ""),
            "user": get_nested(issue, "user", "login", default=""),
            "assignee": get_nested(issue, "assignee", "login", default=""),
            "assignees": join_names(issue.get("assignees"), "login"),
            "labels": join_names(issue.get("labels"), "name"),
            "state": issue.get("state") or "",
            "created_at": parse_iso_datetime(issue.get("created_at")),
            "updated_at": parse_iso_datetime(issue.get("updated_at")),
            "closed_at": parse_iso_datetime(issue.get("closed_at")),
            "closed_by": get_nested(issue, "closed_by", "login", default=""),
            "milestone": get_nested(issue, "milestone", "title", default=""),
            "url": f"https://github.com/{instance.github_issues_owner}/"
            f"{instance.github_issues_repo}/issues/{number}",
        }
