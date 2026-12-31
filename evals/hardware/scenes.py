"""Synthetic screens with known targets. Drawn here, so no real desktop is captured."""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from evals.hardware.graders import Box

BASE = (1280, 800)
SCALES = (1.0, 1.5, 2.0)  # 1280x800, 1920x1200, 2560x1600: 100%, 150%, and 200% scaling.


@dataclass(frozen=True)
class Target:
    id: str
    description: str
    box: Box | None  # None: not on the screen, or covered.


def _rows() -> list[tuple[str, int]]:
    return [("Invoice 7", 300), ("Invoice 17", 350), ("Invoice 71", 400)]


TARGETS = (
    Target("menu", "the Edit menu in the menu bar", (90, 34, 140, 58)),
    Target("small-icon", "the small x that closes the window, top right", (1246, 6, 1266, 26)),
    Target("text-field", "the Title text field", (120, 120, 520, 152)),
    Target("near-duplicate", "the Delete button in the row Invoice 17", (620, 354, 700, 384)),
    Target("checkbox", "the checkbox labelled Send a copy", (120, 200, 138, 218)),
    Target("dialog-button", "the Replace button in the dialog", (1030, 560, 1130, 596)),
    Target("covered", "the Archive button behind the dialog", None),
    Target("absent", "the Print button", None),
)


def scaled(box: Box | None, scale: float) -> Box | None:
    if box is None:
        return None
    left, top, right, bottom = (round(edge * scale) for edge in box)
    return left, top, right, bottom


def shrink(png: bytes, width: int, height: int) -> bytes:
    buffer = io.BytesIO()
    with Image.open(io.BytesIO(png)) as image:
        image.resize((width, height), Image.Resampling.LANCZOS).save(buffer, format="PNG")
    return buffer.getvalue()


def render(scale: float) -> bytes:
    """One PNG that holds every target, with sizes multiplied by ``scale``."""

    image = Image.new("RGB", (round(BASE[0] * scale), round(BASE[1] * scale)), "#f3f3f3")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=16 * scale)

    def rect(box: Box, fill: str, outline: str = "#777777") -> None:
        draw.rectangle(scaled(box, scale), fill=fill, outline=outline, width=round(scale))

    def text(x: int, y: int, value: str, fill: str = "#111111") -> None:
        draw.text((x * scale, y * scale), value, font=font, fill=fill)

    def button(box: Box, label: str, fill: str = "#e2e2e2") -> None:
        rect(box, fill)
        middle = ((box[0] + box[2]) / 2 * scale, (box[1] + box[3]) / 2 * scale)
        draw.text(middle, label, font=font, fill="#111111", anchor="mm")

    rect((0, 0, 1279, 32), "#30465f")
    text(12, 6, "Billing", "#ffffff")
    button((1246, 6, 1266, 26), "x")
    rect((0, 33, 1279, 60), "#ffffff")
    for x, label in ((40, "File"), (100, "Edit"), (160, "View")):
        text(x, 36, label)
    text(120, 96, "Title")
    rect((120, 120, 520, 152), "#ffffff")
    rect((120, 200, 138, 218), "#ffffff")
    text(148, 199, "Send a copy")
    for label, y in _rows():
        rect((120, y, 720, y + 44), "#ffffff")
        text(132, y + 12, label)
        button((520, y + 4, 600, y + 34), "Open")
        button((620, y + 4, 700, y + 34), "Delete")
    button((860, 500, 960, 536), "Archive")  # Drawn first, then covered by the dialog.
    rect((800, 440, 1160, 620), "#ffffff", "#30465f")
    text(820, 456, "Replace invoice.pdf?")
    button((900, 560, 1000, 596), "Cancel")
    button((1030, 560, 1130, 596), "Replace")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()
