from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Iterable, Iterator, List, Optional, Set, Tuple

from django.contrib.postgres.search import SearchQuery
from django.db.models import F, Func, TextField, Value
from django.db.models.functions import Cast

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.search.handler import SearchHandler
from baserow.contrib.database.table.models import Table
from baserow.core.models import Workspace

from ..models import DataScan, DataScanResult
from .constants import (
    LIST_VALUES_BATCH_SIZE,
    RESULTS_UPSERT_BATCH_SIZE,
    SCAN_TYPE_LIST_OF_VALUES,
    SCAN_TYPE_LIST_TABLE,
    SCAN_TYPE_PATTERN,
)
from .pattern import (
    get_pattern_index_query,
    get_values_index_query,
    pattern_to_regex,
    values_to_regex,
)

# The most row ids that are put in one query.
ROW_IDS_CHUNK_SIZE = 5000


@dataclass
class Matcher:
    """
    What to look for in the cells.

    :param regex: The regular expression, for PostgreSQL, a cell must match.
    :param index_query: A raw tsquery that finds a superset of the matching cells in
        the search index. When it's `None` every cell has to be tested.
    """

    regex: str
    index_query: Optional[str] = None


def chunked(items: List, size: int) -> Iterator[List]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


class DataScanEngine:
    """
    Searches the data of the workspaces for what a scan looks for and stores what
    it finds.

    The search index of a workspace is used to narrow the cells down when the scan
    allows it. The cells that remain are always tested against their real text, as
    the field type renders it for the search, with a regular expression in the
    database. A workspace without a search table is skipped.
    """

    def __init__(self, scan: DataScan, now: datetime):
        self.scan = scan
        self.now = now
        self._pending: Dict[Tuple[int, int, int], DataScanResult] = {}

    # What to look for

    def get_values(self) -> List[str]:
        """
        :return: The values to look for in a scan with values: the list items, or
            the distinct values of the source field.
        """

        scan = self.scan
        if scan.scan_type == SCAN_TYPE_LIST_OF_VALUES:
            return list(
                dict.fromkeys(
                    value
                    for value in scan.list_items.values_list("value", flat=True)
                    if value.strip()
                )
            )

        source_field = scan.source_field
        source_table = scan.source_table
        if source_field is None or source_table is None or source_field.trashed:
            return []
        model = source_table.get_model()
        field = model.get_field_object_by_id(source_field.id)["field"]
        expression = field.get_type().get_search_expression(field, model.objects.all())
        values = (
            model.objects.annotate(_scan_value=Cast(expression, TextField()))
            .values_list("_scan_value", flat=True)
            .distinct()
            .order_by("_scan_value")
        )
        return [value for value in values.iterator() if value and value.strip()]

    def get_matchers(self) -> List[Matcher]:
        scan = self.scan
        if scan.scan_type == SCAN_TYPE_PATTERN:
            if not scan.pattern:
                return []
            return [
                Matcher(
                    pattern_to_regex(scan.pattern, scan.whole_words),
                    get_pattern_index_query(scan.pattern, scan.whole_words),
                )
            ]

        matchers = []
        for values in chunked(self.get_values(), LIST_VALUES_BATCH_SIZE):
            index_query = get_values_index_query(values) if scan.whole_words else None
            matchers.append(
                Matcher(values_to_regex(values, scan.whole_words), index_query)
            )
        return matchers

    # Where to look

    def get_workspaces(self) -> Iterable[Workspace]:
        queryset = Workspace.objects.filter(trashed=False)
        if not self.scan.scan_all_workspaces:
            queryset = queryset.filter(
                id__in=self.scan.workspaces.values_list("id", flat=True)
            )
        return queryset.order_by("id")

    def get_tables(self, workspace: Workspace) -> Iterable[Table]:
        queryset = Table.objects.filter(
            database__workspace=workspace,
            database__trashed=False,
            trashed=False,
        ).select_related("database")
        if (
            self.scan.scan_type == SCAN_TYPE_LIST_TABLE
            and self.scan.source_table_id is not None
        ):
            queryset = queryset.exclude(id=self.scan.source_table_id)
        return queryset.order_by("id")

    # Running

    def run(self) -> None:
        matchers = self.get_matchers()
        if not matchers:
            return

        for workspace in self.get_workspaces():
            if not SearchHandler.workspace_search_table_exists(workspace.id):
                continue
            for table in self.get_tables(workspace):
                self.scan_table(workspace, table, matchers)
        self.flush()

    def scan_table(
        self, workspace: Workspace, table: Table, matchers: List[Matcher]
    ) -> None:
        model = table.get_model()
        fields = {field.id: field for field in model.get_searchable_fields()}
        if not fields:
            return

        search_model = SearchHandler.get_workspace_search_table_model(workspace.id)
        for matcher in matchers:
            candidates: Optional[Dict[int, Set[int]]] = None
            if matcher.index_query is not None:
                candidates = {}
                query = SearchQuery(
                    matcher.index_query,
                    search_type="raw",
                    config=SearchHandler.search_config(),
                )
                found = search_model.objects.filter(
                    field_id__in=list(fields), value=query
                ).values_list("field_id", "row_id")
                for field_id, row_id in found.iterator():
                    candidates.setdefault(field_id, set()).add(row_id)

            for field_id, field in fields.items():
                row_ids = None
                if candidates is not None:
                    if field_id not in candidates:
                        continue
                    row_ids = sorted(candidates[field_id])
                self.scan_field(table, model, field, matcher, row_ids)

    def scan_field(
        self,
        table: Table,
        model,
        field: Field,
        matcher: Matcher,
        row_ids: Optional[List[int]],
    ) -> None:
        expression = field.get_type().get_search_expression(field, model.objects.all())
        regex = "(?i)" + matcher.regex

        def build(queryset):
            return (
                queryset.annotate(_scan_text=Cast(expression, TextField()))
                .annotate(
                    _scan_match=Func(
                        F("_scan_text"),
                        Value(regex),
                        function="substring",
                        output_field=TextField(),
                    )
                )
                .filter(_scan_match__isnull=False)
                .order_by("id")
                .values_list("id", "_scan_match")
            )

        if row_ids is None:
            querysets = [build(model.objects.all())]
        else:
            querysets = [
                build(model.objects.filter(id__in=chunk))
                for chunk in chunked(row_ids, ROW_IDS_CHUNK_SIZE)
            ]

        for queryset in querysets:
            for row_id, matched_value in queryset.iterator():
                self.add_result(table, field, row_id, matched_value)

    # Storing

    def add_result(
        self, table: Table, field: Field, row_id: int, matched_value: str
    ) -> None:
        # Postgres can't store a null character in text.
        matched_value = matched_value.replace("\x00", "")
        self._pending[(table.id, field.id, row_id)] = DataScanResult(
            scan=self.scan,
            table_id=table.id,
            field_id=field.id,
            row_id=row_id,
            matched_value=matched_value,
            first_identified_on=self.now,
            last_identified_on=self.now,
        )
        if len(self._pending) >= RESULTS_UPSERT_BATCH_SIZE:
            self.flush()

    def flush(self) -> None:
        """
        Stores the results found. A cell that already has a result keeps the moment
        it was first identified.
        """

        if not self._pending:
            return
        DataScanResult.objects.bulk_create(
            list(self._pending.values()),
            update_conflicts=True,
            unique_fields=["scan", "table", "row_id", "field"],
            update_fields=["matched_value", "last_identified_on"],
        )
        self._pending = {}
