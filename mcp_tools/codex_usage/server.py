"""Expose Codex account rate limits as an MCP server over stdio."""

import json
import os
import queue
import subprocess
import threading
import time

from ..stdio import dispatch, serve

SERVER_INFO = {"name": "codex-usage", "version": "1.0.0"}
TOOL = {
    "name": "get_codex_usage",
    "description": "Read the current Codex account rate limits and usage windows.",
    "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "openWorldHint": True},
}


def read_usage():
    """Start an app server, read rate limits, and always shut it down."""
    executable = os.environ.get("CODEX_CLI", "codex")
    try:
        proc = subprocess.Popen(
            [executable, "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
    except OSError as exc:
        raise RuntimeError(f"Could not start Codex CLI: {exc}") from exc

    stdin, stdout = proc.stdin, proc.stdout
    assert stdin is not None and stdout is not None  # Both streams use subprocess.PIPE.
    lines = queue.Queue()

    def read_lines():
        try:
            for line in stdout:
                lines.put(line)
        finally:
            lines.put(None)

    threading.Thread(target=read_lines, daemon=True).start()

    def send(message):
        stdin.write(json.dumps(message) + "\n")
        stdin.flush()

    def receive(request_id, stage):
        deadline = time.monotonic() + 30
        while True:
            try:
                line = lines.get(timeout=max(0, deadline - time.monotonic()))
            except queue.Empty as exc:
                raise RuntimeError(
                    f"Timed out during {stage}. Check that Codex can access its "
                    "configuration, authentication, and the network in this environment."
                ) from exc
            if line is None:
                raise RuntimeError(
                    f"Codex app server exited during {stage} (exit code {proc.poll()}). "
                    "Check its stderr and access to the Codex configuration and authentication."
                )
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError("Codex app server returned invalid JSON") from exc
            if message.get("id") == request_id:
                if "error" in message:
                    raise RuntimeError(f"Codex app server error: {message['error']}")
                return message["result"]

    try:
        send(
            {
                "id": 0,
                "method": "initialize",
                "params": {
                    "clientInfo": {
                        "name": "codex-usage-mcp",
                        "title": "Codex Usage MCP",
                        "version": "1.0.0",
                    }
                },
            }
        )
        receive(0, "app-server initialization")
        send({"method": "initialized", "params": {}})
        send({"id": 1, "method": "account/rateLimits/read"})
        return receive(1, "account rate-limit request")
    except (OSError, KeyError) as exc:
        raise RuntimeError(f"Codex app server communication failed: {exc}") from exc
    finally:
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        stdin.close()
        stdout.close()


def _call(arguments, meta):
    if arguments:
        raise ValueError
    return read_usage()


def handle(request):
    return dispatch(request, SERVER_INFO, TOOL, _call, indent=2)


def main():
    serve(handle)


if __name__ == "__main__":
    main()
