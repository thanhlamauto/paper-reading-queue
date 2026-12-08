"""Small line charts drawn as SVG on the server: one plot per metric, step on x, value on y."""

import math

# categorical slots 1 to 3 of the validated reference palette (all-pairs safe in light mode)
SERIES = ["#257de0", "#f47230", "#00b894"]
W, H = 520, 220
PAD_L, PAD_R, PAD_T, PAD_B = 56, 16, 14, 30


def _nice(lo: float, hi: float, n: int = 4) -> list[float]:
    if hi <= lo:
        hi = lo + (abs(lo) or 1)
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw), default=10 * mag)
    start = math.floor(lo / step) * step
    ticks, v = [], start
    while True:  # the last tick sits at or above hi, so the line never leaves the plot
        ticks.append(round(v, 10))
        if v >= hi - step * 1e-9:
            return ticks
        v += step


def fmt(v: float, k_from: float = 1e4) -> str:
    """Up to 4 significant digits; thousands and millions as k and M, tiny values in e-notation."""
    if v is None:
        return ""
    if v == 0:
        return "0"
    a = abs(v)
    if a >= 1e6:
        return f"{v / 1e6:.3g}M"
    if a >= k_from:
        return f"{v / 1e3:.3g}k"
    if a < 1e-3:
        return f"{v:.2e}"
    return f"{v:.4g}"


_fmt = fmt


def line_chart(series: list[tuple[str, list[list[float]]]]) -> dict | None:
    """series: [(label, [[step, value], ...])]. Returns everything the template needs, or None if empty."""
    pts = [(s, v) for _, p in series for s, v in p if v is not None and math.isfinite(v)]
    if len(pts) < 2:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    yt = _nice(min(ys), max(ys))
    y0, y1 = yt[0], yt[-1]
    x0, x1 = min(xs), max(xs) if max(xs) > min(xs) else min(xs) + 1
    xt = [t for t in _nice(x0, x1) if x0 <= t <= x1] or [x0, x1]

    def sx(x):
        return PAD_L + (x - x0) / (x1 - x0) * (W - PAD_L - PAD_R)

    def sy(y):
        return H - PAD_B - (y - y0) / ((y1 - y0) or 1) * (H - PAD_T - PAD_B)

    out = []
    for i, (label, p) in enumerate(series):
        good = [(s, v) for s, v in p if v is not None and math.isfinite(v)]
        if not good:
            continue
        d = "M" + " L".join(f"{sx(s):.1f},{sy(v):.1f}" for s, v in good)
        out.append({"label": label, "d": d, "color": SERIES[i % len(SERIES)],
                    "points": [[round(sx(s), 1), round(sy(v), 1), s, _fmt(v)] for s, v in good],
                    "last": _fmt(good[-1][1])})
    return {
        "w": W, "h": H, "series": out,
        "yticks": [{"y": round(sy(t), 1), "label": _fmt(t)} for t in yt],
        "xticks": [{"x": round(sx(t), 1), "label": fmt(t, 1e3)} for t in xt],
        "plot": {"x0": PAD_L, "x1": W - PAD_R, "y0": PAD_T, "y1": H - PAD_B},
    }


def downsample(points: list, limit: int) -> list:
    """Keep at most limit points, evenly spread, always keeping the first and last."""
    if len(points) <= limit:
        return points
    step = (len(points) - 1) / (limit - 1)
    return [points[round(i * step)] for i in range(limit)]
