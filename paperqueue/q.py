"""django-q2 runs background jobs using the same database as its broker.

The worker machine has 512 MB: one worker process at a time, recycled every 20 tasks, so reading a large PDF
can't run it out of memory."""
import os

Q_CLUSTER = {
    "name": "paperqueue",
    "orm": "default",
    "workers": int(os.environ.get("Q_WORKERS", "1")),
    "recycle": 20,
    "timeout": 1200,  # a video can take a while; a stuck card build is caught sooner by papers.sweep
    "retry": 1300,
    "max_attempts": 1,
}
