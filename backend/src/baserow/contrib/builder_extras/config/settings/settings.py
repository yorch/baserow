import os


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name, "")
    return int(value) if value.strip() != "" else default


def _str_env(name: str, default: str) -> str:
    value = os.getenv(name)
    return value if value is not None and value.strip() != "" else default


def setup(settings):
    """
    Adds the code runner settings to the Django settings. The environment variable
    names keep their historical `BASEROW_ENTERPRISE_` prefix.

    :param settings: The settings of Baserow, modified in place.
    """

    # An empty value falls back to the default like every other variable. The code
    # runner, and with it the code service, workflow action and automation node, is
    # disabled by setting the type to `none`.
    default_type = _str_env(
        "BASEROW_ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE", "wasmtime_quickjs"
    )
    settings.ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE = (
        "" if default_type.lower() in ("none", "disabled", "off") else default_type
    )
    settings.ENTERPRISE_CODE_RUNNER_WASMTIME_EXECUTABLE = _str_env(
        "BASEROW_ENTERPRISE_CODE_RUNNER_WASMTIME_EXECUTABLE", "wasmtime"
    )
    settings.ENTERPRISE_CODE_RUNNER_QUICKJS_WASM_PATH = _str_env(
        "BASEROW_ENTERPRISE_CODE_RUNNER_QUICKJS_WASM_PATH",
        "/usr/local/lib/baserow/qjs.wasm",
    )
    settings.ENTERPRISE_CODE_RUNNER_TIMEOUT_SECONDS = _int_env(
        "BASEROW_ENTERPRISE_CODE_RUNNER_TIMEOUT_SECONDS", 5
    )
    settings.ENTERPRISE_CODE_RUNNER_MEMORY_LIMIT_BYTES = _int_env(
        "BASEROW_ENTERPRISE_CODE_RUNNER_MEMORY_LIMIT_BYTES", 16 * 1024 * 1024
    )
    settings.ENTERPRISE_CODE_RUNNER_FUEL_LIMIT = _int_env(
        "BASEROW_ENTERPRISE_CODE_RUNNER_FUEL_LIMIT", 1_000_000_000
    )
