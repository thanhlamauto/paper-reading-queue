"""django-q2 runs background jobs using the same database as its broker."""
Q_CLUSTER = {
    "name": "paperqueue",
    "orm": "default",
    "workers": 2,
    "timeout": 1800,
    "retry": 1900,
    "max_attempts": 1,
}
