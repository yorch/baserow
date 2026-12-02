import json
import os
import selectors
import subprocess
import time
from typing import Any

from django.conf import settings

from baserow.core.code_runner.exceptions import (
    CodeRunnerExecutionError,
    CodeRunnerImproperlyConfigured,
    CodeRunnerResultError,
)
from baserow.core.code_runner.registries import CodeRunnerType

INT_MIN = -(2**63)
INT_MAX = 2**64 - 1

# Evaluated by QuickJS. Reads `{"context", "code"}` as one JSON line from stdin,
# drops the host bridges so user code can't reach them (defence in depth, the WASI
# sandbox is the real boundary) and prints exactly one JSON line to stdout. The whole
# wrapper is a function: top level `const`s of a script live in the global lexical
# scope, which code built with `new Function` can read, so they would hand the
# deleted `std` module back to the user code.
WRAPPER_SCRIPT = r"""
(() => {
const __std = globalThis.std;
const __payload = JSON.parse(__std.in.getline());
const __emit = (value) => {
  __std.out.puts(JSON.stringify(value) + "\n");
  __std.out.flush();
};
for (const name of ["std", "os", "bjson", "print", "console", "scriptArgs",
  "execArgv", "argv0", "gc", "queueMicrotask", "performance", "navigator",
  "atob", "btoa"]) {
  try { delete globalThis[name]; } catch (e) {}
}
try {
  const __run = new Function(
    "context",
    '"use strict";\n' + __payload.code + '\n;if (typeof main !== "function") {' +
    'throw new Error("The code must define a main function.");}' +
    'return main(context);'
  );
  const __result = __run(__payload.context);
  __emit({result: __result === undefined ? null : __result});
} catch (e) {
  __emit({error: String(e && e.message !== undefined ? e.message : e)});
}
})();
"""


def _check_integers(value: Any):
    if isinstance(value, bool):
        return
    if isinstance(value, int):
        if value < INT_MIN or value > INT_MAX:
            raise CodeRunnerResultError(
                "The code returned an integer outside the supported range."
            )
    elif isinstance(value, dict):
        for item in value.values():
            _check_integers(item)
    elif isinstance(value, list):
        for item in value:
            _check_integers(item)


