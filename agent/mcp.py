"""A remote MCP server at /mcp (Streamable HTTP, JSON responses, no server-side sessions).

Dual-era: answers the stateless 2026-07-28 protocol (version in each request's _meta, server/discover)
and the older initialize handshake (2025-11-25 and before), so any current MCP client can connect.
The client sends the member's key as "Authorization: Bearer <key>".
"""

import json
import logging

from django.conf import settings

from . import tools

log = logging.getLogger(__name__)

MODERN = ["2026-07-28"]
LEGACY = ["2025-11-25", "2025-06-18", "2025-03-26"]
SUPPORTED = MODERN + LEGACY
SERVER_INFO = {"name": "weekly-research-discussion", "title": "Weekly Research Discussion", "version": "1.0.0"}
INSTRUCTIONS = (
    "Weekly Research Discussion is a lab's shared space for papers, ideas, experiment runs, weekly updates, slides "
    "and meeting notes. Start with whoami to learn the member's teams. Writing tools save weekly updates and meeting "
    "notes as drafts: give the member the review link and let them publish. Report an experiment only after the "
    "member agreed to your preview. Never start, stop or change a training run."
)
CAPABILITIES = {"tools": {"listChanged": False}}

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL = -32700, -32600, -32601, -32602, -32603
UNSUPPORTED_VERSION = -32022


def _tool_defs() -> list[dict]:
    out = []
    for t in tools.TOOLS:
        out.append({"name": t.name, "title": t.title, "description": t.description, "inputSchema": t.input_schema,
                    "annotations": {"title": t.title, "readOnlyHint": not t.writes, "destructiveHint": False,
                                    "idempotentHint": not t.writes, "openWorldHint": t.name == "save_paper"}})
    return out


def _error(rid, code, message, data=None) -> dict:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": rid, "error": err}


def _result(rid, result: dict, modern: bool) -> dict:
    if modern:
        result = {"resultType": "complete", **result,
                  "_meta": {**result.get("_meta", {}), "io.modelcontextprotocol/serverInfo": SERVER_INFO}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def handle(message, user, base_url: str, header_version: str = "") -> dict | None:
    """One JSON-RPC message in, one response out (None for a notification)."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return _error(message.get("id") if isinstance(message, dict) else None, INVALID_REQUEST, "Not a JSON-RPC 2.0 request")
    rid, method = message.get("id"), message["method"]
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _error(rid, INVALID_PARAMS, "params must be an object")
    if "id" not in message:  # a notification, e.g. notifications/initialized: nothing to answer
        return None
    meta = params.get("_meta") or {}
    version = meta.get("io.modelcontextprotocol/protocolVersion") or ""
    modern = bool(version)
    if modern and version not in SUPPORTED:
        return _error(rid, UNSUPPORTED_VERSION, "Unsupported protocol version", {"supported": SUPPORTED, "requested": version})

    if method == "initialize":
        asked = params.get("protocolVersion", "")
        return _result(rid, {"protocolVersion": asked if asked in LEGACY else LEGACY[0], "capabilities": CAPABILITIES,
                             "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS}, modern=False)
    if method == "server/discover":
        return _result(rid, {"supportedVersions": SUPPORTED, "capabilities": CAPABILITIES, "instructions": INSTRUCTIONS,
                             "ttlMs": 3_600_000, "cacheScope": "public"}, modern=True)
    if method == "ping":
        return _result(rid, {}, modern)
    if method == "tools/list":
        res = {"tools": _tool_defs()}
        if modern:
            res.update({"ttlMs": 3_600_000, "cacheScope": "public"})
        return _result(rid, res, modern)
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in tools.BY_NAME:
            return _error(rid, INVALID_PARAMS, f"Unknown tool: {name}")
        try:
            out = tools.call(name, args, user, base_url)
        except tools.ToolError as exc:
            return _result(rid, {"content": [{"type": "text", "text": str(exc)}], "isError": True}, modern)
        except Exception:
            log.exception("MCP tool %s failed", name)
            if settings.DEBUG:
                raise
            return _result(rid, {"content": [{"type": "text", "text": "The site hit an error. Try again later."}],
                                 "isError": True}, modern)
        text = json.dumps(out, ensure_ascii=False, default=str)
        return _result(rid, {"content": [{"type": "text", "text": text}], "structuredContent": json.loads(text),
                             "isError": False}, modern)
    if method in ("resources/list", "prompts/list"):
        return _result(rid, {method.split("/")[0]: []}, modern)
    return _error(rid, METHOD_NOT_FOUND, f"Unknown method: {method}")
