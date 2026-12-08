# Paper Reading Queue: Build Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A working Django website where a reader searches ML papers, queues them, sees an auto-generated card (summary, results, metric explanations) for each, and requests a narrated explainer video in Detailed (default) or High-level mode.

**Architecture:** One Django project (MVC: models / views / templates) with one app per report package. Slow work (paper cards, videos) runs as django-q2 tasks in a separate worker process that uses the same PostgreSQL database as its broker. All LLM calls go through one `LLMService` interface so Gemini, Ollama or a fake can be swapped by an environment variable.

**Tech Stack:** Python 3.12, Django 5.x, HTMX, PostgreSQL 16 (SQLite in dev/tests), django-q2, google-genai SDK, PyMuPDF, Manim Community, Kokoro-82M (`kokoro` package), ffmpeg, pytest + pytest-django.

**Spec:** Paper Reading Queue: System Design Brief — https://claude.ai/artifact/BFsJiepk91Xcc5ekqmeV4v

## Global Constraints

- Everything free to run. The only paid service, the X API, is optional and off by default (`FEED_BACKEND=seed`).
- Secrets only from environment variables, read in `paperqueue/settings.py` via `django-environ`: `GEMINI_API_KEY`, `LLM_BACKEND` (`gemini` | `ollama` | `fake`), `OLLAMA_URL`, `X_BEARER_TOKEN`, `DATABASE_URL`. `.env` is in `.gitignore`; `.env.example` lists the names with empty values. No key in code, fixtures, tests or commits.
- Tests never touch the network: they use `LLM_BACKEND=fake` and recorded fixtures under `tests/fixtures/`.
- Open-access papers only (arXiv). Demo field: machine learning, deep learning, AI.
- Every generated claim (summary sentence, component, result row, metric) stores `source_page: int`; items the LLM returns without a page are dropped, never shown.
- Video modes: `detailed` (default; every component with input/output tensor shapes) and `high_level` (motivation and design). Mode is chosen by the reader, not by expertise.
- One `Video` per (paper, mode); one active `VideoJob` per (paper, mode). Readers share both.
- Queue statuses, exactly: `new`, `skimmed`, `watched`, `done`, `dropped`.
- VideoJob states, exactly: `queued`, `scripting`, `rendering`, `voicing`, `ready`, `failed`.

## Review Focus

1. A scanned PDF with no text layer: the card ends `failed` with "This PDF has no extractable text", no crash. (Task 7)
2. The LLM returns malformed JSON or a 429 rate limit: retried 3 times with backoff, then the card or job is `failed` with a readable error, and the reader can retry. (Task 3, Task 7)
3. Two readers request the same paper and mode at the same moment: exactly one job is created. (Task 8)
4. A theory paper with no results tables: the results tab says "No results tables found in this paper" and shows no numbers. (Task 7)
5. The worker is killed mid-render: a job with no state change for 30 minutes is moved to `failed` by the sweep, so it can be retried. (Task 8)

## Suggested owners

Reassign freely; the split keeps each person in their own apps.

| Person | Tasks | Area |
| --- | --- | --- |
| Lâm | 1, 8, 9, 10 | Scaffold, video jobs and pipeline, job UI and admin |
| An | 3, 7, 12 | LLM layer, paper cards and results, demo data |
| Vinh | 2, 4, 5, 6, 11 | Accounts, paper sources, search, queue, feed |

Task 1 goes first. Then Tasks 2, 3 and 4 can run in parallel; every later task names what it consumes.

## File structure

