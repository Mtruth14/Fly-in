"""Color schemes (dark and light) of the graphical window."""

from __future__ import annotations

from dataclasses import dataclass

from colors import RGB


@dataclass(frozen=True)
class Theme:
    """Color scheme of the graphical window."""

    name: str
    background: RGB
    canvas: RGB
    panel: RGB
    panel_alt: RGB
    border: RGB
    text: RGB
    text_dim: RGB
    grid: RGB
    link: RGB
    link_active: RGB
    accent: RGB
    good: RGB
    warn: RGB
    bad: RGB
    restricted: RGB
    priority: RGB
    zone_default: RGB
    blocked: RGB
    drone_outline: RGB
    drone_text: RGB


DARK_THEME = Theme(
    name="dark",
    background=(14, 17, 24),
    canvas=(21, 25, 34),
    panel=(27, 32, 44),
    panel_alt=(40, 47, 63),
    border=(58, 67, 88),
    text=(236, 240, 248),
    text_dim=(145, 156, 178),
    grid=(33, 39, 52),
    link=(84, 96, 124),
    link_active=(255, 196, 61),
    accent=(86, 144, 255),
    good=(56, 190, 122),
    warn=(245, 176, 40),
    bad=(240, 84, 84),
    restricted=(255, 134, 46),
    priority=(168, 120, 255),
    zone_default=(98, 112, 144),
    blocked=(62, 66, 78),
    drone_outline=(255, 255, 255),
    drone_text=(16, 18, 26),
)
LIGHT_THEME = Theme(
    name="light",
    background=(238, 241, 246),
    canvas=(251, 252, 254),
    panel=(255, 255, 255),
    panel_alt=(232, 236, 244),
    border=(207, 214, 228),
    text=(26, 32, 46),
    text_dim=(102, 112, 134),
    grid=(233, 237, 244),
    link=(150, 161, 184),
    link_active=(226, 130, 0),
    accent=(36, 99, 235),
    good=(20, 150, 90),
    warn=(214, 140, 0),
    bad=(214, 48, 48),
    restricted=(230, 108, 18),
    priority=(122, 76, 228),
    zone_default=(146, 160, 184),
    blocked=(196, 200, 212),
    drone_outline=(30, 36, 52),
    drone_text=(16, 18, 26),
)
