"""Chat about a paper with the reader's own Claude.

The reader's Anthropic API key stays in their browser and comes with each message in a header; it is used for
that one request and never stored or logged. Claude reads the paper's PDF and reaches this site's tools through
the MCP connector, signed in as the reader with a key that expires after 15 minutes, so it can save papers,
comment or look up the team's experiments for them.
"""

import json
import logging

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_POST

from agent.models import ChatKey
from papers.models import Paper

log = logging.getLogger(__name__)
MODEL = "claude-opus-5-5"
BETAS = ["mcp-client-2025-11-20", "server-side-fallback-2026-07-01"]
MAX_TURNS = 30
MAX_CHARS = 8000
KEY_HEADER = "X-Anthropic-Key"

SYSTEM = """You are the reader's research assistant on Weekly Research Discussion, a site where a research lab \
reads papers together. The reader has the paper below open and is talking with you in a panel beside it.

Paper: {title} (arXiv {arxiv_id}), by {authors}.

The paper's PDF is attached. Answer from it, and give the page for each claim like (p. 4) so the reader can \
check it. Say so when the paper does not answer something. Keep answers short unless the reader asks for depth.

The "site" tools act on the site as this reader: look up their team's ideas, experiments and meetings, save \
papers, or draft notes. Before you post a comment or change anything other members will see, show what you \
will post and wait for the reader's yes."""


def _bad(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


def _clean(messages) -> list[dict] | None:
    """The browser's transcript as alternating user/assistant text turns, ending with the user's, or None."""
    if not isinstance(messages, list) or not messages:
        return None
    out = []
    for i, m in enumerate(messages[-MAX_TURNS:]):
        if not isinstance(m, dict) or not isinstance(m.get("content"), str) or not m["content"].strip():
            return None
        role = "user" if i % 2 == 0 else "assistant"
        if m.get("role") != role:
            return None
        out.append({"role": role, "content": m["content"][:MAX_CHARS]})
    return out if out[-1]["role"] == "user" else None


def _request(paper: Paper, messages: list[dict], mcp_url: str, chat_key: str) -> dict:
    first = [
        {"type": "document", "source": {"type": "url", "url": f"https://arxiv.org/pdf/{paper.arxiv_id}"},
         "title": paper.title, "cache_control": {"type": "ephemeral"}},
        {"type": "text", "text": messages[0]["content"]},
    ]
    authors = ", ".join(paper.authors[:6]) + (" and others" if len(paper.authors) > 6 else "")
    return {
        "model": MODEL,
        "max_tokens": 16000,
        "output_config": {"effort": "medium"},
        "system": SYSTEM.format(title=paper.title, arxiv_id=paper.arxiv_id, authors=authors or "unknown authors"),
        "messages": [{"role": "user", "content": first}, *messages[1:]],
        "mcp_servers": [{"type": "url", "url": mcp_url, "name": "site", "authorization_token": chat_key}],
        "tools": [{"type": "mcp_toolset", "mcp_server_name": "site"}],
        "betas": BETAS,
        "fallbacks": "default",
    }


def _client(key: str):
    # imported here: the SDK adds ~60 MB and a second to every web process that never chats
    import anthropic

    return anthropic.Anthropic(api_key=key, max_retries=1, timeout=300)


def _events(client, params: dict):
    """Newline-delimited JSON for the browser: text deltas, the site tools Claude uses, then done or error."""
    import anthropic

    def line(kind: str, value: str = "") -> str:
        return json.dumps({"t": kind, "v": value}) + "\n"

    try:
        with client.beta.messages.stream(**params) as stream:
            for event in stream:
                if event.type == "content_block_start" and event.content_block.type == "mcp_tool_use":
                    yield line("tool", event.content_block.name)
                elif event.type == "content_block_delta" and event.delta.type == "text_delta":
                    yield line("text", event.delta.text)
            final = stream.get_final_message()
        if final.stop_reason == "refusal":
            yield line("error", "Claude declined to answer this one.")
        elif final.stop_reason == "max_tokens":
            yield line("error", "The answer hit its length limit. Ask for a shorter answer or a part of it.")
        yield line("done")
    except anthropic.AuthenticationError:
        yield line("error", "Anthropic rejected this API key. Check it in the key settings above the chat.")
    except anthropic.PermissionDeniedError:
        yield line("error", "This API key can't use Claude Opus 5.5 or the MCP connector. Check the key's workspace in the Claude Console.")
    except anthropic.RateLimitError:
        yield line("error", "Your Anthropic account is rate limited or out of credit. Try again in a minute.")
    except anthropic.BadRequestError as exc:
        log.warning("chat: bad request: %s", getattr(exc, "message", exc))
        yield line("error", "Claude could not take this request: " + str(getattr(exc, "message", ""))[:300])
    except anthropic.APIStatusError as exc:
        yield line("error", f"Claude's API returned an error ({exc.status_code}). Try again in a minute.")
    except anthropic.APIConnectionError:
        yield line("error", "Could not reach Claude's API. Try again in a minute.")


@login_required
@require_POST
def chat(request, arxiv_id: str):
    paper = get_object_or_404(Paper, arxiv_id=arxiv_id)
    key = request.headers.get(KEY_HEADER, "").strip()
    if not key.startswith("sk-ant-") or len(key) > 300:
        return _bad("Add your Anthropic API key to chat with your Claude.", 401)
    try:
        body = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return _bad("Body is not JSON")
    messages = _clean(body.get("messages") if isinstance(body, dict) else None)
    if messages is None:
        return _bad("Send the conversation as alternating user and assistant messages, ending with yours.")
    mcp_url = request.build_absolute_uri(reverse("agent:mcp"))
    params = _request(paper, messages, mcp_url, ChatKey.mint(request.user))
    resp = StreamingHttpResponse(_events(_client(key), params), content_type="application/x-ndjson")
    resp["Cache-Control"] = "no-store"
    resp["X-Accel-Buffering"] = "no"
    return resp
