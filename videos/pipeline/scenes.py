"""Manim Community scenes, one per scene kind. Text only (no LaTeX), so no TeX install is needed."""
import shutil
import tempfile
import textwrap
from pathlib import Path

BG = "#101826"
INK = "#F2F4F8"
QUIET = "#9AA5B8"
ACCENT = "#3DD6C6"
BOX = "#2A3A55"
FONT_SIZE = 30


def _wrap(text: str, width: int = 48) -> str:
    return "\n".join(textwrap.wrap(text, width)) or " "


def _build_classes():
    from manim import (
        DOWN, LEFT, RIGHT, UP, Arrow, Create, FadeIn, FadeOut, Indicate, RoundedRectangle, Scene, Text,
        Transform, VGroup, Write,
    )

    class Base(Scene):
        data: dict = {}
        target_s: float = 4.0

        def setup(self):
            self.camera.background_color = BG

        def finish(self, used: float) -> None:
            self.wait(max(0.1, self.target_s - used))

        def fit(self, mob, width=12.5):
            if mob.width > width:
                mob.scale_to_fit_width(width)
            return mob

    class TitleScene(Base):
        def construct(self):
            title = self.fit(Text(_wrap(self.data["title"], 36), font_size=46, color=INK, weight="BOLD"))
            authors = Text(", ".join(self.data.get("authors", [])), font_size=24, color=QUIET).next_to(title, DOWN, buff=0.5)
            self.play(Write(title), run_time=1.2)
            self.play(FadeIn(authors), run_time=0.6)
            self.finish(1.8)

    class BulletsScene(Base):
        def construct(self):
            heading = Text(self.data["heading"], font_size=38, color=ACCENT, weight="BOLD").to_edge(UP)
            self.play(FadeIn(heading), run_time=0.5)
            items = [Text("• " + _wrap(t, 56), font_size=FONT_SIZE - 4, color=INK, line_spacing=0.8) for t in self.data["items"][:4]]
            used = 0.5
            if items:
                group = self.fit(VGroup(*items).arrange(DOWN, aligned_edge=LEFT, buff=0.35)).next_to(heading, DOWN, buff=0.6)
                if group.height > 5.5:
                    group.scale_to_fit_height(5.5).next_to(heading, DOWN, buff=0.6)
                step = min(1.2, max(0.3, (self.target_s - 1.0) / max(1, len(items)) / 2))
                for item in items:
                    self.play(FadeIn(item, shift=RIGHT * 0.3), run_time=step)
                    used += step
            self.finish(used)

    class BlockDiagramScene(Base):
        def construct(self):
            names = self.data["blocks"] or ["(no components found)"]
            highlight = self.data.get("highlight")
            boxes = []
            for name in names:
                label = Text(_wrap(name, 16), font_size=22, color=INK)
                rect = RoundedRectangle(corner_radius=0.15, width=max(2.4, label.width + 0.5), height=max(1.0, label.height + 0.5),
                                        color=ACCENT if name == highlight else QUIET, fill_color=BOX,
                                        fill_opacity=1 if (highlight is None or name == highlight) else 0.35)
                boxes.append(VGroup(rect, label))
            per_row = 4
            rows = [VGroup(*boxes[i:i + per_row]).arrange(RIGHT, buff=0.7) for i in range(0, len(boxes), per_row)]
            diagram = self.fit(VGroup(*rows).arrange(DOWN, buff=0.9))
            if diagram.height > 6:
                diagram.scale_to_fit_height(6)
            arrows = [Arrow(a.get_right(), b.get_left(), buff=0.1, color=QUIET, stroke_width=3)
                      for row in rows for a, b in zip(row[:-1], row[1:])]
            self.play(*[FadeIn(b) for b in boxes], run_time=1.0)
            if arrows:
                self.play(*[Create(a) for a in arrows], run_time=0.6)
            used = 1.6
            if highlight:
                target = boxes[names.index(highlight)]
                self.play(Indicate(target, color=ACCENT, scale_factor=1.15), run_time=1.0)
                used += 1.0
            self.finish(used)

    class TensorFlowScene(Base):
        def construct(self):
            d = self.data
            title = Text(d["name"], font_size=36, color=ACCENT, weight="BOLD").to_edge(UP)
            block = VGroup(RoundedRectangle(corner_radius=0.2, width=3.6, height=2.0, color=ACCENT, fill_color=BOX, fill_opacity=1),
                           Text(_wrap(d["name"], 14), font_size=24, color=INK))
            src = Text(d["input_shape"], font_size=28, color=INK).next_to(block, LEFT, buff=1.6)
            dst = Text(d["output_shape"], font_size=28, color=INK).next_to(block, RIGHT, buff=1.6)
            diagram = self.fit(VGroup(src, block, dst))
            arrow_in = Arrow(src.get_right(), block.get_left(), buff=0.15, color=QUIET)
            arrow_out = Arrow(block.get_right(), dst.get_left(), buff=0.15, color=QUIET)
            caption_in = Text("input", font_size=20, color=QUIET).next_to(src, DOWN)
            caption_out = Text("output", font_size=20, color=QUIET).next_to(dst, DOWN)
            self.play(FadeIn(title), FadeIn(block), run_time=0.8)
            self.play(Write(src), FadeIn(caption_in), Create(arrow_in), run_time=1.0)
            moving = src.copy().set_color(ACCENT)
            self.play(moving.animate.move_to(block.get_center()).scale(0.6), run_time=0.8)
            self.play(Transform(moving, dst.copy().set_color(ACCENT)), Create(arrow_out), run_time=1.0)
            self.play(FadeIn(dst), FadeIn(caption_out), FadeOut(moving), run_time=0.5)
            self.finish(4.1)

    return {"title": TitleScene, "bullets": BulletsScene, "block_diagram": BlockDiagramScene, "tensor_flow": TensorFlowScene}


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
