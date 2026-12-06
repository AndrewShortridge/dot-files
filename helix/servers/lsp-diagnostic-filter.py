#!/usr/bin/env python3
"""Run a language server and pass on only the diagnostics a list of patterns keeps.

The basedpyright pattern of the Python setup, for a server that cannot switch its
rules off one by one: every request, response and notification passes through
unchanged, except `textDocument/publishDiagnostics`, which keeps only the
diagnostics whose message matches one of the `--keep` regular expressions. The
rest are reported by other tools and would otherwise show up twice.

Run: lsp-diagnostic-filter.py --keep REGEX [--keep REGEX ...] -- SERVER [ARG ...]
"""

import json
import os
import re
import subprocess
import sys
import threading
from typing import IO, cast

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None

PUBLISH = b'"textDocument/publishDiagnostics"'
USAGE = "usage: lsp-diagnostic-filter.py --keep REGEX [--keep REGEX ...] -- SERVER [ARG ...]"


def parse_args(argv: list[str]) -> tuple[list[re.Pattern[str]], list[str]]:
    if "--" not in argv:
        sys.exit(USAGE)
    split = argv.index("--")
    options, command = argv[:split], argv[split + 1 :]
    if (
        not command
        or len(options) % 2
        or any(flag != "--keep" for flag in options[::2])
    ):
        sys.exit(USAGE)
    return [re.compile(pattern) for pattern in options[1::2]], command


def read_frame(stream: IO[bytes]) -> bytes | None:
    """One message body, or None at end of stream."""
    length: int | None = None
    while line := stream.readline():
        line = line.strip()
        if not line:
            break
        name, _, value = line.partition(b":")
        if name.lower() == b"content-length":
            length = int(value)
    if length is None:
        return None
    return stream.read(length)


def write_frame(stream: IO[bytes], body: bytes) -> None:
    _ = stream.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    stream.flush()


def keep_matching(body: bytes, keep: list[re.Pattern[str]]) -> bytes:
    """`body` with only the diagnostics `keep` matches, if it publishes diagnostics."""
    message = cast("Json", json.loads(body))
    if (
        not isinstance(message, dict)
        or message.get("method") != "textDocument/publishDiagnostics"
    ):
        return body
    params = message.get("params")
    diagnostics = params.get("diagnostics") if isinstance(params, dict) else None
    if not isinstance(params, dict) or not isinstance(diagnostics, list):
        return body
    params["diagnostics"] = [d for d in diagnostics if is_kept(d, keep)]
    return json.dumps(message, separators=(",", ":")).encode()


def is_kept(diagnostic: Json, keep: list[re.Pattern[str]]) -> bool:
    text = diagnostic.get("message") if isinstance(diagnostic, dict) else None
    return isinstance(text, str) and any(pattern.search(text) for pattern in keep)


def copy_raw(source_fd: int, target: IO[bytes]) -> None:
    """Client to server, byte for byte, until the client closes its end."""
    try:
        while chunk := os.read(source_fd, 65536):
            _ = target.write(chunk)
            target.flush()
        target.close()
    except BrokenPipeError:  # the server exited first; main() reports its status
        return


def main() -> int:
    keep, command = parse_args(sys.argv[1:])
    server = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert server.stdin is not None and server.stdout is not None
    client_out = sys.stdout.buffer
    copier = threading.Thread(
        target=copy_raw, args=(sys.stdin.fileno(), server.stdin), daemon=True
    )
    copier.start()
    try:
        while (body := read_frame(server.stdout)) is not None:
            write_frame(
                client_out, keep_matching(body, keep) if PUBLISH in body else body
            )
    finally:
        if server.poll() is None:
            server.terminate()
    return server.wait()


if __name__ == "__main__":
    sys.exit(main())
