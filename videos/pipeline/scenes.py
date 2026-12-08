"""Manim Community scenes, one per scene kind. Pictures first: the paper's figures, the architecture
as an animated chain, tensors as boxes that change shape, results as bars. On-screen words are kept to
labels and a few large words; the narration does the explaining. Text only (no LaTeX), so no TeX install.
"""
import itertools
import math
import re
import shutil
import tempfile
import textwrap
from pathlib import Path

BG = "#0f1724"
INK = "#F2F4F8"
QUIET = "#8C97AB"
ACCENT = "#3DD6C6"  # the tensor colour, as on the website's pipeline
BLUE = "#6E8BFF"
BOX = "#1E2B42"
MONO = "Menlo"


def _wrap(text: str, width: int = 48) -> str:
    return "\n".join(textwrap.wrap(text, width)) or " "


def split_shape(shape: str) -> list[str]:
    """'B x N x 512' -> ['B', 'N', '512']; also takes ×, *, commas and brackets."""
    inner = shape.strip().strip("()[]{} ")
    parts = re.split(r"\s+[xX×]\s+|\s*[×*,]\s*", inner)
    return [p.strip() for p in parts if p.strip()][:5]


def _size(dim: str, lo: float, hi: float) -> float:
    """Box edge length for one dimension: numbers on a log scale, symbols at a middle size."""
    try:
        n = float(dim)
    except ValueError:
        return (lo + hi) / 2
    return max(lo, min(hi, lo + (hi - lo) * math.log2(max(n, 1)) / 12))


