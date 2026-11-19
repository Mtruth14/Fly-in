"""Data models for the Fly-in drone routing project.

This module holds the plain object model shared by every other module:
zones, connections, planned legs and drones. It contains no algorithm.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Sequence, Tuple


class FlyInError(Exception):
    """Base class of every error raised on purpose by the project."""


class ZoneType(Enum):
    """Kind of zone, and the movement rules attached to it."""

    NORMAL = "normal"
    BLOCKED = "blocked"
    RESTRICTED = "restricted"
    PRIORITY = "priority"

    @classmethod
    def from_string(cls, value: str) -> ZoneType:
        """Convert a string from a map file into a ``ZoneType``.

        Args:
            value: The raw text found after ``zone=``.

        Returns:
            The matching zone type.

        Raises:
            ValueError: If the text is not a known zone type.
        """
        for member in cls:
            if member.value == value:
                return member
        valid = ", ".join(member.value for member in cls)
        raise ValueError(
            f"invalid zone type '{value}' (expected one of: {valid})"
        )

    @property
    def is_accessible(self) -> bool:
        """Return ``False`` only for blocked zones."""
        return self is not ZoneType.BLOCKED

    @property
    def move_cost(self) -> int:
        """Number of turns needed to enter a zone of this type.

        Raises:
            ValueError: If the zone is blocked (it can never be entered).
        """
        if self is ZoneType.BLOCKED:
            raise ValueError("a blocked zone cannot be entered")
        if self is ZoneType.RESTRICTED:
            return 2
        return 1


class ZoneRole(Enum):
    """Role of a zone in the network."""

    REGULAR = "hub"
    START = "start_hub"
    END = "end_hub"


class Zone:
    """A node of the network.

    Attributes are exposed through read-only properties.
    """

    def __init__(
        self,
        name: str,
        x: int,
        y: int,
        zone_type: ZoneType = ZoneType.NORMAL,
        color: Optional[str] = None,
        max_drones: int = 1,
        role: ZoneRole = ZoneRole.REGULAR,
    ) -> None:
        """Create a zone.

        Args:
            name: Unique zone name (no dash, no space).
            x: Integer x coordinate.
            y: Integer y coordinate.
            zone_type: Movement rules of the zone.
            color: Optional color name used for display.
            max_drones: Maximum simultaneous drones (positive).
            role: Start, end or regular zone.
        """
        if max_drones < 1:
            raise ValueError("max_drones must be a positive integer")
        self._name = name
        self._x = x
        self._y = y
        self._zone_type = zone_type
        self._color = color
        self._max_drones = max_drones
        self._role = role

    @property
    def name(self) -> str:
        """Unique name of the zone."""
        return self._name

    @property
    def x(self) -> int:
        """X coordinate."""
        return self._x

    @property
    def y(self) -> int:
        """Y coordinate."""
        return self._y

    @property
    def zone_type(self) -> ZoneType:
        """Movement rules of the zone."""
        return self._zone_type

    @property
    def color(self) -> Optional[str]:
        """Color name, or ``None`` if the map did not define one."""
        return self._color

    @property
    def max_drones(self) -> int:
        """Declared capacity (ignored for start and end zones)."""
        return self._max_drones

    @property
    def role(self) -> ZoneRole:
        """Role of the zone in the network."""
        return self._role

    @property
    def is_start(self) -> bool:
        """Whether this is the start zone."""
        return self._role is ZoneRole.START

    @property
    def is_end(self) -> bool:
        """Whether this is the end zone."""
        return self._role is ZoneRole.END

    @property
    def is_accessible(self) -> bool:
        """Whether drones may enter this zone."""
        return self._zone_type.is_accessible

    @property
    def move_cost(self) -> int:
        """Turns needed to enter this zone."""
        return self._zone_type.move_cost

    @property
    def capacity(self) -> Optional[int]:
        """Effective capacity. ``None`` means unlimited (start and end)."""
        if self._role is not ZoneRole.REGULAR:
            return None
        return self._max_drones

    def __repr__(self) -> str:
        """Return a debug representation."""
        return (
            f"Zone({self._name!r}, {self._x}, {self._y}, "
            f"{self._zone_type.value}, max_drones={self._max_drones})"
        )


class Connection:
    """A bidirectional link between two zones."""

    def __init__(
        self, zone_a: Zone, zone_b: Zone, max_link_capacity: int = 1
    ) -> None:
        """Create a connection.

        Args:
            zone_a: First end of the link.
            zone_b: Second end of the link.
            max_link_capacity: Drones allowed on the link per turn.
        """
        if zone_a is zone_b:
            raise ValueError("a connection must link two different zones")
        if max_link_capacity < 1:
            raise ValueError("max_link_capacity must be a positive integer")
        self._zone_a = zone_a
        self._zone_b = zone_b
        self._capacity = max_link_capacity

    @property
    def zone_a(self) -> Zone:
        """First end, as written in the map file."""
        return self._zone_a

    @property
    def zone_b(self) -> Zone:
        """Second end, as written in the map file."""
        return self._zone_b

    @property
    def capacity(self) -> int:
        """Maximum number of drones on the link during one turn."""
        return self._capacity

    @property
    def name(self) -> str:
        """Connection name, as written in the map file."""
        return f"{self._zone_a.name}-{self._zone_b.name}"

    @property
    def key(self) -> Tuple[str, str]:
        """Order-independent identifier of the link."""
        return make_connection_key(self._zone_a.name, self._zone_b.name)

    def other(self, zone: Zone) -> Zone:
        """Return the end of the link that is not ``zone``.

        Raises:
            ValueError: If ``zone`` is not an end of this connection.
        """
        if zone is self._zone_a:
            return self._zone_b
        if zone is self._zone_b:
            return self._zone_a
        raise ValueError(f"{zone.name} is not part of {self.name}")

    def __repr__(self) -> str:
        """Return a debug representation."""
        return f"Connection({self.name!r}, capacity={self._capacity})"


def make_connection_key(name_a: str, name_b: str) -> Tuple[str, str]:
    """Build an order-independent key for a pair of zone names."""
    if name_a <= name_b:
        return (name_a, name_b)
    return (name_b, name_a)


@dataclass(frozen=True)
class Leg:
    """One planned move of a drone along a connection.

    ``depart_turn`` is the (1-based) turn during which the drone leaves
    ``origin``. A leg of duration 2 keeps the drone on the connection
    during ``depart_turn`` and lands it at ``depart_turn + 1``.
    """

    origin: Zone
    destination: Zone
    connection: Connection
    depart_turn: int
    duration: int

    @property
    def arrival_time(self) -> int:
        """Turn number at which the drone is inside ``destination``."""
        return self.depart_turn + self.duration - 1


class Drone:
    """A drone, its planned legs and its live simulation state."""

    def __init__(self, drone_id: int, start: Zone) -> None:
        """Create a drone parked on the start zone.

        Args:
            drone_id: Positive identifier (printed as ``D<id>``).
            start: The start zone.
        """
        if drone_id < 1:
            raise ValueError("drone identifiers start at 1")
        self._id = drone_id
        self._zone: Optional[Zone] = start
        self._legs: Tuple[Leg, ...] = ()
        self._next_leg = 0
        self._transit_leg: Optional[Leg] = None
        self._transit_left = 0
        self._delivered = False

    @property
    def id(self) -> int:
        """Drone identifier."""
        return self._id

    @property
    def name(self) -> str:
        """Printable name, for example ``D3``."""
        return f"D{self._id}"

    @property
    def zone(self) -> Optional[Zone]:
        """Current zone, or ``None`` while the drone is on a connection."""
        return self._zone

    @property
    def in_transit(self) -> bool:
        """Whether the drone is on a connection."""
        return self._transit_leg is not None

    @property
    def transit_leg(self) -> Optional[Leg]:
        """The leg being flown, if any."""
        return self._transit_leg

    @property
    def delivered(self) -> bool:
        """Whether the drone reached the end zone."""
        return self._delivered

    @property
    def legs(self) -> Tuple[Leg, ...]:
        """The whole planned route."""
        return self._legs

    def set_plan(self, legs: Sequence[Leg]) -> None:
        """Store the planned route and rewind the leg cursor."""
        self._legs = tuple(legs)
        self._next_leg = 0

    def peek_leg(self) -> Optional[Leg]:
        """Return the next leg to fly, or ``None`` if the plan is over."""
        if self._next_leg < len(self._legs):
            return self._legs[self._next_leg]
        return None

    def start_leg(self, leg: Leg) -> None:
        """Begin the next planned leg (called on its departure turn)."""
        self._next_leg += 1
        if leg.duration == 1:
            self._land(leg.destination)
        else:
            self._zone = None
            self._transit_leg = leg
            self._transit_left = leg.duration - 1

    def advance_transit(self) -> bool:
        """Spend one turn on the current connection.

        Returns:
            ``True`` if the drone landed during this turn.
        """
        leg = self._transit_leg
        if leg is None:
            raise RuntimeError(f"{self.name} is not in transit")
        self._transit_left -= 1
        if self._transit_left > 0:
            return False
        self._land(leg.destination)
        return True

    def _land(self, zone: Zone) -> None:
        """Put the drone inside ``zone`` and update delivery status."""
        self._zone = zone
        self._transit_leg = None
        self._transit_left = 0
        self._delivered = zone.is_end

    def __repr__(self) -> str:
        """Return a debug representation."""
        where = self._zone.name if self._zone else "transit"
        return f"Drone({self.name}, at={where})"
