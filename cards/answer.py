"""Answer a reader's question from the paper's own text. Runs in the background worker (django-q)."""

import logging

from llm.base import LLMError, LLMQuotaExhausted
from llm.factory import get_llm
from llm.retry import with_retry
from papers import pdf_text
from papers.localfile import local_path

from .models import Question
from .prompts import ANSWER_PROMPT, ANSWER_SCHEMA, page_marked_text

log = logging.getLogger(__name__)

RETRY_LATER = "The model could not answer just now. Try again in a minute."
QUOTA_SPENT = ("The site's free AI quota for today is used up, so Quick answer is off until tomorrow. "
               "Pick \"Open in Claude\" instead: it uses your own Claude plan.")


def answer_question(question_id: int) -> None:
    # Claim it in one UPDATE: a second worker that got the same job changes no row and stops.
    if not Question.objects.filter(pk=question_id, status="pending").update(status="answering"):
        return
    q = Question.objects.select_related("paper").get(pk=question_id)
    paper = q.paper
    try:
        with local_path(paper.pdf_file) as path:
            pages = pdf_text.extract(path)
    except pdf_text.NoTextLayer as exc:
        _fail(q, str(exc))
        return
    except Exception:
        log.exception("Could not read the PDF of %s for question %s", paper.arxiv_id, q.pk)
        _fail(q, "The paper's PDF could not be read. Try again later.")
        return
    earlier = (Question.objects.filter(user=q.user, paper=paper, status="done").exclude(answer=[])
               .exclude(pk=q.pk).order_by("-created_at")[:3])
    history = "\n".join(f"Q: {e.text}\nA: {' '.join(p['text'] for p in e.answer)}" for e in reversed(earlier)) or "(none)"
    prompt = ANSWER_PROMPT.format(history=history, question=q.text)
    llm = get_llm()
    try:
        out = with_retry(lambda: llm.complete_json(prompt, ANSWER_SCHEMA, pdf_text=page_marked_text(pages)), schema=ANSWER_SCHEMA)
    except LLMQuotaExhausted as exc:
        log.warning("Answer skipped for %s, daily quota used up: %s", paper.arxiv_id, str(exc)[:200])
        _fail(q, QUOTA_SPENT)
        return
    except LLMError as exc:
        log.warning("Answer failed for %s: %s", paper.arxiv_id, exc)
        _fail(q, RETRY_LATER)
        return
    n = len(pages)
    q.found_in_paper = bool(out.get("found_in_paper"))
    q.answer = [
        {"text": p["text"], "source_page": p.get("source_page") if isinstance(p.get("source_page"), int) and 1 <= p["source_page"] <= n else None}
        for p in out["answer"] if p.get("text")
    ]
    q.status = "done"
    q.save(update_fields=["found_in_paper", "answer", "status"])


def _fail(q: Question, message: str) -> None:
    q.error = message[:300]
    q.status = "failed"
    q.save(update_fields=["error", "status"])
