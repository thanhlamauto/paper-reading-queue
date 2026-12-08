"""Turns a paper card into a list of scenes, then asks the LLM to narrate them.

The structure comes from the card, not from the LLM, so a video can only show what the card holds.
"""
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from llm.base import LLMError
from llm.factory import get_llm
from llm.retry import with_retry
from papers import figures as paper_figures
from papers.localfile import local_path
from papers.models import Paper

log = logging.getLogger(__name__)
NO_SHAPES = "The paper does not state the tensor shapes for this block."


@dataclass
class Scene:
    kind: str  # title | figure | statement | block_diagram | tensor_flow | chart | recap
    title: str  # chapter name shown in the player
    data: dict = field(default_factory=dict)
    narration: str = ""


NARRATION_SCHEMA = {
    "type": "object",
    "properties": {
        "narrations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"scene": {"type": "integer"}, "text": {"type": "string"}, "on_screen": {"type": "string"}},
                "required": ["scene", "text"],
            },
        }
    },
    "required": ["narrations"],
}

NARRATION_PROMPT = """Write the narration for an explainer video about the paper "{title}".
Mode: {mode}. {mode_hint}
The video is visual: it shows the paper's own figures, an animated diagram of the architecture, tensors changing shape,
and a bar chart of the results. The facts for each scene are below. For each scene write 1 to 3 spoken sentences that
explain what the viewer is looking at (refer to the figure, the bars, the tensor). Use only the facts given.
Speak shapes aloud plainly, for example "B by N by 512".
For "statement" and "recap" scenes also give on_screen: at most 6 words shown large on screen. Otherwise leave it out.
Return JSON {{"narrations": [{{"scene": index, "text": "...", "on_screen": "..."}}]}}.

Scenes:
{scenes}"""

MODE_HINTS = {
    "detailed": "The viewer wants every component, with how tensor shapes change through each layer.",
    "high_level": "The viewer wants the motivation and overall design only, no layer dimensions.",
}


def _texts(paper: Paper, key: str) -> list[str]:
    return [item["text"] for item in (paper.summary or {}).get(key, [])]


MAX_BARS = 8
_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def _number(cell: str) -> float | None:
    m = _NUM.search(cell.replace(",", ""))
    return float(m.group()) if m else None


def results_chart(paper: Paper) -> dict | None:
    """The first results table column with numbers in at least two rows, as bars. The best bar is highlighted."""
    metrics = {m.name.lower(): m.higher_is_better for m in paper.metrics.all()}
    for table in paper.result_tables.all():
        for col in range(1, len(table.columns)):
            bars = []
            for row in table.rows:
                if col < len(row) and (v := _number(row[col])) is not None:
                    bars.append({"label": row[0][:28], "value": v, "text": row[col].strip()[:12]})
            if len(bars) < 2:
                continue
            column = table.columns[col]
            higher = next((hb for name, hb in metrics.items() if name and name in column.lower()), None)
            if higher is None:
                higher = next(iter(metrics.values()), True)
            pick = min if higher is False else max
            if len(bars) > MAX_BARS:
                # Papers list their own method last: keep the last rows, the overall best, then the first baselines.
                best_i = pick(range(len(bars)), key=lambda i: bars[i]["value"])
                keep = set(range(len(bars) - 3, len(bars))) | {best_i}
                keep |= set(range(MAX_BARS - len(keep)))
                bars = [b for i, b in enumerate(bars) if i in keep][:MAX_BARS]
            best = pick(range(len(bars)), key=lambda i: bars[i]["value"])
            return {"metric": column[:40], "caption": table.caption[:90], "bars": bars, "best": best,
                    "higher_is_better": higher is not False}
    return None


