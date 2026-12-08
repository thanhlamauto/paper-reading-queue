# Layerwise

A website that helps you get through many research papers. Every paper you queue gets a **card** (summary, components with tensor shapes, results tables, what each metric means, a short analysis, each line linked to its page). For the papers worth more time, it makes a narrated **explainer video**: *Detailed* (default, every component with its layer dimensions) or *High-level* (motivation and design).

Course project for System Analysis and Design (IT3120E). Design brief: see the project's Claude Doc; build plan: [`docs/plans/2026-12-03-build-plan.md`](docs/plans/2026-12-03-build-plan.md).

## What runs where

| Part | Tech | Notes |
| --- | --- | --- |
| Website (MVC) | Django + HTMX templates | `accounts`, `papers`, `reading`, `cards`, `videos`, `feed` apps |
| Background jobs | django-q2, database as broker | `python manage.py qcluster` |
| AI model | Gemini API (free tier or AI Pro/Ultra credits), or Ollama | one `LLMService` interface in `llm/` |
| Papers | arXiv API, PyMuPDF | open-access PDFs only |
| Videos | Manim Community + Kokoro-82M voice + ffmpeg | CPU is enough; a 1-minute video renders in about 30 s on 4 cores |
| Daily feed | sample posts, or the paid X API | `FEED_BACKEND=seed` by default |

## Setup

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), and ffmpeg.

```bash
uv sync                      # website + tests
uv sync --extra render --extra voice   # + Manim and Kokoro for real videos
cp .env.example .env         # then fill it in (never commit .env)
uv run python manage.py migrate
uv run python manage.py createsuperuser    # admin account for /admin
```

Linux only: Manim needs `sudo apt install libpango1.0-dev pkg-config` before `uv sync --extra render`. macOS and Windows get prebuilt wheels. On Linux, install CPU-only torch first (`uv pip install torch --index-url https://download.pytorch.org/whl/cpu`) so the voice extra does not pull CUDA.

### Gemini API key

1. Open [Google AI Studio](https://aistudio.google.com/), create an API key.
2. Google AI Pro / Ultra subscribers can claim monthly Cloud credits for the Gemini API in AI Studio ([guide](https://aistudio.google.com/learn/claim-google-ai-plan-credits-in-ai-studio)). The free tier also works, with daily limits.
3. Put it in `.env`: `GEMINI_API_KEY=...` and `LLM_BACKEND=gemini`.

No key? Run a local model with [Ollama](https://ollama.com/) and set `LLM_BACKEND=ollama`.

## Run it

Two terminals:

```bash
uv run python manage.py runserver     # the website, http://127.0.0.1:8000
uv run python manage.py qcluster      # the worker: builds cards and videos
```

Demo data (a `demo` reader with five ML papers queued; the password is printed once):

```bash
uv run python manage.py seed_demo            # queue papers; the worker builds cards
uv run python manage.py seed_demo --now      # build the cards right here
uv run python manage.py seed_demo --videos   # also pre-render Detailed videos (backup for the live demo)
```

Admin (`/admin`): retry failed video jobs, manage X accounts for the feed.

## Run everything with Docker, and share a public link

Needs [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker on Linux) and a `.env` file with at least `SECRET_KEY` and `GEMINI_API_KEY`.

```bash
docker compose up -d --build                          # website, worker and Postgres; http://localhost:8000
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_demo    # demo reader + 5 papers
docker compose --profile share up -d                  # free public https link through Cloudflare
docker compose logs tunnel | grep trycloudflare.com   # prints the link
```

The link works while the computer runs the app, and changes each time the tunnel restarts. The first video takes longer because the voice model (about 330 MB) downloads once.

## Put it online (Google Cloud VM)

In [Google Cloud Shell](https://shell.cloud.google.com), clone this repo, select your project (`gcloud config set project ID`), then:

```bash
bash deploy/gcp/deploy.sh
```

It creates an e2-medium VM in Singapore, starts everything with HTTPS at `https://<ip>.sslip.io`, seeds the demo reader, and asks for your Gemini key with hidden input (it goes only to the VM's `.env`). Stop the VM when you don't need it to save credits: `gcloud compute instances stop paper-queue --zone asia-southeast1-b`.

## Overview videos with your own Claude

With `VIDEO_BACKEND=skill`, the site doesn't render videos itself. Each reader connects their own Claude, the way
OpenResearch-style tools do: on **Connect your Claude** (`/videos/connect/`) they make a key, then run a small agent on
their own computer that is signed in to their Claude Code. The agent takes the videos that reader asked for, makes each
one with the [explainer-video](https://github.com/manoletre/explainer-video) skill (script, Remotion or Manim
animation, Kokoro voice timed to the words), and uploads the MP4, subtitles and chapters.

On the reader's computer, once:

```bash
brew install ffmpeg uv node                       # or the Linux equivalents
git clone https://github.com/manoletre/explainer-video ~/.claude/skills/explainer-video   # then its own setup step
curl -O <site>/videos/agent/video_agent.py         # or tools/video_agent.py from this repo
LAYERWISE_URL=<site> VIDEO_AGENT_TOKEN=<key> python3 video_agent.py
```

A video takes 15 to 30 minutes and uses the reader's Claude plan. The agent runs `claude -p` with the tools Read, Write,
Edit, Glob, Grep, WebFetch, Skill and Bash, inside its own folder (`~/layerwise-video-jobs`). Jobs that stop
reporting for 2 hours are marked failed and can be retried. With `VIDEO_BACKEND=pipeline` (the default) the worker
makes the videos itself with Manim, as before.

## Tests

```bash
uv run pytest -m "not slow"   # fast, offline: fake AI model, silent voice
uv run pytest                 # also runs the ffmpeg test
```

Tests never call the network: they use `LLM_BACKEND=fake` and fixtures in `tests/fixtures/`.

## Settings (`.env`)

| Name | Default | Meaning |
| --- | --- | --- |
| `LLM_BACKEND` | `gemini` | `gemini`, `ollama` or `fake` |
| `GEMINI_API_KEY` | empty | from AI Studio |
| `GEMINI_MODEL` | `gemini-3.5-flash` | any Gemini model your key can use |
| `VIDEO_BACKEND` | `pipeline` | `pipeline` (the worker renders with Manim) or `skill` (each reader's own Claude makes videos; see above) |
| `VOICE_BACKEND` | `kokoro` | `kokoro` (local voice) or `silent` (timed silence, no model download) |
| `FEED_BACKEND` | `seed` | `seed` (sample posts) or `x` (paid X API, needs `X_BEARER_TOKEN`) |
| `OPENALEX_API_KEY` | empty | Optional free key for OpenAlex search; works without one for light use |
| `SEMANTIC_SCHOLAR_API_KEY` | empty | Optional free key; without it Semantic Scholar is often rate-limited and search uses the other two engines |
| `DATABASE_URL` | SQLite | e.g. `postgres://user:pass@localhost/paperqueue` |