def _build_classes():
    from manim import (
        DOWN,
        LEFT,
        ORIGIN,
        RIGHT,
        UL,
        UP,
        UR,
        Arrow,
        Circle,
        Create,
        FadeIn,
        FadeOut,
        GrowFromEdge,
        ImageMobject,
        Indicate,
        LaggedStart,
        Line,
        MoveAlongPath,
        Polygon,
        Rectangle,
        RoundedRectangle,
        Scene,
        Text,
        Transform,
        VGroup,
        Write,
        linear,
    )

    def cuboid(dims: list[str], color: str):
        """A tensor drawn as a box: last dim across, the one before it up, the rest into the page."""
        # Batch and other leading dims always go into the page, so the same letter stays on the same edge.
        w_dim = dims[-1] if dims else "?"
        h_dim = dims[-2] if len(dims) > 2 else None
        d_dims = dims[:-2] if len(dims) > 2 else dims[:-1]
        w, h = _size(w_dim, 0.6, 2.6), (_size(h_dim, 0.6, 2.2) if h_dim else 0.3)
        d = _size(d_dims[-1], 0.25, 0.9) if d_dims else 0.12
        dx, dy = d * 0.8, d * 0.55
        front = Rectangle(width=w, height=h, color=color, fill_color=color, fill_opacity=0.35, stroke_width=2)
        tl, tr, br = front.get_corner(UL), front.get_corner(UR), front.get_corner(RIGHT + DOWN)
        off = RIGHT * dx + UP * dy
        top = Polygon(tl, tr, tr + off, tl + off, color=color, fill_color=color, fill_opacity=0.55, stroke_width=2)
        side = Polygon(tr, br, br + off, tr + off, color=color, fill_color=color, fill_opacity=0.2, stroke_width=2)
        box = VGroup(side, top, front)
        labels = VGroup(Text(w_dim, font=MONO, font_size=22, color=INK).next_to(front, DOWN, buff=0.15))
        if h_dim:
            labels.add(Text(h_dim, font=MONO, font_size=22, color=INK).next_to(front, LEFT, buff=0.15))
        if d_dims:
            labels.add(Text(" × ".join(d_dims), font=MONO, font_size=20, color=QUIET).next_to(top, UP, buff=0.12).shift(RIGHT * dx / 2))
        return VGroup(box, labels)

    class Base(Scene):
        data: dict = {}
        target_s: float = 4.0

        def setup(self):
            self.camera.background_color = BG

        def finish(self, used: float) -> None:
            self.wait(max(0.1, self.target_s - used))

        def fit(self, mob, width=12.5, height=6.2):
            if mob.width > width:
                mob.scale_to_fit_width(width)
            if mob.height > height:
                mob.scale_to_fit_height(height)
            return mob

        def picture(self, path: str, width: float, height: float):
            img = ImageMobject(path)
            img.scale_to_fit_width(width)
            if img.height > height:
                img.scale_to_fit_height(height)
            card = RoundedRectangle(corner_radius=0.12, width=img.width + 0.3, height=img.height + 0.3,
                                    fill_color="#FFFFFF", fill_opacity=1, stroke_width=0)
            img.move_to(card)
            return card, img

    class TitleScene(Base):
        def construct(self):
            image = self.data.get("image")
            width = 6.4 if image else 12
            title = Text(_wrap(self.data["title"], 26 if image else 36), font_size=40, color=INK, weight="BOLD", line_spacing=0.9)
            title = self.fit(title, width=width)
            authors = Text(", ".join(self.data.get("authors", [])), font_size=22, color=QUIET)
            self.fit(authors, width=width)
            text = VGroup(title, authors).arrange(DOWN, aligned_edge=LEFT, buff=0.4)
            if image:
                card, img = self.picture(image, 5.4, 5.2)
                text.to_edge(LEFT, buff=0.8)
                card.to_edge(RIGHT, buff=0.7)
                img.move_to(card)
                self.play(Write(title), FadeIn(card, shift=LEFT * 0.4), FadeIn(img, shift=LEFT * 0.4), run_time=1.4)
            else:
                text.move_to(ORIGIN)
                self.play(Write(title), run_time=1.4)
            self.play(FadeIn(authors), run_time=0.5)
            self.finish(1.9)

    class FigureScene(Base):
        """The paper's own figure, slowly pushed in, with only its label underneath."""

        def construct(self):
            card, img = self.picture(self.data["path"], 11.2, 5.9)
            group = [card, img]
            label = self.data.get("label")
            if label:
                tag = Text(f"{label}, page {self.data.get('page', '')}", font_size=22, color=QUIET).next_to(card, DOWN, buff=0.2)
                group.append(tag)
            self.play(*[FadeIn(m) for m in group], run_time=0.8)
            hold = max(0.5, self.target_s - 0.8)
            self.play(card.animate.scale(1.06), img.animate.scale(1.06), run_time=hold, rate_func=linear)

    class StatementScene(Base):
        """A few large words when the paper has no figure to show."""

        def construct(self):
            words = Text(_wrap(self.data.get("on_screen") or " ", 22), font_size=56, color=INK, weight="BOLD")
            self.fit(words)
            bar = Line(LEFT, RIGHT, color=ACCENT, stroke_width=6).set_width(words.width * 0.3).next_to(words, DOWN, buff=0.4)
            self.play(FadeIn(words, shift=UP * 0.3), run_time=0.8)
            self.play(Create(bar), run_time=0.5)
            self.finish(1.3)

    class BlockDiagramScene(Base):
        """The architecture as a chain of blocks; a tensor travels through it and each block lights up."""

        def construct(self):
            names = self.data["blocks"] or ["(no components found)"]
            shapes = self.data.get("shapes") or []
            highlight = self.data.get("highlight")
            boxes = []
            for name in names:
                label = Text(_wrap(name, 14), font_size=22, color=INK)
                rect = RoundedRectangle(corner_radius=0.15, width=max(2.3, label.width + 0.5), height=max(1.1, label.height + 0.5),
                                        color=BLUE, fill_color=BOX, fill_opacity=1, stroke_width=2)
                boxes.append(VGroup(rect, label))
            per_row = len(boxes) if len(boxes) <= 4 else math.ceil(len(boxes) / 2)
            gap = 1.6 if shapes and not highlight else 0.9
            rows = []
            for r, i in enumerate(range(0, len(boxes), per_row)):
                chunk = boxes[i:i + per_row]
                # snake: every second row runs right to left, so the chain turns down instead of jumping back
                rows.append(VGroup(*(reversed(chunk) if r % 2 else chunk)).arrange(RIGHT, buff=gap))
            diagram = VGroup(*rows).arrange(DOWN, buff=1.3, aligned_edge=RIGHT)
            self.fit(diagram, height=5.6)
            arrows, chips = [], []
            for i, (a, b) in enumerate(itertools.pairwise(boxes)):
                same_row = abs(a.get_center()[1] - b.get_center()[1]) < 0.1
                if not same_row:
                    start, end = a.get_bottom(), b.get_top()
                elif a.get_center()[0] < b.get_center()[0]:
                    start, end = a.get_right(), b.get_left()
                else:
                    start, end = a.get_left(), b.get_right()
                arrow = Arrow(start, end, buff=0.08, color=QUIET, stroke_width=3, max_tip_length_to_length_ratio=0.2)
                arrows.append(arrow)
                if i < len(shapes) and shapes[i] and same_row and not highlight:
                    chip = Text(shapes[i], font=MONO, font_size=20, color=ACCENT)
                    if chip.width > arrow.get_length() * 0.9:
                        chip.scale_to_fit_width(arrow.get_length() * 0.9)
                    chip.next_to(arrow, DOWN, buff=0.12)
                    chips.append(chip)
            self.play(LaggedStart(*[FadeIn(b, shift=UP * 0.2) for b in boxes], lag_ratio=0.25), run_time=1.2)
            self.play(*[Create(a) for a in arrows], *[FadeIn(c) for c in chips], run_time=0.6)
            used = 1.8
            if highlight:
                target = boxes[names.index(highlight)]
                others = [b for b in boxes if b is not target]
                self.play(*[b.animate.set_opacity(0.3) for b in others], target[0].animate.set_stroke(ACCENT, width=4), run_time=0.6)
                self.play(Indicate(target, color=ACCENT, scale_factor=1.12), run_time=1.0)
                used += 1.6
            elif len(boxes) > 1:
                dot = Circle(radius=0.14, color=ACCENT, fill_color=ACCENT, fill_opacity=1).move_to(boxes[0])
                step = min(1.0, max(0.35, (self.target_s - used - 0.6) / len(boxes)))
                self.play(FadeIn(dot), boxes[0][0].animate.set_stroke(ACCENT, width=4), run_time=0.3)
                for a, b in itertools.pairwise(boxes):
                    self.play(MoveAlongPath(dot, Line(a.get_center(), b.get_center())), b[0].animate.set_stroke(ACCENT, width=4),
                              run_time=step, rate_func=linear)
                self.play(FadeOut(dot), run_time=0.3)
                used += 0.6 + step * (len(boxes) - 1)
            self.finish(used)

    class TensorFlowScene(Base):
        """One layer: the input tensor goes in as a box, the layer works, the output box comes out."""

        def construct(self):
            d = self.data
            title = Text(d["name"], font_size=34, color=INK, weight="BOLD").to_edge(UP, buff=0.5)
            self.fit(title, width=11)
            layer = RoundedRectangle(corner_radius=0.2, width=2.6, height=3.0, color=BLUE, fill_color=BOX, fill_opacity=1, stroke_width=3)
            layer_label = Text(_wrap(d["name"], 12), font_size=22, color=INK).move_to(layer)
            block = VGroup(layer, layer_label)
            src = cuboid(split_shape(d["input_shape"]), BLUE)
            dst = cuboid(split_shape(d["output_shape"]), ACCENT)
            row = VGroup(src, block, dst).arrange(RIGHT, buff=1.2).shift(DOWN * 0.3)
            self.fit(row, width=12.6, height=5.2)
            arrow_in = Arrow(src.get_right(), block.get_left(), buff=0.15, color=QUIET, stroke_width=3)
            arrow_out = Arrow(block.get_right(), dst.get_left(), buff=0.15, color=QUIET, stroke_width=3)
            src_text = Text(d["input_shape"], font=MONO, font_size=20, color=QUIET).next_to(src, DOWN, buff=0.5)
            dst_text = Text(d["output_shape"], font=MONO, font_size=20, color=ACCENT).next_to(dst, DOWN, buff=0.5)
            self.play(FadeIn(title), FadeIn(block), run_time=0.7)
            self.play(GrowFromEdge(src, LEFT), FadeIn(src_text), run_time=0.9)
            moving = src[0].copy()
            self.play(Create(arrow_in), moving.animate.move_to(layer).scale(0.35), run_time=0.9)
            self.play(Indicate(layer, color=ACCENT, scale_factor=1.08), FadeOut(moving), run_time=0.8)
            out = dst[0].copy().scale(0.35).move_to(layer)
            self.add(out)
            self.play(Create(arrow_out), Transform(out, dst[0]), run_time=1.0)
            self.play(FadeIn(dst[1]), FadeIn(dst_text), run_time=0.5)
            self.finish(4.8)

    class ChartScene(Base):
        """A results table column as bars, drawn by hand (no LaTeX). The best result is in the tensor colour."""

        def construct(self):
            d = self.data
            bars_data = d["bars"]
            values = [b["value"] for b in bars_data]
            lo, hi = min(0.0, min(values)), max(values)
            span = (hi - lo) or 1.0
            max_h, bar_w = 4.0, min(1.2, 9.5 / len(bars_data) - 0.35)
            heading = Text(d["metric"] + ("  (higher is better)" if d.get("higher_is_better") else "  (lower is better)"),
                           font_size=28, color=INK, weight="BOLD").to_edge(UP, buff=0.45)
            self.fit(heading, width=12)
            base_y = -2.4
            bars, values_t, labels = [], [], []
            for i, b in enumerate(bars_data):
                h = max(0.08, (b["value"] - lo) / span * max_h)
                color = ACCENT if i == d["best"] else BLUE
                rect = Rectangle(width=bar_w, height=h, color=color, fill_color=color, fill_opacity=0.9 if i == d["best"] else 0.45, stroke_width=0)
                rect.move_to([0, base_y + h / 2, 0])
                bars.append(rect)
            row = VGroup(*bars).arrange(RIGHT, buff=0.35, aligned_edge=DOWN)
            row.move_to([0, base_y, 0], aligned_edge=DOWN)
            for i, (rect, b) in enumerate(zip(bars, bars_data, strict=True)):
                values_t.append(Text(b["text"], font=MONO, font_size=20, color=ACCENT if i == d["best"] else INK).next_to(rect, UP, buff=0.1))
                lab = Text(_wrap(b["label"], 12), font_size=16, color=INK if i == d["best"] else QUIET, line_spacing=0.8)
                labels.append(lab)
            shrink = min([1.0] + [(bar_w + 0.3) / lab.width for lab in labels])  # one size for every label
            for rect, lab in zip(bars, labels, strict=True):
                lab.scale(shrink).next_to(rect, DOWN, buff=0.15)
            axis = Line([row.get_left()[0] - 0.3, base_y, 0], [row.get_right()[0] + 0.3, base_y, 0], color=QUIET, stroke_width=2)
            self.play(FadeIn(heading), Create(axis), *[FadeIn(lab) for lab in labels], run_time=0.8)
            self.play(LaggedStart(*[GrowFromEdge(r, DOWN) for r in bars], lag_ratio=0.15), run_time=1.6)
            self.play(*[FadeIn(v) for v in values_t], run_time=0.5)
            self.play(Indicate(bars[d["best"]], color=ACCENT, scale_factor=1.06), run_time=0.8)
            self.finish(3.7)

    class RecapScene(Base):
        """The headline number, large, and a few words."""

        def construct(self):
            d = self.data
            parts = []
            if d.get("number"):
                parts.append(Text(d["number"], font=MONO, font_size=96, color=ACCENT, weight="BOLD"))
                parts.append(Text(f"{d.get('metric', '')}, {d.get('label', '')}", font_size=24, color=QUIET))
            words = d.get("on_screen")
            if words:
                parts.append(Text(_wrap(words, 30), font_size=34, color=INK, weight="BOLD"))
            self.fit(VGroup(*parts).arrange(DOWN, buff=0.45))
            self.play(LaggedStart(*[FadeIn(p, shift=UP * 0.25) for p in parts], lag_ratio=0.35), run_time=1.4)
            self.finish(1.4)

    return {"title": TitleScene, "figure": FigureScene, "statement": StatementScene, "block_diagram": BlockDiagramScene,
            "tensor_flow": TensorFlowScene, "chart": ChartScene, "recap": RecapScene,
            "bullets": StatementScene}


_CLASSES = None


def render_scene(scene, duration_s: float, out_path: Path) -> Path:
    """Render one scene to an MP4 lasting duration_s (1280x720, 30 fps)."""
    global _CLASSES
    from manim import tempconfig

    if _CLASSES is None:
        _CLASSES = _build_classes()
    out_path = Path(out_path)
    cls = type("Rendered", (_CLASSES[scene.kind],), {"data": scene.data, "target_s": max(duration_s, 1.0)})
    with tempfile.TemporaryDirectory() as tmp, tempconfig({
        "media_dir": tmp, "output_file": "scene", "pixel_width": 1280, "pixel_height": 720, "frame_rate": 30,
        "disable_caching": True, "verbosity": "ERROR", "progress_bar": "none", "write_to_movie": True,
    }):
        instance = cls()
        instance.render()
        shutil.move(str(instance.renderer.file_writer.movie_file_path), out_path)
    return out_path
