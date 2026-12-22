from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any, Callable, Dict, Iterable, Optional

from loguru import logger

from baserow.contrib.database.views.exceptions import ViewDoesNotExist
from baserow.core.exceptions import PermissionException
from baserow.core.generative_ai.exceptions import (
    GenerativeAIPromptError,
    get_user_friendly_error_message,
    is_provider_fault,
)
from baserow.core.generative_ai.usage import AIUsageLimitExceeded, ai_usage_context

from .exceptions import (
    AIFieldEmptyPromptError,
    AIFieldProviderError,
    AIFieldReadOnlyError,
)


class AIValueGenerator:
    """
    Generates the values of many rows concurrently. Only the thread that calls `run`
    uses the database: the rows are read, and the results are handled, there. The
    worker threads do nothing but wait for the response of the provider.

    The callbacks are called from the main thread:
    - `on_result(row, started_at, value, skip)` for every generated value. It returns
      False when no more rows must be scheduled, for example because the field was
      deleted in the meantime.
    - `on_error(row, error)` for every failed row, after which no new rows are
      scheduled. The rows that were already requested finish.
    """

    def __init__(
        self,
        generate: Callable[[Any], Any],
        max_concurrency: int,
        on_result: Callable[[Any, Any, Any, bool], bool],
        on_error: Callable[[Any, Exception], None],
        clock: Callable[[], Any],
    ):
        self.generate = generate
        self.max_concurrency = max(max_concurrency, 1)
        self.on_result = on_result
        self.on_error = on_error
        self.clock = clock

        self.errors: list[Exception] = []
        self.refusal: Optional[Exception] = None
        self._stop = False

    def _generate_in_worker(self, row):
        # The requests are made from a thread that must not query the database.
        with ai_usage_context(database_allowed=False):
            return self.generate(row)

    def run(self, rows: Iterable[Any]):
        rows = iter(rows)
        in_flight: Dict[Future, tuple] = {}
        exhausted = False

        with ThreadPoolExecutor(
            max_workers=self.max_concurrency, thread_name_prefix="ai-field"
        ) as executor:
            while True:
                # Only schedule a row when a worker is free, so that the rows aren't
                # all read upfront and a failure stops the work quickly.
                while (
                    not self._stop
                    and not exhausted
                    and len(in_flight) < self.max_concurrency
                ):
                    try:
                        row = next(rows)
                    except StopIteration:
                        exhausted = True
                        break
                    started_at = self.clock()
                    in_flight[executor.submit(self._generate_in_worker, row)] = (
                        row,
                        started_at,
                    )

                if not in_flight:
                    break

                done, _ = wait(in_flight, return_when=FIRST_COMPLETED)
                for future in done:
                    row, started_at = in_flight.pop(future)
                    self._handle_future(future, row, started_at)

    def _handle_future(self, future: Future, row, started_at):
        try:
            value = future.result()
            skip = False
        except AIFieldEmptyPromptError:
            # There is nothing to ask the model, so the cell keeps its value.
            value, skip = None, True
        except Exception as exc:
            self._stop = True
            if isinstance(exc, AIUsageLimitExceeded):
                # A deliberate refusal, not worth a trace.
                self.refusal = self.refusal or exc
            else:
                logger.opt(exception=exc).error(
                    "Generating the AI value of row {row_id} failed.",
                    row_id=getattr(row, "id", None),
                )
            self.errors.append(exc)
            self.on_error(row, exc)
            return

        try:
            accepted = self.on_result(row, started_at, value, skip)
        except (
            PermissionException,
            AIFieldReadOnlyError,
            ViewDoesNotExist,
        ) as exc:
            # A write refused mid-job (lost rights, read-only field, gone view) is a
            # clean refusal: remember it, stop the job and report it as its result
            # instead of failing it as a provider error.
            self.refusal = self.refusal or exc
            self.errors.append(exc)
            self.on_error(row, exc)
            self._stop = True
            return

        if not accepted:
            self._stop = True

    def raise_if_failed(self):
        """
        :raises AIUsageLimitExceeded: When a request was refused.
        :raises PermissionException: When the user may no longer write the values.
        :raises AIFieldReadOnlyError: When the field is read-only.
        :raises ViewDoesNotExist: When the view was trashed or became inaccessible.
        :raises AIFieldProviderError: When every failure is the fault of the provider.
        :raises GenerativeAIPromptError: For any other failure.
        """

        if self.refusal is not None:
            raise self.refusal
        if self.errors:
            message = get_user_friendly_error_message(self.errors[0])
            if all(is_provider_fault(error) for error in self.errors):
                raise AIFieldProviderError(message)
            raise GenerativeAIPromptError(message)