```
paperqueue/            settings.py, urls.py, q.py (django-q2 config)
accounts/              ExpertiseProfile, signup/profile views
llm/                   base.py (LLMService), gemini.py, ollama.py, fake.py, factory.py, retry.py
papers/                models.py (Paper, Component, ResultTable, Metric), sources/arxiv.py,
                       sources/semantic_scholar.py, pdf_text.py, ranking.py, views.py (search, import)
reading/               QueueItem, queue views
cards/                 build.py (card task), prompts.py, views.py (card, results tab)
videos/                models.py (VideoJob, Video), states.py, service.py (request_video, sweep),
                       pipeline/scene_plan.py, pipeline/scenes.py (Manim), pipeline/voice.py,
                       pipeline/compose.py, tasks.py, views.py, admin.py
feed/                  FeedSource, FeedPost, x_client.py, ranking, management/commands/fetch_feed.py
templates/             base.html + one folder per app
tests/                 mirrors apps; fixtures/ holds recorded arXiv XML, PDFs, LLM JSON
```

---

### Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`, `manage.py`, `paperqueue/{settings,urls,q}.py`, `templates/base.html`, `.env.example`, `.gitignore`, `pytest.ini`, `tests/test_smoke.py`

**Interfaces:**
- Produces: installed apps `accounts, llm, papers, reading, cards, videos, feed, django_q`; `settings.LLM_BACKEND`, `settings.GEMINI_API_KEY`, `settings.OLLAMA_URL`, `settings.FEED_BACKEND`; URL name `home` (redirects to `reading:list` when logged in, else `papers:search`).

- [ ] **Step 1: Write the failing test** `tests/test_smoke.py::test_home_redirects_guest_to_search`: `client.get("/")` → status 302, `Location` ends with `/search/`.
- [ ] **Step 2: Run** `pytest tests/test_smoke.py -v` → FAIL (no project).
- [ ] **Step 3: Create the project** with the files above. `pytest.ini` sets `DJANGO_SETTINGS_MODULE=paperqueue.settings` and env `LLM_BACKEND=fake`. Database from `DATABASE_URL`, defaulting to SQLite. django-q2 `Q_CLUSTER = {"name": "paperqueue", "orm": "default", "workers": 2, "timeout": 1800, "retry": 1900}`.
- [ ] **Step 4: Run** `pytest -v` → PASS.
- [ ] **Step 5: Commit** `feat: scaffold Django project`.

### Task 2: Accounts and expertise profile (UC01, UC02)

**Files:**
- Create: `accounts/{models,views,forms,urls}.py`, `templates/accounts/*.html`, `tests/accounts/test_accounts.py`

**Interfaces:**
- Produces: `ExpertiseProfile(user: OneToOne User, interests: JSONField list[{"field": str, "level": "beginner"|"intermediate"|"expert"}])`, created on signup; `profile.fields() -> set[str]` (lowercased field names). URL names `accounts:signup`, `accounts:profile`; login/logout from `django.contrib.auth.urls`.

- [ ] **Step 1: Write failing tests:** `test_signup_creates_profile` (POST signup → user exists, `user.expertiseprofile.interests == []`); `test_profile_saves_interests` (POST two interests → `fields() == {"computer vision", "llms"}`); `test_profile_requires_login` (guest → 302 to login).
- [ ] **Step 2: Run** `pytest tests/accounts -v` → FAIL.
- [ ] **Step 3: Implement** models, a signup view using `UserCreationForm`, a profile form with a formset of (field, level).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: accounts and expertise profile`.

### Task 3: LLM service layer

**Files:**
- Create: `llm/{base,gemini,ollama,fake,factory,retry}.py`, `tests/llm/test_llm.py`

**Interfaces:**
- Produces:
  - `class LLMService(Protocol)`: `complete_json(prompt: str, schema: dict, *, pdf_text: str | None = None) -> dict` and `complete_text(prompt: str) -> str`.
  - `class LLMError(Exception)`; `class LLMRateLimited(LLMError)`.
  - `get_llm() -> LLMService` picks by `settings.LLM_BACKEND`.
  - `FakeLLM(responses: dict[str, dict | str])`: returns the response whose key is a substring of the prompt; raises `LLMError` when none matches. Tests use `FakeLLM.install(responses)` to make `get_llm()` return it.
  - `with_retry(fn, attempts=3, base_delay=2.0)`: retries on `LLMRateLimited` and on JSON that fails `schema` validation, exponential backoff, then raises `LLMError`.

- [ ] **Step 1: Write failing tests:** `test_factory_returns_fake_in_tests`; `test_fake_matches_prompt_substring`; `test_retry_succeeds_on_third_try` (fake raises `LLMRateLimited` twice, then returns `{"ok": True}`; `time.sleep` patched); `test_retry_gives_up_after_three` → `LLMError`; `test_invalid_json_against_schema_is_retried` (Review Focus 2).
- [ ] **Step 2: Run** `pytest tests/llm -v` → FAIL.
- [ ] **Step 3: Implement.** `GeminiService` uses `google.genai.Client(api_key=settings.GEMINI_API_KEY)` with `response_mime_type="application/json"` and `response_schema=schema`; model name from `settings.GEMINI_MODEL`. Map HTTP 429 to `LLMRateLimited`. `OllamaService` POSTs to `{OLLAMA_URL}/api/chat` with `format=schema`. Validate with `jsonschema`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: pluggable LLM service`.

