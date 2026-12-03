import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

from baserow.contrib.builder_extras.code_runner_types import (
    WasmtimeQuickJSCodeRunnerType,
)
from baserow.core.code_runner.exceptions import (
    CodeRunnerExecutionError,
    CodeRunnerImproperlyConfigured,
    CodeRunnerResultError,
)
from baserow.core.code_runner.registries import get_code_runner

FAKE = Path(__file__).parent / "fake_wasmtime.py"

REAL_WASMTIME = shutil.which("wasmtime") or os.environ.get("WASMTIME_EXECUTABLE")
REAL_QJS = os.environ.get("QUICKJS_WASM_PATH", "/usr/local/lib/baserow/qjs.wasm")
requires_real_sandbox = pytest.mark.skipif(
    not (REAL_WASMTIME and os.path.exists(REAL_QJS)),
    reason="The wasmtime binary and the QuickJS WASM module are not available.",
)


@pytest.fixture
def fake_runner(tmp_path):
    executable = tmp_path / "wasmtime"
    executable.write_text(f"#!{sys.executable}\n" + FAKE.read_text())
    executable.chmod(executable.stat().st_mode | stat.S_IEXEC)
    wasm = tmp_path / "qjs.wasm"
    wasm.write_bytes(b"")
    return WasmtimeQuickJSCodeRunnerType(
        wasmtime_executable=str(executable),
        quickjs_wasm_path=str(wasm),
        timeout_seconds=2,
    )


def test_run_returns_the_result(fake_runner):
    assert fake_runner.run({"a": 1}, "OK") == {"echo": {"a": 1}}


def test_command_line_has_the_limits(fake_runner):
    command = fake_runner._build_command()
    assert command[1] == "run"
    assert "timeout=2s" in command
    assert "max-memory-size=16777216" in command
    assert "trap-on-grow-failure=true" in command
    assert "fuel=1000000000" in command
    assert command[-3:-1] == ["--std", "--eval"]


def test_fuel_limit_zero_disables_fuel(fake_runner):
    fake_runner._fuel_limit = 0
    assert not any(part.startswith("fuel=") for part in fake_runner._build_command())


def test_result_must_be_an_object(fake_runner):
    with pytest.raises(CodeRunnerResultError, match="must return an object"):
        fake_runner.run({}, "NOT_OBJECT")


def test_integers_outside_the_supported_range_are_refused(fake_runner):
    with pytest.raises(CodeRunnerResultError, match="outside the supported range"):
        fake_runner.run({}, "BIG_INT")


def test_integers_at_the_limits_are_accepted(fake_runner):
    assert fake_runner.run({}, "MAX_INT") == {
        "a": 2**64 - 1,
        "b": -(2**63),
    }


def test_missing_main_is_an_execution_error(fake_runner):
    with pytest.raises(CodeRunnerExecutionError, match="define a main function"):
        fake_runner.run({}, "NO_MAIN")


def test_invalid_response(fake_runner):
    with pytest.raises(CodeRunnerExecutionError, match="invalid response"):
        fake_runner.run({}, "INVALID")


def test_timeout_kills_the_process(fake_runner):
    fake_runner._timeout_seconds = 1
    with pytest.raises(CodeRunnerExecutionError, match="timed out"):
        fake_runner.run({}, "TIMEOUT")


def test_output_is_limited(fake_runner):
    with pytest.raises(CodeRunnerExecutionError, match="too much output"):
        fake_runner.run({}, "OUTPUT")


@pytest.mark.parametrize(
    "code,message",
    [
        ("FUEL", "The code instruction limit was reached."),
        ("MEMORY", "The code exceeded the runtime memory or stack limit."),
        ("TRAP", "The code stopped because of a runtime execution error."),
    ],
)
def test_runtime_failures_are_mapped(fake_runner, code, message):
    with pytest.raises(CodeRunnerExecutionError) as exc:
        fake_runner.run({}, code)
    assert str(exc.value) == message


def test_host_paths_are_scrubbed(fake_runner):
    with pytest.raises(CodeRunnerExecutionError) as exc:
        fake_runner.run({}, "PATHS")
    message = str(exc.value)
    assert fake_runner.wasmtime_executable not in message
    assert "wasmtime" in message
    assert "qjs.wasm" in message


def test_not_configured():
    runner = WasmtimeQuickJSCodeRunnerType(quickjs_wasm_path="")
    with pytest.raises(CodeRunnerImproperlyConfigured, match="path is not configured"):
        runner.run({}, "x")


def test_missing_executable_is_an_execution_error(tmp_path):
    runner = WasmtimeQuickJSCodeRunnerType(
        wasmtime_executable=str(tmp_path / "nope"), quickjs_wasm_path="/x/qjs.wasm"
    )
    with pytest.raises(CodeRunnerExecutionError) as exc:
        runner.run({}, "x")
    assert str(tmp_path) not in str(exc.value)


