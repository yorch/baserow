#!/usr/bin/env python3
"""
A stand-in for the `wasmtime` CLI used to test the process handling of the code
runner (pipes, timeouts, output limits, error scrubbing) without the real binaries.
The "code" received on stdin selects the behaviour.
"""

import json
import sys
import time

payload = json.loads(sys.stdin.readline())
code = payload["code"]
context = payload["context"]

if code == "OK":
    print(json.dumps({"result": {"echo": context}}))
elif code == "NOT_OBJECT":
    print(json.dumps({"result": [1, 2]}))
elif code == "BIG_INT":
    print('{"result": {"a": [1, {"b": 18446744073709551616}]}}')
elif code == "MAX_INT":
    print('{"result": {"a": 18446744073709551615, "b": -9223372036854775808}}')
elif code == "NO_MAIN":
    print(json.dumps({"error": "The code must define a main function."}))
elif code == "INVALID":
    print("not json")
elif code == "TIMEOUT":
    time.sleep(30)
elif code == "OUTPUT":
    sys.stdout.write("x" * (2 * 1024 * 1024))
    sys.stdout.flush()
elif code == "FUEL":
    sys.stderr.write("Error: wasm trap: all fuel consumed by WebAssembly\n")
    sys.exit(134)
elif code == "MEMORY":
    sys.stderr.write("memory fault at wasm address 0x1234\n")
    sys.exit(139)
elif code == "TRAP":
    sys.stderr.write("wasm trap: unreachable\n")
    sys.exit(134)
elif code == "PATHS":
    sys.stderr.write(f"failed to read {sys.argv[0]} and /opt/secret/qjs.wasm\n")
    sys.exit(1)
elif code == "ARGV":
    print(json.dumps({"result": {"argv": sys.argv[1:7]}}))
else:
    print(json.dumps({"error": "unknown"}))