### Task 4: Paper models and sources

**Files:**
- Create: `papers/models.py`, `papers/sources/{arxiv,semantic_scholar}.py`, `papers/pdf_text.py`, `tests/papers/test_sources.py`, `tests/fixtures/arxiv_search_transformer.xml`, `tests/fixtures/attention.pdf` (1706.03762)

**Interfaces:**
- Produces:
  - `@dataclass PaperMeta(arxiv_id: str, title: str, authors: list[str], abstract: str, pdf_url: str, published: date, categories: list[str])`
  - `Paper(arxiv_id unique, title, authors JSON, abstract, pdf_url, published, categories JSON, pdf_file FileField null, card_status: "none"|"pending"|"ready"|"failed", card_error text, summary JSON null)`; `Paper.from_meta(meta) -> Paper` (get or create by `arxiv_id`).
  - `Component(paper FK, order int, name, description, input_shape str, output_shape str, source_page int)`
  - `ResultTable(paper FK, caption, columns JSON list[str], rows JSON list[list[str]], source_page int)`
  - `Metric(paper FK, name, higher_is_better bool null, explanation, source_page int)`
  - `arxiv.search(query: str, max_results: int = 20) -> list[PaperMeta]`, `arxiv.fetch(arxiv_id: str) -> PaperMeta`, `arxiv.parse_feed(xml: str) -> list[PaperMeta]`
  - `semantic_scholar.search(query: str, limit: int = 20) -> list[PaperMeta]` (only results with an arXiv id)
  - `pdf_text.extract(path: str) -> list[str]` (one string per page); raises `NoTextLayer` when total text < 200 characters.

