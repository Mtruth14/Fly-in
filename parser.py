"""Parser for Fly-in map files.

The parser validates the whole file and reports the first problem as a
``ParseError`` carrying the line number and the cause. It never lets a raw
exception escape for malformed input.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Set

from graph import Graph, GraphError
from models import Connection, FlyInError, Zone, ZoneRole, ZoneType


class ParseError(FlyInError):
    """Raised when a map file is malformed."""

    def __init__(
        self, message: str, line_number: Optional[int] = None
    ) -> None:
        """Build the error message.

        Args:
            message: Human readable cause.
            line_number: 1-based line of the problem, if known.
        """
        self.line_number = line_number
        prefix = f"line {line_number}: " if line_number is not None else ""
        super().__init__(prefix + message)


@dataclass(frozen=True)
class MapData:
    """Result of a successful parse."""

    nb_drones: int
    graph: Graph


_INT_RE = re.compile(r"[+-]?[0-9]+", re.ASCII)
_POSITIVE_RE = re.compile(r"[0-9]+", re.ASCII)
_ZONE_RE = re.compile(
    r"(?P<name>[^\s\[\]]+)\s+(?P<x>[^\s\[\]]+)\s+(?P<y>[^\s\[\]]+)"
    r"\s*(?P<meta>\[[^\[\]]*\])?"
)
_CONNECTION_RE = re.compile(
    r"(?P<a>[^\s\[\]-]+)-(?P<b>[^\s\[\]-]+)\s*(?P<meta>\[[^\[\]]*\])?"
)

_ZONE_KEYS = {"zone", "color", "max_drones"}
_CONNECTION_KEYS = {"max_link_capacity"}
_ZONE_PREFIXES = {
    "start_hub": ZoneRole.START,
    "end_hub": ZoneRole.END,
    "hub": ZoneRole.REGULAR,
}


class MapParser:
    """Reads a map file and builds a validated ``Graph``."""

    def __init__(self) -> None:
        """Create a parser with a clean state."""
        self._reset()

    def _reset(self) -> None:
        """Forget everything about a previous parse."""
        self._nb_drones: Optional[int] = None
        self._graph = Graph()
        self._has_start = False
        self._has_end = False

    def parse_file(self, path: str) -> MapData:
        """Parse a map file.

        Args:
            path: Path of the map file.

        Raises:
            ParseError: If the file cannot be read or is malformed.
        """
        try:
            with open(path, "r", encoding="utf-8") as handle:
                lines = handle.readlines()
        except FileNotFoundError:
            raise ParseError(f"file not found: '{path}'") from None
        except IsADirectoryError:
            raise ParseError(f"'{path}' is a directory") from None
        except PermissionError:
            raise ParseError(f"permission denied: '{path}'") from None
        except UnicodeDecodeError as exc:
            raise ParseError(f"'{path}' is not valid UTF-8 ({exc})") from None
        except OSError as exc:
            raise ParseError(f"cannot read '{path}': {exc}") from None
        return self.parse_lines(lines)

    def parse_lines(self, lines: Iterable[str]) -> MapData:
        """Parse the content of a map, one string per line.

        Raises:
            ParseError: If the content is malformed.
        """
        self._reset()
        for number, raw in enumerate(lines, start=1):
            line = raw.split("#", 1)[0].strip()
            if line:
                self._parse_line(line, number)
        return self._finish()

    def _parse_line(self, line: str, number: int) -> None:
        """Dispatch a non-empty, comment-free line."""
        prefix, separator, rest = line.partition(":")
        prefix, rest = prefix.strip(), rest.strip()
        if not separator:
            raise ParseError(
                "missing ':' (expected 'nb_drones:', 'start_hub:', "
                "'end_hub:', 'hub:' or 'connection:')", number
            )
        if self._nb_drones is None:
            if prefix != "nb_drones":
                raise ParseError(
                    "the first line must define 'nb_drones: <number>'",
                    number,
                )
            self._nb_drones = self._positive_int(rest, "nb_drones", number)
        elif prefix == "nb_drones":
            raise ParseError("nb_drones is defined more than once", number)
        elif prefix in _ZONE_PREFIXES:
            self._parse_zone(rest, _ZONE_PREFIXES[prefix], number)
        elif prefix == "connection":
            self._parse_connection(rest, number)
        else:
            raise ParseError(f"unknown line type '{prefix}'", number)

    def _parse_zone(self, text: str, role: ZoneRole, number: int) -> None:
        """Parse ``<name> <x> <y> [metadata]`` and add the zone."""
        match = _ZONE_RE.fullmatch(text)
        if match is None:
            raise ParseError(
                "invalid zone, expected '<name> <x> <y> [metadata]'", number
            )
        name = match.group("name")
        if "-" in name:
            raise ParseError(
                f"zone name '{name}' cannot contain a dash", number
            )
        x = self._coordinate(match.group("x"), "x", number)
        y = self._coordinate(match.group("y"), "y", number)
        meta = self._parse_metadata(match.group("meta"), _ZONE_KEYS, number)
        zone_type = ZoneType.NORMAL
        if "zone" in meta:
            try:
                zone_type = ZoneType.from_string(meta["zone"])
            except ValueError as exc:
                raise ParseError(str(exc), number) from None
        max_drones = 1
        if "max_drones" in meta:
            max_drones = self._positive_int(
                meta["max_drones"], "max_drones", number
            )
        if role is ZoneRole.START and self._has_start:
            raise ParseError("more than one start_hub", number)
        if role is ZoneRole.END and self._has_end:
            raise ParseError("more than one end_hub", number)
        if self._graph.has_zone(name):
            raise ParseError(f"duplicate zone name '{name}'", number)
        zone = Zone(
            name, x, y, zone_type, meta.get("color"), max_drones, role
        )
        try:
            self._graph.add_zone(zone)
        except GraphError as exc:
            raise ParseError(str(exc), number) from None
        self._has_start = self._has_start or role is ZoneRole.START
        self._has_end = self._has_end or role is ZoneRole.END

    def _parse_connection(self, text: str, number: int) -> None:
        """Parse ``<zone1>-<zone2> [metadata]`` and add the connection."""
        match = _CONNECTION_RE.fullmatch(text)
        if match is None:
            raise ParseError(
                "invalid connection, expected '<zone1>-<zone2> [metadata]' "
                "(zone names cannot contain dashes or spaces)", number
            )
        name_a, name_b = match.group("a"), match.group("b")
        for name in (name_a, name_b):
            if not self._graph.has_zone(name):
                raise ParseError(
                    f"connection uses undefined zone '{name}' (zones must "
                    "be defined before their connections)", number
                )
        if name_a == name_b:
            raise ParseError(
                f"zone '{name_a}' cannot be connected to itself", number
            )
        if self._graph.has_connection(name_a, name_b):
            raise ParseError(
                f"duplicate connection '{name_a}-{name_b}'", number
            )
        meta = self._parse_metadata(
            match.group("meta"), _CONNECTION_KEYS, number
        )
        capacity = 1
        if "max_link_capacity" in meta:
            capacity = self._positive_int(
                meta["max_link_capacity"], "max_link_capacity", number
            )
        connection = Connection(
            self._graph.get_zone(name_a),
            self._graph.get_zone(name_b),
            capacity,
        )
        try:
            self._graph.add_connection(connection)
        except GraphError as exc:
            raise ParseError(str(exc), number) from None

    @staticmethod
    def _parse_metadata(
        raw: Optional[str], allowed: Set[str], number: int
    ) -> Dict[str, str]:
        """Parse a ``[key=value key=value]`` block."""
        values: Dict[str, str] = {}
        if raw is None:
            return values
        for token in raw[1:-1].split():
            key, separator, value = token.partition("=")
            if not separator or not key or not value:
                raise ParseError(
                    f"invalid metadata '{token}' (expected key=value)",
                    number,
                )
            if key not in allowed:
                raise ParseError(
                    f"unknown metadata key '{key}' (allowed: "
                    f"{', '.join(sorted(allowed))})", number
                )
            if key in values:
                raise ParseError(f"duplicate metadata key '{key}'", number)
            values[key] = value
        return values

    @staticmethod
    def _positive_int(text: str, label: str, number: int) -> int:
        """Convert ``text`` to an integer strictly greater than zero."""
        if _POSITIVE_RE.fullmatch(text) is None or int(text) < 1:
            raise ParseError(
                f"{label} must be a positive integer, got '{text}'", number
            )
        return int(text)

    @staticmethod
    def _coordinate(text: str, label: str, number: int) -> int:
        """Convert ``text`` to an integer coordinate."""
        if _INT_RE.fullmatch(text) is None:
            raise ParseError(
                f"coordinate {label} must be an integer, got '{text}'",
                number,
            )
        return int(text)

    def _finish(self) -> MapData:
        """Run the end-of-file checks and build the result."""
        if self._nb_drones is None:
            raise ParseError("the file does not define 'nb_drones'")
        if not self._has_start:
            raise ParseError("missing 'start_hub' definition")
        if not self._has_end:
            raise ParseError("missing 'end_hub' definition")
        return MapData(self._nb_drones, self._graph)
