FROM python:3.12-slim

# WITH_RENDER=1 lets this machine render videos itself (Manim, ffmpeg, a local voice): the laptop setup.
# The cloud site (fly.toml) builds with WITH_RENDER=0, because there each reader's own Claude makes the
# videos and uploads them (VIDEO_BACKEND=skill).
ARG WITH_RENDER=1
ARG WITH_VOICE=1

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && if [ "$WITH_RENDER" = "1" ]; then \
         apt-get install -y --no-install-recommends libpango1.0-dev libcairo2-dev pkg-config build-essential espeak-ng; \
       fi \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN if [ "$WITH_RENDER" = "1" ]; then uv sync --frozen --no-dev --extra render; else uv sync --frozen --no-dev; fi

# The narration voice. CPU-only torch keeps the image small. WITH_VOICE=0 skips it (VOICE_BACKEND=silent).
RUN if [ "$WITH_RENDER" = "1" ] && [ "$WITH_VOICE" = "1" ]; then \
      uv pip install --python /opt/venv/bin/python torch --index-url https://download.pytorch.org/whl/cpu && \
      uv pip install --python /opt/venv/bin/python "kokoro>=0.9" "soundfile>=0.12"; \
    fi

COPY . .
RUN SECRET_KEY=build-only python manage.py collectstatic --noinput -v0

EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn paperqueue.wsgi -b 0.0.0.0:8000 -k gthread -w 1 --threads 8 --max-requests 2000 --max-requests-jitter 200 --timeout 120 --keep-alive 5"]