- [ ] **Step 1: Write failing tests:** `test_parse_feed_reads_ids_titles_and_pdf_urls` (fixture → first item `arxiv_id == "1706.03762"`, `pdf_url` ends `.pdf`); `test_from_meta_is_idempotent`; `test_extract_returns_pages` (attention.pdf → 15 pages, page 1 contains "Attention Is All You Need"); `test_extract_raises_on_image_only_pdf` (fixture made by rendering one page to an image-only PDF; Review Focus 1).
- [ ] **Step 2: Run** `pytest tests/papers -v` → FAIL.
- [ ] **Step 3: Implement** with `httpx` against `http://export.arxiv.org/api/query`, `feedparser` for the Atom XML, `api.semanticscholar.org/graph/v1/paper/search` with `fields=externalIds,title,abstract,authors,year`, and PyMuPDF `page.get_text()`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: paper models and arXiv sources`.

### Task 5: Search and import (UC03, UC04)

**Files:**
- Create: `papers/{ranking,views,urls}.py`, `templates/papers/search.html`, `tests/papers/test_search.py`

**Interfaces:**
- Consumes: `arxiv.search`, `arxiv.fetch`, `Paper.from_meta`, `ExpertiseProfile.fields()`.
- Produces: `rank_papers(metas: list[PaperMeta], fields: set[str]) -> list[PaperMeta]` (stable sort by count of profile fields found in title + abstract, case-insensitive; guests keep arXiv order). URL names `papers:search` (GET `?q=`), `papers:import` (POST `arxiv_url` or `arxiv_id`, login required → calls `reading.add_to_queue`, Task 6).

- [ ] **Step 1: Write failing tests:** `test_rank_puts_matching_fields_first`; `test_rank_keeps_order_for_guest`; `test_search_view_renders_results` (arxiv.search patched to the fixture); `test_import_accepts_abs_and_pdf_urls` (`https://arxiv.org/abs/1706.03762` and `.../pdf/1706.03762v7` both → id `1706.03762`); `test_import_rejects_non_arxiv_url` → form error "Only arXiv links are supported".
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: paper search and import`.

### Task 6: Reading queue (UC06, UC07, UC08)

**Files:**
- Create: `reading/{models,service,views,urls}.py`, `templates/reading/list.html`, `tests/reading/test_queue.py`

**Interfaces:**
- Consumes: `Paper`; `cards.tasks.enqueue_card(paper_id: int) -> None` (Task 7; until then, a stub that sets `card_status="pending"`).
- Produces: `QueueItem(user FK, paper FK, status choices new/skimmed/watched/done/dropped default new, added_at, updated_at)`, unique (user, paper). `add_to_queue(user, meta: PaperMeta) -> QueueItem` (creates Paper, creates item if missing, calls `enqueue_card` when `paper.card_status in ("none", "failed")`). URL names `reading:list` (filters `?status=`, `?q=` on title), `reading:set_status` (POST, HTMX partial).

- [ ] **Step 1: Write failing tests:** `test_add_twice_keeps_one_item`; `test_add_enqueues_card_only_once_per_paper` (two users add the same paper → `enqueue_card` called once); `test_filter_by_status`; `test_set_status_rejects_unknown_value` → 400; `test_user_cannot_see_others_queue`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: reading queue`.

### Task 7: Paper card and results analysis (UC09, UC10)

**Files:**
- Create: `cards/{prompts,build,tasks,views,urls}.py`, `templates/cards/{card,results}.html`, `tests/cards/test_build.py`, `tests/fixtures/llm/card_attention.json`, `tests/fixtures/llm/card_theory_no_results.json`

**Interfaces:**
- Consumes: `pdf_text.extract`, `get_llm`, `with_retry`, paper models.
- Produces: `CARD_SCHEMA` (JSON schema: `summary: [{text, source_page}]`, `motivation: [{text, source_page}]`, `components: [{name, description, input_shape, output_shape, source_page}]`, `results_tables: [{caption, columns, rows, source_page}]`, `metrics: [{name, higher_is_better, explanation, source_page}]`, `analysis: [{text, source_page}]`). `build_card(paper_id: int) -> None` (downloads PDF if missing, extracts text, one `complete_json` call, drops items without `source_page` or with a page outside the PDF, replaces old Components/ResultTables/Metrics in one transaction, sets `card_status`). `enqueue_card(paper_id)` = `django_q.tasks.async_task(build_card, paper_id)`. URL names `cards:card`, `cards:results`.

- [ ] **Step 1: Write failing tests:** `test_build_card_saves_components_with_shapes` (fixture → 6+ components, first has non-empty `input_shape`); `test_items_without_source_page_are_dropped`; `test_page_out_of_range_is_dropped`; `test_no_text_layer_marks_failed_with_message` (Review Focus 1); `test_llm_failure_marks_failed_and_allows_retry` (Review Focus 2); `test_results_tab_empty_state` (theory fixture → page contains "No results tables found in this paper", no `<table>`; Review Focus 4); `test_card_view_shows_page_links` (each item renders `p. N`).
- [ ] **Step 2: Run** `pytest tests/cards -v` → FAIL.
- [ ] **Step 3: Implement.** The prompt asks for tensor shapes in symbolic form (for example `B × N × d_model`) and for each metric's direction and meaning; pass the full page text with `[page N]` markers so pages can be cited.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: paper card and results analysis`.

### Task 8: Video jobs and state machine (UC11, UC12 model side)

