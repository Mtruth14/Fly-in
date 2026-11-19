"""Window chrome: title bar, key bar, transport buttons and timeline."""

from __future__ import annotations

from typing import Dict, List, NamedTuple, Tuple

from gui_painter import Painter, Rect, inside
from gui_theme import Theme


class HudState(NamedTuple):
    """Everything the chrome needs to know about the current frame."""

    width: float
    height: float
    mouse: Tuple[float, float]
    time: float
    last: float
    shown: int
    speed: float
    playing: bool
    theme: Theme


class Hud:
    """Draws the fixed parts of the window around the map canvas."""

    HEADER = 60
    KEYBAR = 34
    FOOTER = 122

    KEYS: Tuple[Tuple[str, str], ...] = (
        ("SPACE", "play / pause"), ("LEFT / RIGHT", "step"),
        ("HOME / END", "first / last"), ("UP / DOWN", "speed"),
        ("F", "fit"), ("T", "theme"), ("R", "restart"),
        ("WHEEL", "zoom"), ("DRAG", "pan"), ("ESC", "quit"),
    )

    def __init__(
        self, painter: Painter, title: str, moves_per_turn: List[int]
    ) -> None:
        """Create the chrome.

        Args:
            painter: Shared drawing helpers.
            title: Name shown under the title (the map file).
            moves_per_turn: Number of moves of every turn (timeline bars).
        """
        self._paint = painter
        self._title = title
        self._moves = moves_per_turn
        self._peak = max(moves_per_turn, default=1) or 1

    # ------------------------------------------------------------------
    # Geometry (pure functions of the window size)
    # ------------------------------------------------------------------
    @classmethod
    def canvas_rect(cls, width: float, height: float) -> Rect:
        """Rectangle left for the map between the bars."""
        top = float(cls.HEADER + cls.KEYBAR)
        return (0.0, top, float(width), height - top - cls.FOOTER)

    @classmethod
    def buttons(cls, width: float, height: float) -> Dict[str, Rect]:
        """Rectangles of the footer buttons."""
        top = height - cls.FOOTER + 12
        mid = width / 2
        rects: Dict[str, Rect] = {}
        for name, offset, wide in (
            ("first", -118, 38), ("prev", -76, 38), ("play", -34, 68),
            ("next", 40, 38), ("last", 82, 38),
        ):
            rects[name] = (mid + offset, top, float(wide), 34.0)
        rects["slower"] = (22.0, top, 34.0, 34.0)
        rects["faster"] = (128.0, top, 34.0, 34.0)
        rects["fit"] = (width - 190.0, top, 80.0, 34.0)
        rects["theme"] = (width - 102.0, top, 80.0, 34.0)
        return rects

    @classmethod
    def timeline_rect(cls, width: float, height: float) -> Rect:
        """Rectangle of the clickable timeline."""
        return (22.0, height - cls.FOOTER + 58.0, width - 44.0, 38.0)

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------
    def draw(self, state: HudState) -> None:
        """Draw the header, the key bar and the footer."""
        self._draw_header(state)
        self._draw_keybar(state)
        self._draw_footer(state)

    def _draw_header(self, state: HudState) -> None:
        """Draw the title bar and the status badges."""
        paint, theme, width = self._paint, state.theme, state.width
        paint.round_rect((0.0, 0.0, width, float(self.HEADER)), theme.panel,
                         255, 0.0)
        paint.line((0, self.HEADER), (width, self.HEADER), 1.0, theme.border)
        paint.round_rect((20.0, 14.0, 34.0, 32.0), theme.accent, 255, 0.3)
        paint.text("F", 37.0, 17.0, 24, theme.drone_text, "center", True)
        paint.text("FLY-IN", 66.0, 12.0, 24, theme.text, "left", True)
        paint.text(self._title, 66.0, 38.0, 14, theme.text_dim)
        status = "PLAYING" if state.playing else (
            "FINISHED" if state.time >= state.last else "PAUSED")
        fill = theme.good if state.playing else theme.panel_alt
        ink = theme.drone_text if state.playing else theme.text_dim
        paint.pill(status, width - 236.0, 30.0, fill, ink, 13)
        paint.pill(f"x{state.speed:.1f}", width - 152.0, 30.0,
                   theme.panel_alt, theme.text, 13)
        paint.pill(theme.name.upper(), width - 74.0, 30.0,
                   theme.panel_alt, theme.text_dim, 13)

    def _draw_keybar(self, state: HudState) -> None:
        """Draw the strip that lists the useful keys."""
        paint, theme, width = self._paint, state.theme, state.width
        top = float(self.HEADER)
        paint.round_rect((0.0, top, width, float(self.KEYBAR)),
                         theme.panel_alt, 255, 0.0)
        size = 12.0
        x = 20.0
        for key, label in self.KEYS:
            box = paint.text_width(key, size, True) + 14
            label_width = paint.text_width(label, size)
            if x + box + label_width + 30 > width:
                break
            paint.round_rect((x, top + 7, box, 20.0), theme.panel, 255, 0.35)
            paint.text(key, x + box / 2, top + 11, size, theme.text,
                       "center", True)
            paint.text(label, x + box + 7, top + 11, size, theme.text_dim)
            x += box + 7 + label_width + 22

    def _draw_footer(self, state: HudState) -> None:
        """Draw transport buttons and the timeline."""
        paint, theme = self._paint, state.theme
        top = state.height - self.FOOTER
        paint.round_rect((0.0, top, state.width, float(self.FOOTER)),
                         theme.panel, 255, 0.0)
        paint.line((0, top), (state.width, top), 1.0, theme.border)
        for name, rect in self.buttons(state.width, state.height).items():
            self._draw_button(state, name, rect)
        paint.text(f"x{state.speed:.1f}", 92.0, top + 21, 15, theme.text,
                   "center", True)
        self._draw_timeline(state)

    def _draw_button(self, state: HudState, name: str, rect: Rect) -> None:
        """Draw one footer button with a shape icon."""
        paint, theme = self._paint, state.theme
        hot = inside(rect, *state.mouse)
        fill = theme.border if hot else theme.panel_alt
        if name == "play" and state.playing:
            fill = theme.accent
        paint.round_rect(rect, fill, 255, 0.3)
        x, y, w, h = rect
        cx, cy = x + w / 2, y + h / 2
        ink = theme.text
        if name == "play":
            if state.playing:
                ink = theme.drone_text
                paint.rect_fill(cx - 8, cy - 8, 5, 16, ink)
                paint.rect_fill(cx + 3, cy - 8, 5, 16, ink)
            else:
                paint.triangle(cx - 5, cy, 12, 1, ink)
        elif name in ("next", "last"):
            paint.triangle(cx - 5, cy, 9, 1, ink)
            if name == "last":
                paint.rect_fill(cx + 6, cy - 8, 3, 16, ink)
        elif name in ("prev", "first"):
            paint.triangle(cx + 5, cy, 9, -1, ink)
            if name == "first":
                paint.rect_fill(cx - 9, cy - 8, 3, 16, ink)
        elif name in ("slower", "faster"):
            paint.rect_fill(cx - 7, cy - 1.5, 14, 3, ink)
            if name == "faster":
                paint.rect_fill(cx - 1.5, cy - 7, 3, 14, ink)
        else:
            label = "Fit" if name == "fit" else "Theme"
            paint.text(label, cx, cy - 8, 15, ink, "center", True)

    def _draw_timeline(self, state: HudState) -> None:
        """Draw per-turn activity bars and the playhead."""
        paint, theme = self._paint, state.theme
        left, top, width, height = self.timeline_rect(
            state.width, state.height
        )
        total = len(self._moves)
        paint.round_rect((left, top, width, height), theme.panel_alt, 255,
                         0.2)
        slot = width / max(total, 1)
        for turn, moves in enumerate(self._moves, start=1):
            bar = max(4.0, (height - 10) * moves / self._peak)
            color = theme.accent if turn <= state.shown else theme.border
            paint.round_rect(
                (left + (turn - 1) * slot + slot * 0.18,
                 top + height - 5 - bar, max(slot * 0.64, 1.0), bar),
                color, 255, 0.4,
            )
        head = left + width * (state.time / max(state.last, 1.0))
        paint.line((head, top - 4), (head, top + height + 4), 3.0,
                   theme.link_active)
        paint.text(f"turn {state.shown}/{total}", left, top + height + 5,
                   12, theme.text_dim)
        paint.text("moves per turn", left + width, top + height + 5, 12,
                   theme.text_dim, "right")
