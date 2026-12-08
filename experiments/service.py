import math
from datetime import datetime

from django.db import transaction
from django.utils.dateparse import parse_datetime

from ideas.models import Idea

from .charts import downsample
from .models import RUN_STATUS, Experiment

MAX_METRICS = 50
STATUSES = {s for s, _ in RUN_STATUS}


class BadPayload(ValueError):
    pass


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _when(v) -> datetime | None:
    if not v:
        return None
    d = parse_datetime(str(v))
    if d is None:
        raise BadPayload(f"Not a date and time: {v!r}")
    return d


def clean(payload: dict, team) -> dict:
    """Check what the agent sent and shape it for the model. Raises BadPayload with a reason."""
    if not isinstance(payload, dict):
        raise BadPayload("Send a JSON object")
    run_key = str(payload.get("run_key", "")).strip()[:200]
    name = str(payload.get("name", "")).strip()[:200]
    if not run_key or not name:
        raise BadPayload("run_key and name are required")
    status = payload.get("run_status", "unknown")
    if status not in STATUSES:
        raise BadPayload(f"run_status must be one of {sorted(STATUSES)}")
    config = payload.get("config") or {}
    if not isinstance(config, dict):
        raise BadPayload("config must be an object")
    metrics_in = payload.get("metrics") or {}
    curves_in = payload.get("curves") or {}
    if not isinstance(metrics_in, dict) or not isinstance(curves_in, dict):
        raise BadPayload("metrics and curves must be objects")
    metrics = {str(k)[:80]: _num(v) for k, v in list(metrics_in.items())[:MAX_METRICS] if _num(v) is not None}
    curves = {}
    for k, pts in list(curves_in.items())[:MAX_METRICS]:
        if not isinstance(pts, list):
            raise BadPayload(f"curve {k!r} must be a list of [step, value]")
        good = []
        for p in pts:
            if isinstance(p, (list, tuple)) and len(p) == 2 and _num(p[0]) is not None and _num(p[1]) is not None:
                good.append([_num(p[0]), _num(p[1])])
        if good:
            curves[str(k)[:80]] = downsample(sorted(good), Experiment.MAX_POINTS)
    idea = None
    if payload.get("idea"):
        idea = Idea.objects.filter(team=team, pk=payload["idea"]).first()
        if idea is None:
            raise BadPayload("No such idea in this team")
    return {
        "run_key": run_key, "name": name, "run_status": status, "config": config, "metrics": metrics,
        "curves": curves, "idea": idea, "summary": str(payload.get("summary", ""))[:20000],
        "source": str(payload.get("source", ""))[:300],
        "started_at": _when(payload.get("started_at")), "finished_at": _when(payload.get("finished_at")),
    }


@transaction.atomic
def upsert(team, user, payload: dict) -> tuple[Experiment, bool]:
    data = clean(payload, team)
    run_key = data.pop("run_key")
    exp, created = Experiment.objects.update_or_create(team=team, uploaded_by=user, run_key=run_key, defaults=data)
    if data["idea"] and data["idea"].status == "new":
        data["idea"].move_to("testing")
    return exp, created


def compare_table(experiments: list[Experiment]) -> dict:
    """Rows of metrics and of config values that differ between the runs."""
    metric_names = sorted({k for e in experiments for k in e.metrics})
    flat = [_flatten(e.config) for e in experiments]
    keys = sorted({k for f in flat for k in f})
    differing = [k for k in keys if len({repr(f.get(k)) for f in flat}) > 1]
    return {
        "metrics": [{"name": m, "values": [e.metrics.get(m) for e in experiments]} for m in metric_names],
        "config": [{"name": k, "values": [f.get(k, "") for f in flat]} for k in differing],
        "same_config": len(keys) - len(differing),
    }


def _flatten(d: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        else:
            out[key] = v
    return out