**Files:**
- Create: `videos/{models,states,service}.py`, `tests/videos/test_jobs.py`

**Interfaces:**
- Produces:
  - `VideoJob(paper FK, mode "detailed"|"high_level", state, error text, attempts int, requested_by M2M User, created_at, updated_at)`; DB constraint: unique (paper, mode) where state not in (ready, failed).
  - `Video(paper FK, mode, mp4 FileField, subtitles FileField, duration_s float)`, unique (paper, mode).
  - `TRANSITIONS = {"queued": {"scripting"}, "scripting": {"rendering", "failed"}, "rendering": {"voicing", "failed"}, "voicing": {"ready", "failed"}, "failed": {"queued"}, "ready": set()}`; `advance(job, to: str, error: str = "") -> VideoJob` raises `IllegalTransition`.
  - `request_video(user, paper, mode="detailed") -> Video | VideoJob` (existing Video → return it; active job → add user, return it; else create job in `queued` and `async_task(run_video_job, job.id)`).
  - `retry(job) -> VideoJob` (failed → queued, `attempts += 1`, re-enqueue).
  - `sweep_stale(minutes=30) -> int` (non-terminal jobs with `updated_at` older than that → failed, error "Worker stopped responding"); scheduled every 10 minutes with django-q2 `Schedule`.

- [ ] **Step 1: Write failing tests:** `test_happy_path_transitions`; `test_illegal_transition_raises` (queued → ready); `test_request_returns_existing_video`; `test_concurrent_requests_create_one_job` (two `request_video` calls inside `transaction.atomic` with an `IntegrityError` fallback that re-reads the active job; Review Focus 3); `test_retry_requeues_failed_job`; `test_sweep_fails_stale_rendering_job` (Review Focus 5); `test_default_mode_is_detailed`.
- [ ] **Step 2: Run** `pytest tests/videos/test_jobs.py -v` → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: video job state machine`.

### Task 9: Video pipeline (script, Manim, Kokoro, ffmpeg)

**Files:**
- Create: `videos/pipeline/{scene_plan,scenes,voice,compose}.py`, `videos/tasks.py`, `tests/videos/test_pipeline.py`, `tests/fixtures/llm/scenes_attention_detailed.json`

**Interfaces:**
- Consumes: Task 7 card data (Components with shapes, motivation), `get_llm`, `advance`.
- Produces:
  - `@dataclass Scene(kind: "title"|"bullets"|"block_diagram"|"tensor_flow"|"equation", narration: str, data: dict)`; `SCENE_SCHEMA`.
  - `plan_scenes(paper, mode) -> list[Scene]`. Detailed: title, motivation bullets, one `block_diagram` of all components, then one `tensor_flow` per component (`data = {"name", "input_shape", "output_shape"}`), closing bullets. High-level: title, motivation, one `block_diagram`, closing bullets, no `tensor_flow`.
  - `render_scene(scene, duration_s: float, out_path: Path) -> Path` (one Manim Community `Scene` subclass per kind in `scenes.py`, 1280×720, 30 fps, timed to `duration_s`).
  - `synthesize(text: str, out_path: Path) -> float` (Kokoro `KPipeline(lang_code="a")`, voice `af_heart`, 24 kHz WAV; returns seconds).
  - `compose(clips: list[Path], audios: list[Path], out_path: Path) -> float` (ffmpeg concat; returns total seconds) and SRT subtitles from the narrations and durations.
  - `run_video_job(job_id: int)` = scripting (plan) → voicing each narration first to get durations → rendering each scene to its duration → compose → `Video` saved → ready. (The brief's state order shows voicing after rendering; the code voices first to time the animation. Keep the state names; update the brief's diagram to match during review.)

- [ ] **Step 1: Write failing tests:** `test_detailed_plan_has_tensor_flow_per_component`; `test_high_level_plan_has_no_tensor_flow`; `test_plan_rejects_component_missing_shape_in_detailed` (falls back to `block_diagram` only for that component, narration says shapes were not stated in the paper); `@pytest.mark.slow test_compose_two_silent_clips` (ffmpeg-generated 1 s clips → 2.0 s ± 0.1); `test_run_job_marks_failed_on_exception` (render patched to raise → state failed, error saved).
- [ ] **Step 2: Run** `pytest tests/videos/test_pipeline.py -v -m "not slow"` → FAIL.
- [ ] **Step 3: Implement.** Render scenes in a temp dir per job; store outputs under `MEDIA_ROOT/videos/<paper_id>/<mode>/`.
- [ ] **Step 4: Run** `pytest tests/videos -v` (slow included, needs ffmpeg) → PASS. Then render one real Detailed video for 1706.03762 with `LLM_BACKEND=gemini` and watch it.
- [ ] **Step 5: Commit** `feat: explainer video pipeline`.

### Task 10: Video UI, job status and admin (UC11–UC15 UI)

**Files:**
- Create: `videos/{views,urls,admin}.py`, `templates/videos/{player,job_status}.html`, `feed/admin.py`, `tests/videos/test_views.py`

**Interfaces:**
- Consumes: `request_video`, `retry`, models from Task 8.
- Produces: URL names `videos:request` (POST `mode`, default `detailed`), `videos:status` (HTMX partial, `hx-trigger="every 3s"` while non-terminal, stops at ready/failed), `videos:player` (MP4 + subtitles track + component list linking to timestamps). Admin: `VideoJobAdmin` with list filter on state and a "Retry selected jobs" action; `FeedSourceAdmin`.

- [ ] **Step 1: Write failing tests:** `test_request_defaults_to_detailed`; `test_status_partial_stops_polling_when_ready` (no `hx-trigger` in response); `test_failed_status_shows_error_and_retry_button`; `test_admin_retry_action_requeues`; `test_guest_cannot_request_video` → redirect to login.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: video player, job status and admin`.

