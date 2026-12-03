FROM python:3.12-slim

# ffmpeg joins video clips; pango/cairo let Manim draw text.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg libpango1.0-dev libcairo2-dev pkg-config build-essential espeak-ng \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv

WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra render

# The narration voice. CPU-only torch keeps the image small. Set WITH_VOICE=0 to skip it
# and run with VOICE_BACKEND=silent.
ARG WITH_VOICE=1
RUN if [ "$WITH_VOICE" = "1" ]; then \
      uv pip install --python /opt/venv/bin/python torch --index-url https://download.pytorch.org/whl/cpu && \
      uv pip install --python /opt/venv/bin/python "kokoro>=0.9" "soundfile>=0.12"; \
    fi

COPY . .
RUN SECRET_KEY=build-only python manage.py collectstatic --noinput -v0

EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn paperqueue.wsgi -b 0.0.0.0:8000 -w 2 --timeout 120"]