def test_settings_are_read_lazily(settings):
    settings.ENTERPRISE_CODE_RUNNER_TIMEOUT_SECONDS = 9
    settings.ENTERPRISE_CODE_RUNNER_MEMORY_LIMIT_BYTES = 1234
    settings.ENTERPRISE_CODE_RUNNER_FUEL_LIMIT = 0
    runner = WasmtimeQuickJSCodeRunnerType()
    assert runner.timeout_seconds == 9
    assert runner.memory_limit_bytes == 1234
    assert runner.fuel_limit == 0


def test_registered_in_the_core_registry(settings):
    settings.ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE = "wasmtime_quickjs"
    assert isinstance(get_code_runner(), WasmtimeQuickJSCodeRunnerType)


def test_env_settings_parsing(monkeypatch):
    from baserow.contrib.builder_extras.config.settings.settings import setup

    class Settings:
        # Filled in by `setup`, annotated so the attribute names are declared.
        ENTERPRISE_CODE_RUNNER_TIMEOUT_SECONDS: int
        ENTERPRISE_CODE_RUNNER_FUEL_LIMIT: int
        ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE: str
        ENTERPRISE_CODE_RUNNER_QUICKJS_WASM_PATH: str
        ENTERPRISE_CODE_RUNNER_WASMTIME_EXECUTABLE: str
        ENTERPRISE_CODE_RUNNER_MEMORY_LIMIT_BYTES: int

    monkeypatch.setenv("BASEROW_ENTERPRISE_CODE_RUNNER_TIMEOUT_SECONDS", "")
    monkeypatch.setenv("BASEROW_ENTERPRISE_CODE_RUNNER_FUEL_LIMIT", "0")
    monkeypatch.setenv("BASEROW_ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE", "none")
    monkeypatch.setenv("BASEROW_ENTERPRISE_CODE_RUNNER_QUICKJS_WASM_PATH", "/a/b.wasm")
    # The CI test image exports the path of the wasmtime it ships, so unset it to
    # assert the default rather than whatever the surrounding environment carries.
    monkeypatch.delenv(
        "BASEROW_ENTERPRISE_CODE_RUNNER_WASMTIME_EXECUTABLE", raising=False
    )
    s = Settings()
    setup(s)
    assert s.ENTERPRISE_CODE_RUNNER_TIMEOUT_SECONDS == 5
    assert s.ENTERPRISE_CODE_RUNNER_FUEL_LIMIT == 0
    assert s.ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE == ""
    assert s.ENTERPRISE_CODE_RUNNER_QUICKJS_WASM_PATH == "/a/b.wasm"
    assert s.ENTERPRISE_CODE_RUNNER_WASMTIME_EXECUTABLE == "wasmtime"
    assert s.ENTERPRISE_CODE_RUNNER_MEMORY_LIMIT_BYTES == 16 * 1024 * 1024

    monkeypatch.setenv(
        "BASEROW_ENTERPRISE_CODE_RUNNER_WASMTIME_EXECUTABLE", "/opt/wasmtime"
    )
    overridden = Settings()
    setup(overridden)
    assert overridden.ENTERPRISE_CODE_RUNNER_WASMTIME_EXECUTABLE == "/opt/wasmtime"


# Tests below need the real wasmtime binary and QuickJS WASM module.


@pytest.fixture
def real_runner():
    return WasmtimeQuickJSCodeRunnerType(
        wasmtime_executable=REAL_WASMTIME, quickjs_wasm_path=REAL_QJS
    )


@requires_real_sandbox
def test_real_happy_path(real_runner):
    result = real_runner.run(
        {"a": 2}, "function main(context) { return {double: context.a * 2}; }"
    )
    assert result == {"double": 4}


@requires_real_sandbox
def test_real_missing_main(real_runner):
    with pytest.raises(CodeRunnerExecutionError, match="define a main function"):
        real_runner.run({}, "const a = 1;")


@requires_real_sandbox
def test_real_non_object_result(real_runner):
    with pytest.raises(CodeRunnerResultError):
        real_runner.run({}, "function main() { return 1; }")


@requires_real_sandbox
def test_real_infinite_loop_is_stopped(real_runner):
    real_runner._timeout_seconds = 1
    with pytest.raises(CodeRunnerExecutionError):
        real_runner.run({}, "function main() { while (true) {} }")


@requires_real_sandbox
def test_real_memory_is_limited(real_runner):
    with pytest.raises(CodeRunnerExecutionError):
        real_runner.run(
            {},
            "function main() { const a = []; "
            "while (true) { a.push(new Array(100000).fill(1)); } }",
        )


@requires_real_sandbox
def test_real_bridges_are_not_reachable(real_runner):
    result = real_runner.run(
        {},
        "function main() { return {std: typeof std, os: typeof os, "
        "console: typeof console}; }",
    )
    assert result == {"std": "undefined", "os": "undefined", "console": "undefined"}


@requires_real_sandbox
def test_real_wrapper_bindings_are_not_reachable(real_runner):
    # Top level bindings of the wrapper script would be in the global lexical scope
    # that functions built with `new Function` see.
    result = real_runner.run(
        {},
        "function main() { return {std: typeof __std, emit: typeof __emit, "
        "payload: typeof __payload}; }",
    )
    assert result == {"std": "undefined", "emit": "undefined", "payload": "undefined"}