def _skeleton(paper: Paper, mode: str, figures: list[dict] | None = None) -> list[Scene]:
    components = list(paper.components.all())
    names = [c.name for c in components]
    figures = list(figures or [])
    motivation = _texts(paper, "motivation")
    scenes = [Scene("title", "Introduction", {"title": paper.title, "authors": paper.authors[:3],
                                               "image": figures[0]["path"] if figures else None})]
    if figures:
        f = figures.pop(0)
        scenes.append(Scene("figure", "Motivation", {**f, "context": " ".join(motivation)}))
    else:
        scenes.append(Scene("statement", "Motivation", {"text": " ".join(motivation)}))
    scenes.append(Scene("block_diagram", "Architecture", {"blocks": names, "shapes": [c.output_shape for c in components]}))
    if mode == "detailed":
        for c in components:
            if c.input_shape and c.output_shape:
                scenes.append(Scene("tensor_flow", c.name, {"name": c.name, "input_shape": c.input_shape, "output_shape": c.output_shape}))
            else:
                scenes.append(Scene("block_diagram", c.name, {"blocks": names, "highlight": c.name}))
        for f in figures[:1]:
            scenes.append(Scene("figure", f["label"] or "From the paper", f))
    chart = results_chart(paper)
    if chart:
        scenes.append(Scene("chart", "Results", chart))
    recap = {"text": " ".join(_texts(paper, "summary"))}
    if chart:
        top = chart["bars"][chart["best"]]
        recap.update(number=top["text"], metric=chart["metric"], label=top["label"])
    scenes.append(Scene("recap", "Takeaways", recap))
    return scenes


def _default_narration(scene: Scene) -> str:
    d = scene.data
    if scene.kind == "title":
        return f"This video explains the paper {d['title']}."
    if scene.kind in ("statement", "recap"):
        return d.get("text") or scene.title
    if scene.kind == "figure":
        return f"{d.get('label') or 'This figure'} from the paper. {d.get('caption', '')}".strip()
    if scene.kind == "chart":
        top = d["bars"][d["best"]]
        return f"On {d['metric']}, {top['label']} scores {top['text']}, the best in this table."
    if scene.kind == "tensor_flow":
        return f"{d['name']} takes a tensor of shape {d['input_shape']} and returns one of shape {d['output_shape']}."
    if d.get("highlight"):
        return f"Next is {d['highlight']}."
    return "The model is built from these blocks: " + ", ".join(d["blocks"]) + "."


def _short(text: str, words: int = 6) -> str:
    parts = text.split()
    return " ".join(parts[:words]) + ("…" if len(parts) > words else "")


def plan_scenes(paper: Paper, mode: str = "high_level", workdir: Path | None = None) -> list[Scene]:
    figures = []
    if workdir and paper.pdf_file:
        try:
            with local_path(paper.pdf_file) as path:
                figures = paper_figures.extract(path, workdir)
        except Exception:  # a video without the paper's figures is still a video
            log.exception("Could not cut figures out of %s", paper.arxiv_id)
    scenes = _skeleton(paper, mode, figures)
    facts = []
    for i, s in enumerate(scenes):
        shown = {k: v for k, v in s.data.items() if k not in ("path", "image")}
        facts.append(f"{i}. {s.kind}: {json.dumps(shown, ensure_ascii=False)}")
    prompt = NARRATION_PROMPT.format(title=paper.title, mode=mode, mode_hint=MODE_HINTS[mode], scenes="\n".join(facts))
    try:
        answer = with_retry(lambda: get_llm().complete_json(prompt, NARRATION_SCHEMA), schema=NARRATION_SCHEMA)
        by_index = {n["scene"]: n for n in answer["narrations"]}
    except LLMError:
        by_index = {}
    for i, scene in enumerate(scenes):
        n = by_index.get(i) or {}
        scene.narration = (n.get("text") or "").strip() or _default_narration(scene)
        if scene.kind in ("statement", "recap"):
            words = (n.get("on_screen") or "").strip()
            if not words:  # first sentence of the card, if it is short enough to read at a glance
                first = scene.data.get("text", "").split(". ")[0].rstrip(".")
                words = first if len(first.split()) <= 9 or scene.kind == "statement" else ""
            if not words and scene.kind == "recap" and len(paper.title.split(":")[0].split()) <= 8:
                words = paper.title.split(":")[0]  # short titles ("Attention Is All You Need") make a good last line
            scene.data["on_screen"] = _short(words, 8) if words else ""
        if scene.data.get("highlight") and NO_SHAPES not in scene.narration:
            scene.narration = f"{scene.narration} {NO_SHAPES}"
    return scenes
