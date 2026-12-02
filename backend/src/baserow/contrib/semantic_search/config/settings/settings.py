import os


def _int_env(name: str, default: int) -> int:
    """
    :param name: The name of the environment variable.
    :param default: The value used when the variable is unset or empty.
    :return: The integer value of the variable.
    """

    value = os.getenv(name, "")
    return int(value) if value.strip() else default


def setup(settings):
    """
    Adds the semantic search settings to the Django settings.

    :param settings: The settings of Baserow, modified in place.
    """

    # The number of characters of one chunk of a cell value that is embedded.
    settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE = _int_env(
        "BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE", 1000
    )
    # The number of characters that two consecutive chunks share.
    settings.BASEROW_SEMANTIC_SEARCH_CHUNK_OVERLAP = _int_env(
        "BASEROW_SEMANTIC_SEARCH_CHUNK_OVERLAP", 150
    )
    # The most chunks of one cell value that are indexed.
    settings.BASEROW_SEMANTIC_SEARCH_MAX_CHUNKS_PER_CELL = _int_env(
        "BASEROW_SEMANTIC_SEARCH_MAX_CHUNKS_PER_CELL", 30
    )
    # The seconds an indexing task works before it continues in a new task.
    settings.BASEROW_SEMANTIC_SEARCH_TASK_TIME_BUDGET_SECONDS = _int_env(
        "BASEROW_SEMANTIC_SEARCH_TASK_TIME_BUDGET_SECONDS", 240
    )
    # The most rows a semantic search can return.
    settings.BASEROW_SEMANTIC_SEARCH_MAX_RESULTS = _int_env(
        "BASEROW_SEMANTIC_SEARCH_MAX_RESULTS", 100
    )