class WasmtimeQuickJSCodeRunnerType(CodeRunnerType):
    """
    Runs JavaScript with the `wasmtime` CLI executing a QuickJS WASI module. Every
    run is a fresh subprocess without any host directory, environment variable or
    network access.
    """

    type = "wasmtime_quickjs"

    def __init__(
        self,
        wasmtime_executable: str | None = None,
        quickjs_wasm_path: str | None = None,
        timeout_seconds: float | None = None,
        memory_limit_bytes: int | None = None,
        fuel_limit: int | None = None,
        output_size_limit_bytes: int = 1024 * 1024,
    ):
        self._wasmtime_executable = wasmtime_executable
        self._quickjs_wasm_path = quickjs_wasm_path
        self._timeout_seconds = timeout_seconds
        self._memory_limit_bytes = memory_limit_bytes
        self._fuel_limit = fuel_limit
        self.output_size_limit_bytes = output_size_limit_bytes

    # Settings are read lazily so tests can override them.
    @property
    def wasmtime_executable(self) -> str:
        if self._wasmtime_executable is not None:
            return self._wasmtime_executable
        return getattr(settings, "ENTERPRISE_CODE_RUNNER_WASMTIME_EXECUTABLE", "")

    @property
    def quickjs_wasm_path(self) -> str:
        if self._quickjs_wasm_path is not None:
            return self._quickjs_wasm_path
        return getattr(settings, "ENTERPRISE_CODE_RUNNER_QUICKJS_WASM_PATH", "")

    @property
    def timeout_seconds(self) -> float:
        if self._timeout_seconds is not None:
            return self._timeout_seconds
        return getattr(settings, "ENTERPRISE_CODE_RUNNER_TIMEOUT_SECONDS", 5)

    @property
    def memory_limit_bytes(self) -> int:
        if self._memory_limit_bytes is not None:
            return self._memory_limit_bytes
        return getattr(
            settings, "ENTERPRISE_CODE_RUNNER_MEMORY_LIMIT_BYTES", 16 * 1024 * 1024
        )

    @property
    def fuel_limit(self) -> int:
        if self._fuel_limit is not None:
            return self._fuel_limit
        return getattr(settings, "ENTERPRISE_CODE_RUNNER_FUEL_LIMIT", 1_000_000_000)

    def _build_command(self) -> list[str]:
        command = [
            self.wasmtime_executable,
            "run",
            "-W",
            f"timeout={int(max(1, round(self.timeout_seconds)))}s",
            "-W",
            f"max-memory-size={int(self.memory_limit_bytes)}",
            "-W",
            "trap-on-grow-failure=true",
        ]
        if self.fuel_limit > 0:
            command += ["-W", f"fuel={int(self.fuel_limit)}"]
        command += [self.quickjs_wasm_path, "--std", "--eval", WRAPPER_SCRIPT]
        return command

    def _scrub(self, text: str) -> str:
        for path in (self.wasmtime_executable, self.quickjs_wasm_path):
            if path:
                text = text.replace(os.path.abspath(path), os.path.basename(path))
                text = text.replace(path, os.path.basename(path))
        return text.strip()

    def _format_failure(self, text: str) -> str:
        lowered = text.lower()
        if "all fuel consumed" in lowered:
            return "The code instruction limit was reached."
        if (
            "memory fault at wasm address" in lowered
            or "out of bounds memory access" in lowered
        ):
            return "The code exceeded the runtime memory or stack limit."
        if "wasm trap:" in lowered:
            return "The code stopped because of a runtime execution error."
        return self._scrub(text) or "The code failed to run."

    def run(self, context_data: dict[str, Any], code: str) -> dict[str, Any]:
        if not self.quickjs_wasm_path:
            raise CodeRunnerImproperlyConfigured(
                "The QuickJS WASM runtime path is not configured."
            )

        stdin_data = (
            json.dumps({"context": context_data, "code": code}, ensure_ascii=True)
            + "\n"
        ).encode()

        try:
            # The command is built from configuration only and runs without a shell.
            process = subprocess.Popen(  # noqa: S603
                self._build_command(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env={},
                close_fds=True,
            )
        except OSError as exc:
            raise CodeRunnerExecutionError(self._format_failure(str(exc))) from exc

        try:
            stdout, stderr = self._communicate(process, stdin_data)
        except BaseException:
            process.kill()
            process.wait()
            raise
        finally:
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None and not stream.closed:
                    try:
                        stream.close()
                    except OSError:
                        pass

        return self._parse(process.returncode, stdout, stderr)

    def _communicate(self, process, stdin_data: bytes) -> tuple[bytes, bytes]:
        deadline = time.monotonic() + self.timeout_seconds
        limit = self.output_size_limit_bytes
        buffers = {"out": bytearray(), "err": bytearray()}
        selector = selectors.DefaultSelector()
        for stream in (process.stdin, process.stdout, process.stderr):
            os.set_blocking(stream.fileno(), False)
        selector.register(process.stdout, selectors.EVENT_READ, "out")
        selector.register(process.stderr, selectors.EVENT_READ, "err")
        selector.register(process.stdin, selectors.EVENT_WRITE, "in")
        view = memoryview(stdin_data)
        written = 0
        try:
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CodeRunnerExecutionError("The code timed out.")
                for key, _ in selector.select(timeout=remaining):
                    if key.data == "in":
                        try:
                            written += os.write(key.fd, view[written : written + 65536])
                        except BlockingIOError:
                            continue
                        except OSError:
                            # The child stopped reading, its exit code explains.
                            written = len(view)
                        if written >= len(view):
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                    else:
                        try:
                            chunk = os.read(key.fd, 65536)
                        except BlockingIOError:
                            continue
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        buffers[key.data] += chunk
                        if len(buffers[key.data]) > limit:
                            raise CodeRunnerExecutionError(
                                "The code produced too much output."
                            )
            remaining = deadline - time.monotonic()
            try:
                process.wait(timeout=max(remaining, 0.001))
            except subprocess.TimeoutExpired as exc:
                raise CodeRunnerExecutionError("The code timed out.") from exc
        finally:
            selector.close()
        return bytes(buffers["out"]), bytes(buffers["err"])

    def _parse(self, returncode: int, stdout: bytes, stderr: bytes) -> dict:
        out_text = stdout.decode(errors="replace")
        err_text = stderr.decode(errors="replace")

        if returncode != 0:
            raise CodeRunnerExecutionError(
                self._format_failure(err_text.strip() or out_text.strip())
            )

        try:
            payload = json.loads(out_text.strip().splitlines()[-1])
            if not isinstance(payload, dict):
                raise ValueError
        except (ValueError, IndexError) as exc:
            raise CodeRunnerExecutionError(
                "The code returned an invalid response."
            ) from exc

        if "error" in payload:
            raise CodeRunnerExecutionError(
                f"Code execution failed: {self._scrub(str(payload['error']))}"
            )

        result = payload.get("result")
        if not isinstance(result, dict):
            raise CodeRunnerResultError("The code must return an object.")
        _check_integers(result)
        return result