### Task 11: Daily feed (UC05, UC14; stretch)

**Files:**
- Create: `feed/{models,x_client,ranking,views,urls}.py`, `feed/management/commands/fetch_feed.py`, `feed/fixtures/seed_posts.json`, `tests/feed/test_feed.py`

**Interfaces:**
- Produces: `FeedSource(handle unique, field, active bool)`, `FeedPost(source FK, post_id unique, text, url, posted_at, arxiv_id null)`. `x_client.fetch_recent(handles: list[str], since: datetime) -> list[dict]` (X API v2 recent search `from:a OR from:b`, max 100 per call; only when `FEED_BACKEND=x`). `fetch_feed` command: one shared fetch, dedupes by `post_id`, extracts arXiv ids from links. `rank_posts(posts, fields: set[str]) -> list[FeedPost]` (source field in profile first, then newest). URL name `feed:today`; each post with an arXiv id gets an "Add to queue" button.

- [ ] **Step 1: Write failing tests:** `test_seed_backend_loads_fixture_without_network`; `test_fetch_dedupes_posts`; `test_extracts_arxiv_id_from_link`; `test_rank_puts_profile_fields_first`; `test_add_to_queue_from_post`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: daily feed with seed backend`.

### Task 12: Demo data and run guide

**Files:**
- Create: `papers/management/commands/seed_demo.py`, `README.md`, `tests/test_seed_demo.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `seed_demo` command: demo reader `demo` / password printed once to the console, five papers queued (1706.03762 Transformer, 1512.03385 ResNet, 2010.11929 ViT, 2106.09685 LoRA, 2006.11239 DDPM), cards built, and `--videos` to pre-render Detailed videos as the demo fallback.

- [ ] **Step 1: Write failing test** `test_seed_demo_creates_five_queue_items` (fake LLM, arXiv patched).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** README covers: install (`uv sync`, ffmpeg), `.env` from `.env.example`, getting a Gemini key in AI Studio, `python manage.py migrate`, `python manage.py qcluster` in a second terminal, `seed_demo`. **Step 4: Run** `pytest -v -m "not slow"` → all PASS.
- [ ] **Step 5: Commit** `chore: demo seed and run guide`.
