"""Shared single-tool JSON-RPC dispatch over newline-delimited stdio."""

import json
import sys


def dispatch(request, server_info, tool, call, indent=None):
    """Handle one JSON-RPC message; notifications have no response."""
    if (
        not isinstance(request, dict)
        or request.get("jsonrpc") != "2.0"
        or not isinstance(request.get("method"), str)
    ):
        return {
            "jsonrpc": "2.0",
            "id": request.get("id") if isinstance(request, dict) else None,
            "error": {"code": -32600, "message": "Invalid Request"},
        }
    if "id" not in request:
        return None
    request_id = request["id"]
    method = request["method"]
    params = request.get("params", {})
    if not isinstance(params, dict):
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32602, "message": "Invalid params"},
        }
    if method == "initialize":
        version = params.get("protocolVersion", "2025-06-18")
        if version not in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"):
            version = "2025-06-18"
        result = {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": server_info,
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [tool]}
    elif method == "tools/call":
        arguments = params.get("arguments", {})
        meta = params.get("_meta", {})
        if (
            params.get("name") != tool["name"]
            or not isinstance(arguments, dict)
            or not isinstance(meta, dict)
        ):
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32602, "message": "Unknown tool or invalid arguments"},
            }
        try:
            usage = call(arguments, meta)
            result = {"content": [{"type": "text", "text": json.dumps(usage, indent=indent)}]}
        except ValueError:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32602, "message": "Invalid arguments"},
            }
        except RuntimeError as exc:
            result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    else:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": "Method not found"},
        }
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def serve(handle):
    for line in sys.stdin:
        try:
            request = json.loads(line)
        except (ValueError, RecursionError):
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        else:
            response = handle(request)
        if response is not None:
            print(json.dumps(response), flush=True)
