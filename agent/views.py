"""Ways in for a member's own agent: MCP (/mcp), a REST mirror of the same tools, OpenAPI and llms.txt."""

import json

from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from videos.models import AgentConnection

from . import mcp, tools

MAX_BODY = 40 * 1024 * 1024  # a 25 MB file grows by a third as base64


def _base(request) -> str:
    return request.build_absolute_uri("/").rstrip("/")


def _agent_user(request):
    # Claude apps' custom connectors take only a URL, so the key may also come in the path: /mcp/k/<key>
    given = (request.resolver_match.kwargs.get("key") if request.resolver_match else "") or \
        request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not given:
        return None
    conn = AgentConnection.objects.select_related("user").filter(key_hash=AgentConnection.hash(given)).first()
    if conn is None:
        from .models import ChatKey

        return ChatKey.user_for(given)
    AgentConnection.objects.filter(pk=conn.pk).update(last_seen_at=timezone.now())
    return conn.user


def _unauthorized(request):
    resp = JsonResponse({"error": "Send your key as 'Authorization: Bearer <key>'. Make one at "
                         + request.build_absolute_uri(reverse("videos:connect"))}, status=401)
    resp["WWW-Authenticate"] = 'Bearer realm="weekly-research-discussion"'
    return resp


@csrf_exempt
def mcp_endpoint(request, key: str = ""):
    if request.method == "GET":
        # No server-to-client stream; clients use POST only.
        return HttpResponse(status=405, headers={"Allow": "POST"})
    if request.method == "DELETE":
        return HttpResponse(status=204)
    if request.method != "POST":
        return HttpResponse(status=405, headers={"Allow": "POST"})
    user = _agent_user(request)
    if user is None:
        return _unauthorized(request)
    if len(request.body) > MAX_BODY:
        return JsonResponse(mcp._error(None, mcp.INVALID_REQUEST, "Request too large"), status=413)
    try:
        message = json.loads(request.body or b"null")
    except json.JSONDecodeError:
        return JsonResponse(mcp._error(None, mcp.PARSE_ERROR, "Body is not JSON"), status=400)
    base = _base(request)
    version = request.headers.get("MCP-Protocol-Version", "")
    if isinstance(message, list):  # JSON-RPC batch, from older clients
        answers = [a for a in (mcp.handle(m, user, base, version) for m in message) if a is not None]
        return JsonResponse(answers, safe=False) if answers else HttpResponse(status=202)
    answer = mcp.handle(message, user, base, version)
    if answer is None:
        return HttpResponse(status=202)
    return JsonResponse(answer, json_dumps_params={"ensure_ascii": False})


@csrf_exempt
def tool_endpoint(request, name):
    """POST /api/v1/tools/<name> with the arguments as a JSON object: the same tools as MCP."""
    user = _agent_user(request)
    if user is None:
        return _unauthorized(request)
    if request.method != "POST":
        return JsonResponse({"error": "Use POST with a JSON object of arguments"}, status=405)
    if name not in tools.BY_NAME:
        return JsonResponse({"error": f"No tool called {name}. See {_base(request)}/api/v1/openapi.json"}, status=404)
    try:
        args = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Body is not JSON"}, status=400)
    try:
        out = tools.call(name, args, user, _base(request))
    except tools.ToolError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return HttpResponse(json.dumps(out, ensure_ascii=False, default=str), content_type="application/json")


@require_GET
def tool_list(request):
    return JsonResponse({"tools": [{"name": t.name, "title": t.title, "description": t.description,
                                    "input_schema": t.input_schema, "writes": t.writes,
                                    "url": f"{_base(request)}/api/v1/tools/{t.name}"} for t in tools.TOOLS]})


def openapi_spec(base: str) -> dict:
    paths = {}
    for t in tools.TOOLS:
        paths[f"/api/v1/tools/{t.name}"] = {"post": {
            "operationId": t.name, "summary": t.title, "description": t.description,
            "tags": ["write" if t.writes else "read"],
            "requestBody": {"required": True, "content": {"application/json": {"schema": t.input_schema}}},
            "responses": {"200": {"description": "Result", "content": {"application/json": {"schema": {"type": "object"}}}},
                          "400": {"description": "Bad input; error says what to fix"},
                          "401": {"description": "Missing or unknown key"}},
        }}
    return {
        "openapi": "3.1.0",
        "info": {"title": "Weekly Research Discussion agent API", "version": "1.0.0",
                 "description": mcp.INSTRUCTIONS + " The same tools are served over MCP at /mcp."},
        "servers": [{"url": base}],
        "security": [{"key": []}],
        "components": {"securitySchemes": {"key": {"type": "http", "scheme": "bearer",
                                                   "description": "Make a key on /videos/connect/"}}},
        "paths": paths,
    }


@require_GET
def openapi(request):
    return JsonResponse(openapi_spec(_base(request)), json_dumps_params={"ensure_ascii": False, "indent": 1})


@require_GET
def llms_txt(request):
    base = _base(request)
    lines = [
        "# Weekly Research Discussion",
        "",
        "> A research lab's shared site: daily paper picks, paper cards, ideas, experiment runs, weekly updates, "
        "slides, overview videos and meeting notes. Members' own AI agents read and write it with the member's key.",
        "",
        "## Connect an agent",
        "",
        f"- Make a key (signed in): {base}{reverse('videos:connect')}",
        f"- MCP server (Streamable HTTP): {base}/mcp with header `Authorization: Bearer <key>`",
        f"- Claude Code: `claude mcp add --transport http weekly-research {base}/mcp --header \"Authorization: Bearer <key>\"`",
        f"- REST: POST {base}/api/v1/tools/<name> with a JSON object of arguments, same header",
        f"- OpenAPI: {base}/api/v1/openapi.json",
        "",
        "## Rules",
        "",
        "- Weekly updates and meeting notes written by an agent are drafts; the member publishes them on the site.",
        "- Report an experiment only after the member agreed to a preview. Never start, stop or change a run.",
        "- Post comments only when the member asked for that comment.",
        "",
        "## Tools",
        "",
    ]
    for t in tools.TOOLS:
        args = ", ".join(f"{k}{'' if k in t.required else '?'}" for k in t.params)
        lines.append(f"- {t.name}({args}): {t.description}")
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")
