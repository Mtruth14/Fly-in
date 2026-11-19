"""Display layer of Fly-in.

The code is split by responsibility:

* ``colors``        color names to RGB and terminal codes;
* ``terminal_view`` colored terminal output;
* ``gui_theme``     dark and light color schemes;
* ``gui_layout``    sizes of zones and positions of drones;
* ``gui_painter``   drawing helpers on top of Raylib;
* ``gui_hud``       title bar, key bar, buttons and timeline;
* ``gui_renderer``  the interactive window itself.

This module only re-exports the public classes.
"""

from __future__ import annotations

from gui_renderer import GraphicalRenderer, VisualError
from terminal_view import TerminalRenderer

__all__ = ["GraphicalRenderer", "TerminalRenderer", "VisualError"]
