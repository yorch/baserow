import math
from typing import Dict, List, Optional

from atlassian import Jira
from requests.exceptions import HTTPError, RequestException

from advocate.exceptions import UnacceptableAddressException
from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.registries import (
    DataSyncProperty,
    DataSyncType,
)
from baserow.contrib.database.data_sync.utils import get_data_sync_session
from baserow.contrib.database.fields.rich_text_utils import (
    escape_user_file_references,
)
from baserow.core.utils import ChildProgressBuilder

from .constants import JIRA_ISSUES_DATA_SYNC_PERSONAL_ACCESS_TOKEN
from .models import JiraIssuesDataSync
from .properties import (
    DateTimeSyncProperty,
    RichLongTextSyncProperty,
    TextSyncProperty,
    UniquePrimaryTextSyncProperty,
    URLSyncProperty,
    get_nested,
    join_names,
    parse_iso_datetime,
)

JIRA_PAGE_SIZE = 100
JIRA_REQUEST_TIMEOUT = 10
JIRA_BLOCKED_URL_ERROR = (
    "The provided Jira URL is not allowed because it points to a private address or "
    "non-standard port."
)


class JiraIssueProperty(TextSyncProperty):
    """
    A property that is filled from a Jira issue field. The `jira_field` is the name
    of the field that must be requested from Jira.
    """

    def __init__(self, key, name, jira_field=None, initially_selected=True):
        super().__init__(key, name, initially_selected=initially_selected)
        self.jira_field = jira_field


class JiraIDProperty(UniquePrimaryTextSyncProperty):
    jira_field = None


class JiraDescriptionProperty(RichLongTextSyncProperty):
    jira_field = "description"


class JiraDateTimeProperty(DateTimeSyncProperty):
    def __init__(self, key, name, jira_field):
        super().__init__(key, name)
        self.jira_field = jira_field


class JiraURLProperty(URLSyncProperty):
    jira_field = None


def _wiki_markup_to_markdown(value) -> str:
    if not isinstance(value, str) or not value:
        return ""
    import jira2markdown

    try:
        return jira2markdown.convert(value)
    except Exception:  # noqa: BLE001 - never fail a sync because of a markup oddity.
        return value


