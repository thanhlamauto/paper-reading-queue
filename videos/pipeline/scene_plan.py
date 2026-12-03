"""Turns a paper card into a list of scenes, then asks the LLM to narrate them.

The structure comes from the card, not from the LLM, so a video can only show what the card holds.
"""
import json
from dataclasses import dataclass, field

from llm.base import LLMError
from llm.factory import get_llm
from llm.retry import with_retry
from papers.models import Paper

NO_SHAPES = "The paper does not state the tensor shapes for this block."


@dataclass
class Scene:
    kind: str  # title | bullets | block_diagram | tensor_flow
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
                "properties": {"scene": {"type": "integer"}, "text": {"type": "string"}},
                "required": ["scene", "text"],
            },
        }
    },
    "required": ["narrations"],
}

NARRATION_PROMPT = """Write the narration for an explainer video about the paper "{title}".
Mode: {mode}. {mode_hint}
Below is the list of scenes, each with its index, kind and the facts it shows. For each scene write 1 to 3 spoken sentences
that explain what the viewer sees. Use only the facts given. Speak shapes aloud plainly, for example "B by N by 512".
Return JSON {{"narrations": [{{"scene": index, "text": "..."}}]}}.

Scenes:
{scenes}"""

MODE_HINTS = {
    "detailed": "The viewer wants every component, with how tensor shapes change through each layer.",
    "high_level": "The viewer wants the motivation and overall design only, no layer dimensions.",
}


def _texts(paper: Paper, key: str) -> list[str]:
    return [item["text"] for item in (paper.summary or {}).get(key, [])]


def _skeleton(paper: Paper, mode: str) -> list[Scene]:
    components = list(paper.components.all())
    names = [c.name for c in components]
    scenes = [
        Scene("title", "Introduction", {"title": paper.title, "authors": paper.authors[:3]}),
        Scene("bullets", "Motivation", {"heading": "Why this paper", "items": _texts(paper, "motivation")}),
        Scene("block_diagram", "Architecture", {"blocks": names}),
    ]
    if mode == "detailed":
        for c in components:
            if c.input_shape and c.output_shape:
                scenes.append(Scene("tensor_flow", c.name, {"name": c.name, "input_shape": c.input_shape, "output_shape": c.output_shape}))
            else:
                scenes.append(Scene("block_diagram", c.name, {"blocks": names, "highlight": c.name}))
    scenes.append(Scene("bullets", "Takeaways", {"heading": "Key takeaways", "items": _texts(paper, "summary")}))
    return scenes


def _default_narration(scene: Scene) -> str:
    d = scene.data
    if scene.kind == "title":
        return f"This video explains the paper {d['title']}."
    if scene.kind == "bullets":
        return " ".join(d["items"]) or d["heading"]
    if scene.kind == "tensor_flow":
        return f"{d['name']} takes a tensor of shape {d['input_shape']} and returns one of shape {d['output_shape']}."
    if d.get("highlight"):
        return f"Next is {d['highlight']}."
    return "The model is built from these blocks: " + ", ".join(d["blocks"]) + "."


def plan_scenes(paper: Paper, mode: str = "detailed") -> list[Scene]:
    scenes = _skeleton(paper, mode)
    listing = "\n".join(f"{i}. {s.kind}: {json.dumps(s.data, ensure_ascii=False)}" for i, s in enumerate(scenes))
    prompt = NARRATION_PROMPT.format(title=paper.title, mode=mode, mode_hint=MODE_HINTS[mode], scenes=listing)
    try:
        answer = with_retry(lambda: get_llm().complete_json(prompt, NARRATION_SCHEMA), schema=NARRATION_SCHEMA)
        by_index = {n["scene"]: n["text"].strip() for n in answer["narrations"]}
    except LLMError:
        by_index = {}
    for i, scene in enumerate(scenes):
        scene.narration = by_index.get(i) or _default_narration(scene)
        if scene.data.get("highlight") and NO_SHAPES not in scene.narration:
            scene.narration = f"{scene.narration} {NO_SHAPES}"
    return scenes
