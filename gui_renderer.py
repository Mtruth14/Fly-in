"""Interactive Raylib window replaying a simulation.

The window is split in small modules: ``gui_layout`` (positions),
``gui_painter`` (drawing helpers), ``gui_hud`` (bars and buttons) and
``gui_theme`` (colors). This module holds the state, the input handling
and the drawing of the map itself.
"""

from __future__ import annotations

import colorsys
import importlib
import math
from typing import Any, Dict, NamedTuple, Optional, Tuple

from colors import RGB, resolve_rgb
from graph import Graph
from gui_hud import Hud, HudState
from gui_layout import Pose, SceneLayout
from gui_painter import Painter, Rect, inside
from gui_theme import DARK_THEME, LIGHT_THEME, Theme
from models import FlyInError, Zone
from simulation import SimulationResult


class VisualError(FlyInError):
    """Raised when the graphical backend is unavailable."""


class _View(NamedTuple):
    """Map-to-screen transform and global size factor of one frame."""

    scale: float
    origin_x: float
    origin_y: float
    unit: float


class GraphicalRenderer:
    """Interactive Raylib window replaying the simulation.

    Layout: header, a bar listing the useful keys, the map canvas and
    a footer with transport buttons and a clickable timeline.

    Controls: SPACE play/pause, LEFT/RIGHT step, HOME/END jump,
    UP/DOWN speed, mouse wheel zoom, drag to pan, F fit, T theme,
    R restart, ESC quit. Hover a zone for details.
    """

    WIDTH = 1440
    HEIGHT = 900
    MARGIN = 104
    FPS = 60

    def __init__(
        self,
        graph: Graph,
        result: SimulationResult,
        title: str = "Fly-in",
    ) -> None:
        """Create the renderer (the window opens in ``run``)."""
        self._graph = graph
        self._result = result
        self._title = title
        self._themes = (DARK_THEME, LIGHT_THEME)
        self._theme_index = 0
        self._time = 0.0
        self._speed = 1.5
        self._playing = False
        self._zoom = 1.0
        self._pan = (0.0, 0.0)
        self._drag_canvas = False
        self._drag_timeline = False
        self._rl: Any = None
        self._size = (self.WIDTH, self.HEIGHT)
        self._mouse = (0.0, 0.0)
        self._layout = SceneLayout(graph, result)
        self._paint = Painter()
        self._hud = Hud(
            self._paint, title, [len(moves) for moves in result.turns]
        )

    def run(
        self, screenshot: Optional[str] = None, at_turn: float = 0.0
    ) -> None:
        """Open the window and loop until it is closed.

        Args:
            screenshot: If given, save one frame to this PNG and exit.
            at_turn: Time (in turns) shown in the screenshot.

        Raises:
            VisualError: If Raylib (``pyray``) cannot be imported.
        """
        rl = self._load_backend()
        self._rl = rl
        self._paint.attach(rl)
        rl.set_config_flags(rl.FLAG_MSAA_4X_HINT | rl.FLAG_WINDOW_RESIZABLE)
        rl.init_window(self.WIDTH, self.HEIGHT, f"Fly-in - {self._title}")
        rl.set_window_min_size(960, 620)
        rl.set_target_fps(self.FPS)
        self._paint.load_fonts()
        if screenshot is not None:
            self._time = max(0.0, min(at_turn, self._last()))
        try:
            frames = 0
            while not rl.window_should_close():
                if screenshot is None:
                    self._handle_input()
                    self._advance(rl.get_frame_time())
                self._draw_frame()
                frames += 1
                if screenshot is not None and frames >= 3:
                    image = rl.load_image_from_screen()
                    rl.export_image(image, screenshot)
                    rl.unload_image(image)
                    break
        finally:
            self._paint.unload_fonts()
            rl.close_window()

    def _canvas_rect(self) -> Rect:
        """Rectangle of the map canvas."""
        return Hud.canvas_rect(*self._size)

    def _draw_frame(self) -> None:
        """Draw one complete frame."""
        rl = self._rl
        self._size = (rl.get_screen_width(), rl.get_screen_height())
        theme = self._theme
        view = self._make_view()
        shown = self._shown_turn()
        counts = self._zone_counts(shown)
        usage = self._active_usage()
        rl.begin_drawing()
        rl.clear_background(self._paint.col(theme.background))
        canvas = self._canvas_rect()
        self._paint.round_rect(canvas, theme.canvas, 255, 0.0)
        rl.begin_scissor_mode(
            int(canvas[0]), int(canvas[1]), int(canvas[2]), int(canvas[3])
        )
        self._draw_grid(view, canvas)
        self._draw_links(view, usage)
        for zone in self._graph.zones:
            self._draw_zone(view, zone, counts)
        self._draw_drones(view)
        hovered = self._hovered_zone(view)
        rl.end_scissor_mode()
        self._hud.draw(HudState(
            float(self._size[0]), float(self._size[1]), self._mouse,
            self._time, self._last(), shown, self._speed, self._playing,
            theme,
        ))
        if hovered is not None:
            self._draw_tooltip(hovered, counts)
        rl.end_drawing()

    @property
    def _theme(self) -> Theme:
        """The active color scheme."""
        return self._themes[self._theme_index]

    def _last(self) -> float:
        """Last turn number as a float."""
        return float(self._result.total_turns)

    def _shown_turn(self) -> int:
        """Turn whose state is displayed in counters and lists."""
        return min(int(self._time + 0.5), self._result.total_turns)

    def _drone_color(self, index: int) -> RGB:
        """Distinct, stable color of a drone."""
        red, green, blue = colorsys.hsv_to_rgb(
            (index * 0.61803398875) % 1.0, 0.62, 0.98
        )
        return (int(red * 255), int(green * 255), int(blue * 255))

    def _make_view(self) -> _View:
        """Compute the current map-to-screen transform."""
        cx, cy, cw, ch = self._canvas_rect()
        margin = float(self.MARGIN)
        fit = min(
            max(cw - 2 * margin, 40.0) / self._layout.span[0],
            max(ch - 2 * margin, 40.0) / self._layout.span[1],
        )
        scale = fit * self._zoom
        size_fit = max(0.5, min(1.1, self._layout.min_gap * fit / 82.0))
        unit = max(0.45, min(1.5, size_fit * self._zoom ** 0.55))
        origin_x = cx + cw / 2 + self._pan[0] - self._layout.center[0] * scale
        origin_y = cy + ch / 2 + self._pan[1] + self._layout.center[1] * scale
        return _View(scale, origin_x, origin_y, unit)

    @staticmethod
    def _to_screen(view: _View, x: float, y: float) -> Tuple[float, float]:
        """Convert map coordinates to screen pixels (y axis points up)."""
        return (view.origin_x + x * view.scale,
                view.origin_y - y * view.scale)

    def _handle_input(self) -> None:
        """React to keyboard and mouse."""
        rl = self._rl
        self._size = (rl.get_screen_width(), rl.get_screen_height())
        mouse = rl.get_mouse_position()
        self._mouse = (float(mouse.x), float(mouse.y))
        self._handle_keys()
        mx, my = self._mouse
        wheel = float(rl.get_mouse_wheel_move())
        if wheel != 0.0 and inside(self._canvas_rect(), mx, my):
            self._zoom_at(mx, my, wheel)
        if rl.is_mouse_button_pressed(rl.MOUSE_BUTTON_LEFT):
            self._on_click(mx, my)
        if rl.is_mouse_button_released(rl.MOUSE_BUTTON_LEFT):
            self._drag_canvas = False
            self._drag_timeline = False
        if self._drag_timeline and rl.is_mouse_button_down(
            rl.MOUSE_BUTTON_LEFT
        ):
            self._seek_to_x(mx)
        if self._drag_canvas and rl.is_mouse_button_down(
            rl.MOUSE_BUTTON_LEFT
        ):
            delta = rl.get_mouse_delta()
            self._pan = (self._pan[0] + delta.x, self._pan[1] + delta.y)

    def _handle_keys(self) -> None:
        """Keyboard shortcuts."""
        rl = self._rl
        last = self._last()
        if rl.is_key_pressed(rl.KEY_SPACE):
            self._toggle_play()
        if rl.is_key_pressed(rl.KEY_RIGHT):
            self._step(1)
        if rl.is_key_pressed(rl.KEY_LEFT):
            self._step(-1)
        if rl.is_key_pressed(rl.KEY_HOME):
            self._time, self._playing = 0.0, False
        if rl.is_key_pressed(rl.KEY_END):
            self._time, self._playing = last, False
        if rl.is_key_pressed(rl.KEY_UP):
            self._speed = min(20.0, self._speed * 1.5)
        if rl.is_key_pressed(rl.KEY_DOWN):
            self._speed = max(0.1, self._speed / 1.5)
        if rl.is_key_pressed(rl.KEY_F):
            self._zoom, self._pan = 1.0, (0.0, 0.0)
        if rl.is_key_pressed(rl.KEY_T):
            self._theme_index = 1 - self._theme_index
        if rl.is_key_pressed(rl.KEY_R):
            self._time, self._playing = 0.0, True

    def _on_click(self, mx: float, my: float) -> None:
        """Handle a left click: buttons, timeline or canvas drag."""
        for name, rect in Hud.buttons(*self._size).items():
            if inside(rect, mx, my):
                self._press(name)
                return
        if inside(Hud.timeline_rect(*self._size), mx, my):
            self._drag_timeline = True
            self._seek_to_x(mx)
        elif inside(self._canvas_rect(), mx, my):
            self._drag_canvas = True

    def _press(self, name: str) -> None:
        """Run the action of a footer button."""
        if name == "first":
            self._time, self._playing = 0.0, False
        elif name == "last":
            self._time, self._playing = self._last(), False
        elif name == "prev":
            self._step(-1)
        elif name == "next":
            self._step(1)
        elif name == "play":
            self._toggle_play()
        elif name == "slower":
            self._speed = max(0.1, self._speed / 1.5)
        elif name == "faster":
            self._speed = min(20.0, self._speed * 1.5)
        elif name == "fit":
            self._zoom, self._pan = 1.0, (0.0, 0.0)
        elif name == "theme":
            self._theme_index = 1 - self._theme_index

    def _toggle_play(self) -> None:
        """Play or pause (restarting if the end was reached)."""
        if self._time >= self._last():
            self._time = 0.0
        self._playing = not self._playing

    def _step(self, direction: int) -> None:
        """Jump to the next or previous whole turn."""
        self._playing = False
        if direction > 0:
            self._time = min(self._last(), math.floor(self._time) + 1.0)
        else:
            self._time = max(0.0, math.ceil(self._time) - 1.0)

    def _seek_to_x(self, mx: float) -> None:
        """Move the playhead to the turn under a timeline x position."""
        left, _top, width, _h = Hud.timeline_rect(*self._size)
        ratio = max(0.0, min(1.0, (mx - left) / width))
        self._time = float(round(ratio * self._last()))
        self._playing = False

    def _zoom_at(self, mx: float, my: float, wheel: float) -> None:
        """Zoom around the mouse cursor."""
        old = self._make_view()
        world_x = (mx - old.origin_x) / old.scale
        world_y = (old.origin_y - my) / old.scale
        self._zoom = max(0.35, min(10.0, self._zoom * 1.15 ** wheel))
        new = self._make_view()
        sx, sy = self._to_screen(new, world_x, world_y)
        self._pan = (self._pan[0] + mx - sx, self._pan[1] + my - sy)

    def _advance(self, dt: float) -> None:
        """Move the animation clock forward."""
        if not self._playing:
            return
        last = self._last()
        self._time = min(last, self._time + dt * self._speed)
        if self._time >= last:
            self._playing = False

    def _zone_counts(self, shown: int) -> Dict[str, int]:
        """Drones per zone at the displayed turn."""
        counts: Dict[str, int] = {}
        for state in self._result.snapshots[shown]:
            if state.zone is not None:
                counts[state.zone] = counts.get(state.zone, 0) + 1
        return counts

    def _active_usage(self) -> Dict[Tuple[str, str], int]:
        """Link usage of the turn being played or just played."""
        turn = int(math.ceil(self._time - 1e-9))
        if 1 <= turn <= self._result.total_turns:
            return self._result.link_usage[turn - 1]
        return {}

    def _draw_grid(self, view: _View, canvas: Rect) -> None:
        """Draw a faint coordinate grid behind the network."""
        step = 1
        while step * view.scale < 38:
            step *= 2
        x_min = math.floor((canvas[0] - view.origin_x) / view.scale / step)
        x_max = math.ceil(
            (canvas[0] + canvas[2] - view.origin_x) / view.scale / step
        )
        y_min = math.floor(
            (view.origin_y - canvas[1] - canvas[3]) / view.scale / step
        )
        y_max = math.ceil((view.origin_y - canvas[1]) / view.scale / step)
        color = self._theme.grid
        for gx in range(int(x_min), int(x_max) + 1):
            sx = view.origin_x + gx * step * view.scale
            self._paint.line((sx, canvas[1]), (sx, canvas[1] + canvas[3]), 1.0,
                             color)
        for gy in range(int(y_min), int(y_max) + 1):
            sy = view.origin_y - gy * step * view.scale
            self._paint.line((canvas[0], sy), (canvas[0] + canvas[2], sy), 1.0,
                             color)

    def _draw_links(
        self, view: _View, usage: Dict[Tuple[str, str], int]
    ) -> None:
        """Draw connections; width = capacity, amber = used this turn."""
        theme = self._theme
        ordered = sorted(
            self._graph.connections, key=lambda c: c.key in usage
        )
        for conn in ordered:
            a = self._to_screen(view, conn.zone_a.x, conn.zone_a.y)
            b = self._to_screen(view, conn.zone_b.x, conn.zone_b.y)
            thick = (2.4 + min(conn.capacity - 1, 4) * 1.6) * view.unit
            used = usage.get(conn.key, 0)
            if used:
                glow = thick + 5 * view.unit
                self._paint.line(a, b, glow, theme.link_active, 70)
                self._paint.line(a, b, thick + 1, theme.link_active)
            else:
                self._paint.line(a, b, thick, theme.link)
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            size = max(10.0, 12.0 * view.unit)
            if used:
                self._paint.pill(f"{used}/{conn.capacity}", mid[0], mid[1],
                                 theme.link_active, theme.drone_text, size)
            elif conn.capacity > 1 and view.unit >= 0.78:
                self._paint.pill(f"x{conn.capacity}", mid[0], mid[1],
                                 theme.panel_alt, theme.text_dim, size)

    def _zone_fill(self, zone: Zone) -> RGB:
        """Display color of a zone."""
        if not zone.is_accessible:
            return self._theme.blocked
        if zone.color is None:
            return self._theme.zone_default
        return resolve_rgb(zone.color)

    def _draw_zone(
        self, view: _View, zone: Zone, counts: Dict[str, int]
    ) -> None:
        """Draw a zone: body, type badge, occupancy, name."""
        theme = self._theme
        x, y = self._to_screen(view, zone.x, zone.y)
        unit = view.unit
        radius = self._layout.zone_radius(zone.name) * unit
        fill = self._zone_fill(zone)
        if zone.is_start:
            ring = theme.accent
        elif zone.is_end:
            ring = theme.warn
        elif unit < 0.78 and zone.zone_type.value == "restricted":
            ring = theme.restricted
        elif unit < 0.78 and zone.zone_type.value == "priority":
            ring = theme.priority
        else:
            ring = Painter.mix(fill, theme.canvas, 0.45)
        self._paint.circle(x, y + 4 * unit, radius + 2, (0, 0, 0), 60)
        self._paint.circle(x, y, radius + 4 * unit, ring)
        self._paint.circle(x, y, radius, Painter.mix(fill, theme.canvas, 0.12))
        self._paint.circle(x, y, radius * 0.97, fill, 235)
        if not zone.is_accessible:
            arm = radius * 0.5
            self._paint.line((x - arm, y - arm), (x + arm, y + arm),
                             4 * unit, theme.bad)
            self._paint.line((x - arm, y + arm), (x + arm, y - arm),
                             4 * unit, theme.bad)
        self._draw_zone_badges(x, y, radius, unit, zone, counts)
        self._draw_zone_label(view, x, y, radius, zone)

    def _draw_zone_badges(
        self,
        x: float,
        y: float,
        radius: float,
        unit: float,
        zone: Zone,
        counts: Dict[str, int],
    ) -> None:
        """Draw the role tag, type badge and occupancy pill."""
        theme = self._theme
        size = max(9.0, 12.5 * unit)
        count = counts.get(zone.name, 0)
        compact = unit < 0.78
        bx, by = radius * 0.92, radius * 0.86
        if zone.is_start:
            self._paint.pill("START", x, y - radius - 15 * unit, theme.accent,
                             theme.drone_text, size)
            self._paint.pill(str(count), x + bx, y - by,
                             theme.panel_alt, theme.text, size)
        elif zone.is_end:
            self._paint.pill("END", x, y - radius - 15 * unit, theme.warn,
                             theme.drone_text, size)
            total = self._result.nb_drones
            self._paint.pill(f"{count}/{total}", x + bx, y - by,
                             theme.panel_alt, theme.text, size)
        elif zone.is_accessible and not (compact and count == 0):
            cap = zone.capacity or 1
            if count == 0:
                fill, ink = theme.panel_alt, theme.text_dim
            elif count >= cap:
                fill, ink = theme.bad, theme.drone_text
            else:
                fill, ink = theme.good, theme.drone_text
            self._paint.pill(f"{count}/{cap}", x + bx, y - by, fill, ink, size)
        kind = zone.zone_type.value
        if kind in ("restricted", "priority") and not compact:
            badge = theme.restricted if kind == "restricted" else (
                theme.priority)
            self._paint.pill("x2" if kind == "restricted" else "P",
                             x - bx, y - by, badge, theme.drone_text, size)

    def _draw_zone_label(
        self,
        view: _View,
        x: float,
        y: float,
        radius: float,
        zone: Zone,
    ) -> None:
        """Draw the zone name under it on a soft backdrop."""
        theme = self._theme
        size = max(10.0, min(17.0, 14.5 * view.unit))
        room = self._layout.label_room(zone.name) * view.scale - 6
        name, size = self._paint.fit_text(
            zone.name, size, max(room, 40.0), True
        )
        width = self._paint.text_width(name, size, True) + 10
        top = y + radius + 7 * view.unit
        self._paint.round_rect((x - width / 2, top, width, size * 1.5),
                               theme.canvas, 215, 0.5)
        self._paint.text(name, x, top + size * 0.17, size, theme.text,
                         "center", True)

    def _draw_drones(self, view: _View) -> None:
        """Draw every drone, eased between two turns."""
        theme = self._theme
        poses = self._layout.poses
        base = min(int(math.floor(self._time)), len(poses) - 1)
        nxt = min(base + 1, len(poses) - 1)
        frac = self._time - base
        ease = frac * frac * (3 - 2 * frac)
        radius = self._layout.drone_radius * view.unit
        for index in range(self._result.nb_drones):
            p0, p1 = poses[base][index], poses[nxt][index]
            ax, ay = self._pose_xy(view, p0)
            bx, by = self._pose_xy(view, p1)
            x, y = ax + (bx - ax) * ease, ay + (by - ay) * ease
            color = self._drone_color(index)
            moving = 0.0 < frac < 1.0 and (ax != bx or ay != by)
            if moving and math.hypot(x - ax, y - ay) > 3 * radius:
                self._paint.line((ax, ay), (x, y), radius * 0.45, color, 55)
            flying = p1.flying if frac >= 0.5 else p0.flying
            outline = theme.warn if flying else theme.drone_outline
            shadow_y = y + 2 * view.unit
            self._paint.circle(x, shadow_y, radius + 1.5, (0, 0, 0), 80)
            self._paint.circle(x, y, radius + 2 * view.unit, outline)
            self._paint.circle(x, y, radius, color)
            if radius >= 6.5:
                self._paint.text(
                    str(index + 1), x, y - radius * 0.62, radius * 1.25,
                    theme.drone_text, "center", True,
                )

    def _pose_xy(self, view: _View, pose: Pose) -> Tuple[float, float]:
        """Screen position of a pose."""
        x, y = self._to_screen(view, pose.wx, pose.wy)
        return (x + pose.ox * view.unit, y + pose.oy * view.unit)

    def _hovered_zone(self, view: _View) -> Optional[Zone]:
        """Zone under the mouse, if any."""
        mx, my = self._mouse
        if not self._inside_canvas(mx, my):
            return None
        for zone in self._graph.zones:
            x, y = self._to_screen(view, zone.x, zone.y)
            reach = self._layout.zone_radius(zone.name) * view.unit
            if math.hypot(mx - x, my - y) <= reach:
                return zone
        return None

    def _inside_canvas(self, x: float, y: float) -> bool:
        """Whether a point lies in the map canvas."""
        return inside(self._canvas_rect(), x, y)

    def _draw_tooltip(self, zone: Zone, counts: Dict[str, int]) -> None:
        """Show the properties of the hovered zone near the cursor."""
        theme = self._theme
        cap = zone.capacity
        count = counts.get(zone.name, 0)
        kind = zone.zone_type.value
        limit = "unlimited" if cap is None else str(cap)
        cost = "blocked" if not zone.is_accessible else (
            f"{zone.move_cost} turn(s) to enter")
        lines = [
            (zone.name, True),
            (f"type: {kind}  ({cost})", False),
            (f"drones now: {count} / {limit}", False),
            (f"position: ({zone.x}, {zone.y})", False),
            (f"color: {zone.color or 'none'}", False),
        ]
        size = 14.0
        width = max(self._paint.text_width(t, size, b) for t, b in lines) + 28
        height = len(lines) * 21 + 16
        mx, my = self._mouse
        win_w, win_h = self._size
        x = min(mx + 18, win_w - width - 8)
        y = min(my + 18, win_h - height - 8)
        self._paint.round_rect(
            (x + 2, y + 4, width, height), (0, 0, 0), 70, 0.1
        )
        self._paint.round_rect((x, y, width, height), theme.panel, 250, 0.1)
        for row, (text, bold) in enumerate(lines):
            self._paint.text(text, x + 14, y + 9 + row * 21, size,
                             theme.text if row < 2 else theme.text_dim, "left",
                             bold)

    @staticmethod
    def _load_backend() -> Any:
        """Import the Raylib binding or raise a clear error."""
        try:
            return importlib.import_module("pyray")
        except ImportError:
            raise VisualError(
                "Raylib is not installed. Run 'make install' "
                "(pip install raylib) to use --gui."
            ) from None
