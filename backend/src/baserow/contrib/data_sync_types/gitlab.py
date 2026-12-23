from typing import Dict, List, Optional

from requests.exceptions import RequestException

from advocate.exceptions import UnacceptableAddressException
from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.registries import (
    DataSyncProperty,
    DataSyncType,
)
from baserow.contrib.database.data_sync.utils import get_data_sync_request_function
from baserow.contrib.database.fields.rich_text_utils import (
    escape_user_file_references,
)
from baserow.core.utils import ChildProgressBuilder

from .models import GitLabIssuesDataSync
from .properties import (
    DateTimeSyncProperty,
    NumberSyncProperty,
    RichLongTextSyncProperty,
    TextSyncProperty,
    UniquePrimaryNumberSyncProperty,
    URLSyncProperty,
    get_nested,
    join_names,
    parse_iso_datetime,
    to_decimal,
)

GITLAB_PAGE_SIZE = 50
GITLAB_REQUEST_TIMEOUT = 20
GITLAB_BLOCKED_URL_ERROR = (
    "The provided GitLab URL is not allowed because it points to a private address "
    "or non-standard port."
)


class GitLabIssuesDataSyncType(DataSyncType):
    type = "gitlab_issues"
    model_class = GitLabIssuesDataSync
    allowed_fields = ["gitlab_url", "gitlab_project_id", "gitlab_access_token"]
    request_serializer_field_names = [
        "gitlab_url",
        "gitlab_project_id",
        "gitlab_access_token",
    ]
    serializer_field_names = ["gitlab_url", "gitlab_project_id"]
    sensitive_fields = ["gitlab_access_token"]
    secret_field_dependencies = {
        "gitlab_access_token": ["gitlab_url", "gitlab_project_id"]
    }
    extending_sync_requires_secrets = True

    def get_properties(self, instance) -> List[DataSyncProperty]:
        return [
            UniquePrimaryNumberSyncProperty("id", "Internal unique ID"),
            NumberSyncProperty("iid", "Issue ID"),
            NumberSyncProperty("project_id", "Project ID"),
            TextSyncProperty("title", "Title"),
            RichLongTextSyncProperty("description", "Description"),
            TextSyncProperty("state", "State"),
            DateTimeSyncProperty("created_at", "Created At"),
            DateTimeSyncProperty("updated_at", "Updated At"),
            DateTimeSyncProperty("closed_at", "Closed At"),
            TextSyncProperty("closed_by", "Closed By"),
            TextSyncProperty("labels", "Labels"),
            TextSyncProperty("assignees", "Assignees"),
            TextSyncProperty("author", "Author"),
            NumberSyncProperty("upvotes", "Upvotes"),
            NumberSyncProperty("downvotes", "Downvotes"),
            DateTimeSyncProperty("due_date", "Due date"),
            TextSyncProperty("milestone", "Milestone"),
            URLSyncProperty("url", "URL to Issue"),
        ]

    def _fetch_page(self, instance, page: int):
        base_url = instance.gitlab_url.rstrip("/")
        url = f"{base_url}/api/v4/projects/{instance.gitlab_project_id}/issues"
        headers = {"PRIVATE-TOKEN": instance.gitlab_access_token}
        params = {"page": page, "per_page": GITLAB_PAGE_SIZE, "state": "all"}
        try:
            response = get_data_sync_request_function()(
                "GET",
                url,
                headers=headers,
                params=params,
                timeout=GITLAB_REQUEST_TIMEOUT,
            )
        except UnacceptableAddressException:
            raise SyncError(GITLAB_BLOCKED_URL_ERROR)
        except (RequestException, ConnectionError) as e:
            raise SyncError(f"Error fetching GitLab Issues: {e}")

        if not response.ok:
            try:
                message = response.json().get("message")
            except (ValueError, AttributeError):
                message = None
            if message and isinstance(message, str):
                raise SyncError(message)
            raise SyncError("The request to GitLab did not return an OK response.")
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
                try:
                    total_pages = int(response.headers.get("X-TOTAL-PAGES", 1))
                except ValueError:
                    total_pages = 1
                progress = ChildProgressBuilder.build(
                    progress_builder, child_total=max(total_pages, 1)
                )
            try:
                issues = response.json()
            except ValueError:
                raise SyncError("The request to GitLab did not return an OK response.")
            if not isinstance(issues, list) or len(issues) == 0:
                break

            rows.extend(self._issue_to_row(issue) for issue in issues)
            progress.increment(by=1)
            page += 1

        return rows

    @staticmethod
    def _issue_to_row(issue: dict) -> dict:
        return {
            "id": to_decimal(issue.get("id")),
            "iid": to_decimal(issue.get("iid")),
            "project_id": to_decimal(issue.get("project_id")),
            "title": issue.get("title") or "",
            "description": escape_user_file_references(issue.get("description") or ""),
            "state": issue.get("state") or "",
            "created_at": parse_iso_datetime(issue.get("created_at")),
            "updated_at": parse_iso_datetime(issue.get("updated_at")),
            "closed_at": parse_iso_datetime(issue.get("closed_at")),
            "closed_by": get_nested(issue, "closed_by", "name", default=""),
            "labels": join_names(issue.get("labels")),
            "assignees": join_names(issue.get("assignees"), "name"),
            "author": get_nested(issue, "author", "name", default=""),
            "upvotes": to_decimal(issue.get("upvotes")),
            "downvotes": to_decimal(issue.get("downvotes")),
            "due_date": parse_iso_datetime(issue.get("due_date")),
            "milestone": get_nested(issue, "milestone", "title", default=""),
            "url": issue.get("web_url") or "",
        }
