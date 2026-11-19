"""Drawing toolkit on top of Raylib: text, shapes and colors."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional, Tuple

from colors import RGB

Rect = Tuple[float, float, float, float]

FONT_REGULAR: Tuple[str, ...] = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/ubuntu/Ubuntu-R.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
)
FONT_BOLD: Tuple[str, ...] = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/ubuntu/Ubuntu-B.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
)
FONT_SIZE = 48
TEXT_SPACING = 0.4


def inside(rect: Rect, x: float, y: float) -> bool:
    """Return whether a point lies in a rectangle."""
    return (rect[0] <= x <= rect[0] + rect[2]
            and rect[1] <= y <= rect[1] + rect[3])


class Painter:
    """Small drawing helpers shared by every part of the window."""

    def __init__(self) -> None:
        """Create a painter; call ``attach`` once Raylib is loaded."""
        self._rl: Any = None
        self._fonts: Dict[str, Any] = {}

    def attach(self, rl: Any) -> None:
        """Bind the painter to the imported Raylib module."""
        self._rl = rl

    def load_fonts(self) -> None:
        """Load a system TrueType font, falling back to Raylib's own."""
        rl = self._rl
        regular = self._try_font(FONT_REGULAR)
        bold = self._try_font(FONT_BOLD)
        default = rl.get_font_default()
        self._fonts = {
            "regular": regular or default,
            "bold": bold or regular or default,
            "owned": [f for f in (regular, bold) if f is not None],
        }

    def _try_font(self, candidates: Tuple[str, ...]) -> Optional[Any]:
        """Load the first existing font file of ``candidates``."""
        rl = self._rl
        for path in candidates:
            if not os.path.isfile(path):
                continue
            try:
                font = rl.load_font_ex(path, FONT_SIZE, rl.ffi.NULL, 0)
                rl.set_texture_filter(
                    font.texture, rl.TEXTURE_FILTER_BILINEAR
                )
                return font
            except Exception:  # unreadable font: try the next one
                continue
        return None

    def unload_fonts(self) -> None:
        """Free the fonts loaded from files."""
        for font in self._fonts.get("owned", []):
            self._rl.unload_font(font)
        self._fonts = {}

    def col(self, rgb: RGB, alpha: int = 255) -> Any:
        """Build a Raylib color."""
        return self._rl.Color(rgb[0], rgb[1], rgb[2], alpha)

    def vec(self, x: float, y: float) -> Any:
        """Build a Raylib vector."""
        return self._rl.Vector2(x, y)

    def _font(self, bold: bool) -> Any:
        """Pick the regular or bold font."""
        return self._fonts["bold" if bold else "regular"]

    def text_width(self, text: str, size: float, bold: bool = False) -> float:
        """Width in pixels of a text."""
        measured = self._rl.measure_text_ex(
            self._font(bold), text, size, TEXT_SPACING
        )
        return float(measured.x)

    def text(
        self,
        text: str,
        x: float,
        y: float,
        size: float,
        color: RGB,
        align: str = "left",
        bold: bool = False,
        alpha: int = 255,
    ) -> None:
        """Draw text; ``y`` is the top of the line."""
        if align != "left":
            width = self.text_width(text, size, bold)
            x -= width / 2 if align == "center" else width
        self._rl.draw_text_ex(
            self._font(bold), text, self.vec(x, y), size, TEXT_SPACING,
            self.col(color, alpha),
        )

    def round_rect(
        self, rect: Rect, color: RGB, alpha: int = 255, radius: float = 0.25
    ) -> None:
        """Draw a filled rounded rectangle."""
        rec = self._rl.Rectangle(rect[0], rect[1], rect[2], rect[3])
        self._rl.draw_rectangle_rounded(
            rec, radius, 10, self.col(color, alpha)
        )

    def pill(
        self,
        text: str,
        cx: float,
        cy: float,
        fill: RGB,
        color: RGB,
        size: float = 13.0,
    ) -> None:
        """Draw centered text on a rounded badge."""
        width = self.text_width(text, size, True) + size * 1.2
        height = size * 1.6
        self.round_rect((cx - width / 2, cy - height / 2, width, height),
                        fill, 255, 1.0)
        self.text(text, cx, cy - size * 0.58, size, color, "center", True)

    def circle(
        self, x: float, y: float, radius: float, color: RGB, alpha: int = 255
    ) -> None:
        """Draw a filled circle."""
        self._rl.draw_circle_v(
            self.vec(x, y), radius, self.col(color, alpha)
        )

    def line(
        self,
        a: Tuple[float, float],
        b: Tuple[float, float],
        thick: float,
        color: RGB,
        alpha: int = 255,
    ) -> None:
        """Draw a thick line."""
        self._rl.draw_line_ex(
            self.vec(*a), self.vec(*b), thick, self.col(color, alpha)
        )

    @staticmethod
    def mix(a: RGB, b: RGB, ratio: float) -> RGB:
        """Blend two colors (ratio 0 gives ``a``, 1 gives ``b``)."""
        return (
            int(a[0] + (b[0] - a[0]) * ratio),
            int(a[1] + (b[1] - a[1]) * ratio),
            int(a[2] + (b[2] - a[2]) * ratio),
        )

    def rect_fill(
        self, x: float, y: float, w: float, h: float, color: RGB
    ) -> None:
        """Draw a plain filled rectangle."""
        self._rl.draw_rectangle_rec(self._rl.Rectangle(x, y, w, h),
                                    self.col(color))

    def triangle(
        self, x: float, y: float, size: float, direction: int, color: RGB
    ) -> None:
        """Draw a triangle pointing right (1) or left (-1)."""
        tip = self.vec(x + direction * size, y)
        top = self.vec(x, y - size * 0.95)
        bottom = self.vec(x, y + size * 0.95)
        if direction > 0:
            self._rl.draw_triangle(top, bottom, tip, self.col(color))
        else:
            self._rl.draw_triangle(tip, bottom, top, self.col(color))

    def fit_text(
        self, text: str, size: float, max_width: float, bold: bool = False
    ) -> Tuple[str, float]:
        """Shrink, then truncate a text so it fits ``max_width`` pixels."""
        while size > 10 and self.text_width(text, size, bold) > max_width:
            size -= 1
        while len(text) > 3 and self.text_width(text, size, bold) > (
            max_width
        ):
            text = text[:-1]
            if self.text_width(text + "..", size, bold) <= max_width:
                return (text + "..", size)
        return (text, size)
