"""Color names converted to RGB triples and terminal color codes."""

from __future__ import annotations

import colorsys
import zlib
from typing import Dict, Optional, Tuple

RGB = Tuple[int, int, int]

PALETTE: Dict[str, RGB] = {
    "red": (225, 60, 60),
    "green": (60, 170, 70),
    "blue": (60, 90, 230),
    "yellow": (245, 215, 60),
    "gray": (140, 140, 140),
    "grey": (140, 140, 140),
    "orange": (245, 150, 40),
    "purple": (150, 70, 190),
    "violet": (150, 90, 220),
    "cyan": (60, 210, 220),
    "magenta": (225, 70, 200),
    "pink": (250, 140, 185),
    "brown": (140, 90, 50),
    "black": (50, 50, 50),
    "white": (240, 240, 240),
    "gold": (230, 180, 40),
    "lime": (150, 230, 60),
    "maroon": (140, 30, 50),
    "navy": (30, 40, 140),
    "teal": (40, 150, 150),
    "crimson": (210, 30, 70),
}
DEFAULT_RGB: RGB = (200, 200, 200)


def resolve_rgb(name: Optional[str]) -> RGB:
    """Convert a color name from a map into an RGB triple.

    Unknown names are mapped to a stable, distinct color derived from the
    text, so any single-word color is displayable.
    """
    if name is None:
        return DEFAULT_RGB
    key = name.lower()
    if key in PALETTE:
        return PALETTE[key]
    hue = (zlib.crc32(key.encode("utf-8")) % 360) / 360.0
    red, green, blue = colorsys.hsv_to_rgb(hue, 0.65, 0.95)
    return (int(red * 255), int(green * 255), int(blue * 255))


def rgb_to_ansi256(rgb: RGB) -> int:
    """Return the nearest xterm-256 color index of an RGB color."""
    red, green, blue = rgb
    if red == green == blue:
        if red < 8:
            return 16
        if red > 248:
            return 231
        return 232 + round((red - 8) / 247 * 24)
    return (
        16
        + 36 * round(red / 255 * 5)
        + 6 * round(green / 255 * 5)
        + round(blue / 255 * 5)
    )