class JiraIssuesDataSyncType(DataSyncType):
    type = "jira_issues"
    model_class = JiraIssuesDataSync
    allowed_fields = [
        "jira_url",
        "jira_project_key",
        "jira_authentication",
        "jira_username",
        "jira_api_token",
    ]
    request_serializer_field_names = [
        "jira_url",
        "jira_project_key",
        "jira_authentication",
        "jira_username",
        "jira_api_token",
    ]
    serializer_field_names = [
        "jira_url",
        "jira_project_key",
        "jira_authentication",
        "jira_username",
    ]
    sensitive_fields = ["jira_api_token"]
    secret_field_dependencies = {
        "jira_api_token": [
            "jira_url",
            "jira_project_key",
            "jira_authentication",
            "jira_username",
        ]
    }
    extending_sync_requires_secrets = True

    def get_properties(self, instance) -> List[DataSyncProperty]:
        return [
            JiraIDProperty("jira_id", "Jira Issue ID"),
            JiraIssueProperty("summary", "Summary", "summary"),
            JiraDescriptionProperty("description", "Description"),
            JiraIssueProperty("assignee", "Assignee", "assignee"),
            JiraIssueProperty("reporter", "Reporter", "reporter"),
            JiraIssueProperty("labels", "Labels", "labels"),
            JiraDateTimeProperty("created", "Created Date", "created"),
            JiraDateTimeProperty("updated", "Updated Date", "updated"),
            JiraDateTimeProperty("resolved", "Resolved Date", "resolutiondate"),
            JiraDateTimeProperty("due", "Due Date", "duedate"),
            JiraIssueProperty("status", "State", "status"),
            JiraIssueProperty("project", "Project", "project"),
            JiraURLProperty("url", "Issue URL"),
        ]

    def _build_client(self, instance, cloud: bool) -> Jira:
        kwargs = {
            "url": instance.jira_url.rstrip("/"),
            "timeout": JIRA_REQUEST_TIMEOUT,
            "session": get_data_sync_session(),
            "cloud": cloud,
        }
        if instance.jira_authentication == JIRA_ISSUES_DATA_SYNC_PERSONAL_ACCESS_TOKEN:
            kwargs["token"] = instance.jira_api_token
        else:
            kwargs["username"] = instance.jira_username
            kwargs["password"] = instance.jira_api_token
        return Jira(**kwargs)

    def _is_cloud(self, instance) -> bool:
        """
        Detects whether the instance is Jira Cloud or Server/Data Center. Errors are
        ignored, in which case Server is assumed.
        """

        try:
            server_info = self._build_client(instance, cloud=False).get_server_info()
        except UnacceptableAddressException:
            raise
        except Exception:  # noqa: BLE001
            return False

        if not isinstance(server_info, dict):
            return False
        deployment_type = server_info.get("deploymentType")
        if deployment_type == "Cloud":
            return True
        if deployment_type == "Server":
            return False
        try:
            return int(server_info["versionNumbers"][0]) >= 1000
        except (KeyError, IndexError, TypeError, ValueError):
            return False

    @staticmethod
    def _get_jql(instance) -> str:
        if instance.jira_project_key:
            return f"project={instance.jira_project_key} ORDER BY created DESC"
        return "created IS NOT EMPTY ORDER BY created DESC"

    def _get_requested_fields(self, instance) -> List[str]:
        fields = []
        for prop in self.get_properties(instance):
            jira_field = getattr(prop, "jira_field", None)
            if jira_field and jira_field not in fields:
                fields.append(jira_field)
        return fields

    def get_all_rows(
        self,
        instance,
        progress_builder: Optional[ChildProgressBuilder] = None,
    ) -> List[Dict]:
        # 10 units in total, 9 of them are for fetching the pages.
        progress = ChildProgressBuilder.build(progress_builder, child_total=10)

        try:
            issues = self._fetch_issues(instance, progress)
        except UnacceptableAddressException:
            raise SyncError(JIRA_BLOCKED_URL_ERROR)
        except HTTPError as e:
            raise SyncError(self._get_http_error_message(e))
        except (RequestException, ConnectionError) as e:
            raise SyncError(f"Error connecting to Jira: {e}")

        rows = [self._issue_to_row(instance, issue) for issue in issues]
        progress.set_progress(10)
        return rows

    @staticmethod
    def _get_http_error_message(error: HTTPError) -> str:
        response = getattr(error, "response", None)
        if response is not None:
            try:
                messages = response.json().get("errorMessages")
                if messages:
                    return str(messages[0])
            except (ValueError, AttributeError):
                pass
        return str(error)

    def _fetch_issues(self, instance, progress) -> List[dict]:
        is_cloud = self._is_cloud(instance)
        client = self._build_client(instance, cloud=is_cloud)
        jql = self._get_jql(instance)
        fields = self._get_requested_fields(instance)

        fetch_progress = None
        issues: List[dict] = []
        total = None
        first_page = True

        if is_cloud:
            try:
                count = client.approximate_issue_count(jql)
                total = int(count["count"])
            except Exception:  # noqa: BLE001 - the total is only used for progress.
                total = None
            page_count = max(math.ceil(total / JIRA_PAGE_SIZE), 1) if total else 1
            fetch_progress = ChildProgressBuilder.build(
                progress.create_child_builder(represents_progress=9),
                child_total=page_count,
            )
            next_page_token = None
            while True:
                page = client.enhanced_jql(
                    jql,
                    fields=fields,
                    nextPageToken=next_page_token,
                    limit=JIRA_PAGE_SIZE,
                )
                page_issues = self._get_page_issues(page)
                if first_page and not page_issues:
                    raise SyncError(
                        "No issues found. This is usually because the authentication "
                        "details are wrong."
                    )
                first_page = False
                issues.extend(page_issues)
                fetch_progress.increment(by=1)
                next_page_token = page.get("nextPageToken")
                if not next_page_token or not page_issues or page.get("isLast"):
                    break
        else:
            start = 0
            while True:
                page = client.jql(jql, fields=fields, start=start, limit=JIRA_PAGE_SIZE)
                page_issues = self._get_page_issues(page)
                if first_page and not page_issues:
                    raise SyncError(
                        "No issues found. This is usually because the authentication "
                        "details are wrong."
                    )
                first_page = False
                issues.extend(page_issues)
                total = page.get("total", total)
                if fetch_progress is None:
                    fetch_progress = ChildProgressBuilder.build(
                        progress.create_child_builder(represents_progress=9),
                        child_total=max(math.ceil((total or 0) / JIRA_PAGE_SIZE), 1),
                    )
                fetch_progress.increment(by=1)
                # The server can cap the page size below the requested one.
                page_size = page.get("maxResults") or len(page_issues) or 1
                start += min(page_size, len(page_issues)) or page_size
                if not page_issues or total is None or start >= total:
                    break

        return issues

    @staticmethod
    def _get_page_issues(page) -> List[dict]:
        if not isinstance(page, dict) or not isinstance(page.get("issues"), list):
            raise SyncError("The request to Jira did not return a valid response.")
        return page["issues"]

    @staticmethod
    def _issue_to_row(instance, issue: dict) -> dict:
        issue_id = issue.get("id")
        issue_key = issue.get("key")
        if not issue_id or not issue_key:
            raise SyncError(
                "The `id` and `key` are not found in the issue. This is likely the "
                "result of an invalid response from Jira."
            )
        fields = issue.get("fields") or {}

        return {
            "jira_id": str(issue_id),
            "summary": fields.get("summary") or "",
            "description": escape_user_file_references(
                _wiki_markup_to_markdown(fields.get("description"))
            ),
            "assignee": get_nested(fields, "assignee", "displayName", default=""),
            "reporter": get_nested(fields, "reporter", "displayName", default=""),
            "labels": join_names(fields.get("labels")),
            "created": parse_iso_datetime(fields.get("created")),
            "updated": parse_iso_datetime(fields.get("updated")),
            "resolved": parse_iso_datetime(fields.get("resolutiondate")),
            "due": parse_iso_datetime(fields.get("duedate")),
            "status": get_nested(fields, "status", "name", default=""),
            "project": get_nested(fields, "project", "name", default=""),
            "url": f"{instance.jira_url.rstrip('/')}/browse/{issue_key}",
        }
