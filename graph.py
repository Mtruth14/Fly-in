"""Custom graph, static pathfinding and space-time route planning.

No third-party graph library is used: the graph, the Dijkstra searches and
the reservation-based scheduler are all implemented here.

Planning strategy (see README for the full discussion):

1. A reverse Dijkstra gives the static cost from every zone to the end
   zone. It is an admissible, consistent heuristic.
2. Drones are planned one after the other with an A* search over
   ``(zone, time)`` states. Waiting is a legal move, so the search
   naturally handles strategic waiting.
3. Each planned drone writes reservations (zone occupancy per time step,
   link usage per turn). Later drones must respect them, so the final
   schedule is conflict-free and deadlock-free by construction.
4. The whole process is repeated with randomized tie-breaking and the
   best schedule (fewest turns) is kept.
"""

from __future__ import annotations

import heapq
import itertools
import math
import random
import time
from typing import Dict, List, Optional, Sequence, Set, Tuple

from models import (
    Connection,
    FlyInError,
    Leg,
    Zone,
    ZoneType,
    make_connection_key,
)

WAIT_PENALTY = 1.5
NON_PRIORITY_PENALTY = 1.0
JITTER = 0.9
DEFAULT_ATTEMPTS = 24
DEFAULT_TIME_BUDGET = 3.0


class GraphError(FlyInError):
    """Raised when the graph is inconsistent or has no solution."""


class PlanningError(GraphError):
    """Raised when no valid schedule can be computed."""


class Graph:
    """Undirected network of zones joined by capacity-limited links."""

    def __init__(self) -> None:
        """Create an empty graph."""
        self._zones: Dict[str, Zone] = {}
        self._adjacency: Dict[str, List[Tuple[Zone, Connection]]] = {}
        self._accessible: Dict[str, List[Tuple[Zone, Connection]]] = {}
        self._connections: Dict[Tuple[str, str], Connection] = {}
        self._start: Optional[Zone] = None
        self._end: Optional[Zone] = None

    def add_zone(self, zone: Zone) -> None:
        """Register a zone.

        Raises:
            GraphError: On duplicate names or duplicate start/end zones.
        """
        if zone.name in self._zones:
            raise GraphError(f"duplicate zone name '{zone.name}'")
        if zone.is_start:
            if self._start is not None:
                raise GraphError("more than one start_hub")
            self._start = zone
        if zone.is_end:
            if self._end is not None:
                raise GraphError("more than one end_hub")
            self._end = zone
        self._zones[zone.name] = zone
        self._adjacency[zone.name] = []
        self._accessible[zone.name] = []

    def add_connection(self, connection: Connection) -> None:
        """Register a bidirectional connection between known zones.

        Raises:
            GraphError: If an end is unknown or the link already exists.
        """
        zone_a, zone_b = connection.zone_a, connection.zone_b
        for zone in (zone_a, zone_b):
            if self._zones.get(zone.name) is not zone:
                raise GraphError(f"unknown zone '{zone.name}'")
        if connection.key in self._connections:
            raise GraphError(f"duplicate connection '{connection.name}'")
        self._connections[connection.key] = connection
        self._adjacency[zone_a.name].append((zone_b, connection))
        self._adjacency[zone_b.name].append((zone_a, connection))
        if zone_b.is_accessible:
            self._accessible[zone_a.name].append((zone_b, connection))
        if zone_a.is_accessible:
            self._accessible[zone_b.name].append((zone_a, connection))

    @property
    def zones(self) -> List[Zone]:
        """All zones, in insertion order."""
        return list(self._zones.values())

    @property
    def connections(self) -> List[Connection]:
        """All connections, in insertion order."""
        return list(self._connections.values())

    @property
    def start(self) -> Zone:
        """The start zone."""
        if self._start is None:
            raise GraphError("the graph has no start_hub")
        return self._start

    @property
    def end(self) -> Zone:
        """The end zone."""
        if self._end is None:
            raise GraphError("the graph has no end_hub")
        return self._end

    def has_zone(self, name: str) -> bool:
        """Return whether a zone with this name exists."""
        return name in self._zones

    def get_zone(self, name: str) -> Zone:
        """Return a zone by name.

        Raises:
            GraphError: If the zone does not exist.
        """
        try:
            return self._zones[name]
        except KeyError:
            raise GraphError(f"unknown zone '{name}'") from None

    def get_connection(
        self, name_a: str, name_b: str
    ) -> Optional[Connection]:
        """Return the connection between two zone names, if any."""
        return self._connections.get(make_connection_key(name_a, name_b))

    def has_connection(self, name_a: str, name_b: str) -> bool:
        """Return whether two zones are linked (in either order)."""
        return self.get_connection(name_a, name_b) is not None

    def accessible_neighbors(
        self, zone: Zone
    ) -> List[Tuple[Zone, Connection]]:
        """Neighbors of ``zone`` that are not blocked."""
        return self._accessible[zone.name]

    def validate(self) -> None:
        """Check that the map can be solved at all.

        Raises:
            GraphError: If start/end are missing or blocked, or if the
                end zone cannot be reached from the start zone.
        """
        start, end = self.start, self.end
        if not start.is_accessible or not end.is_accessible:
            raise GraphError("start_hub and end_hub cannot be blocked")
        if start.name not in self.distances_to(end):
            raise GraphError(
                f"no valid path from '{start.name}' to '{end.name}'"
            )

    def distances_to(self, target: Zone) -> Dict[str, int]:
        """Compute the static cost (in turns) from every zone to ``target``.

        Runs Dijkstra backwards from ``target``. Entering a zone costs
        ``zone.move_cost`` turns and blocked zones are never crossed.
        Zones that cannot reach ``target`` are absent from the result.
        """
        dist: Dict[str, int] = {target.name: 0}
        heap: List[Tuple[int, str]] = [(0, target.name)]
        while heap:
            cost, name = heapq.heappop(heap)
            if cost > dist.get(name, math.inf):
                continue
            here = self._zones[name]
            step = here.move_cost
            for other, _conn in self._accessible[name]:
                new_cost = cost + step
                if new_cost < dist.get(other.name, math.inf):
                    dist[other.name] = new_cost
                    heapq.heappush(heap, (new_cost, other.name))
        return dist

    def end_inflow_capacity(self) -> int:
        """Upper bound of drones that can arrive at the end per turn."""
        total = 0
        for other, conn in self.accessible_neighbors(self.end):
            limit = other.capacity
            total += conn.capacity if limit is None else min(
                conn.capacity, limit
            )
        return total

    def turn_lower_bound(self, nb_drones: int) -> int:
        """Return a proven lower bound on the number of turns.

        The first drone needs at least the static distance. After that,
        at most ``end_inflow_capacity()`` drones can arrive per turn.
        """
        distance = self.distances_to(self.end).get(self.start.name)
        if distance is None:
            raise GraphError("the end zone is unreachable")
        rate = max(self.end_inflow_capacity(), 1)
        return distance + math.ceil(nb_drones / rate) - 1


class ReservationTable:
    """Records which zones and links are already used at which time."""

    def __init__(self) -> None:
        """Create an empty table."""
        self._zone_use: Dict[str, Dict[int, int]] = {}
        self._link_use: Dict[Tuple[str, str], Dict[int, int]] = {}

    def zone_has_room(self, zone: Zone, time_step: int) -> bool:
        """Whether one more drone fits in ``zone`` at ``time_step``."""
        capacity = zone.capacity
        if capacity is None:
            return True
        used = self._zone_use.get(zone.name, {}).get(time_step, 0)
        return used < capacity

    def link_has_room(
        self, connection: Connection, first_turn: int, last_turn: int
    ) -> bool:
        """Whether the link is free for every turn of an interval."""
        usage = self._link_use.get(connection.key)
        if usage is None:
            return True
        for turn in range(first_turn, last_turn + 1):
            if usage.get(turn, 0) >= connection.capacity:
                return False
        return True

    def reserve(self, legs: Sequence[Leg], start: Zone) -> None:
        """Record the resources used by one drone's whole route."""
        zone = start
        arrived = 0
        for leg in legs:
            self._occupy(zone, arrived, leg.depart_turn - 1)
            usage = self._link_use.setdefault(leg.connection.key, {})
            for turn in range(leg.depart_turn, leg.arrival_time + 1):
                usage[turn] = usage.get(turn, 0) + 1
            zone = leg.destination
            arrived = leg.arrival_time

    def _occupy(self, zone: Zone, first: int, last: int) -> None:
        """Mark ``zone`` as used for every time step in ``[first, last]``."""
        if zone.capacity is None:
            return
        usage = self._zone_use.setdefault(zone.name, {})
        for step in range(first, last + 1):
            usage[step] = usage.get(step, 0) + 1


class _SearchNode:
    """One ``(zone, time)`` state of the space-time A* search."""

    __slots__ = ("zone", "time", "parent", "connection")

    def __init__(
        self,
        zone: Zone,
        time_step: int,
        parent: Optional[_SearchNode],
        connection: Optional[Connection],
    ) -> None:
        """Store the state and how it was reached (``None`` = waiting)."""
        self.zone = zone
        self.time = time_step
        self.parent = parent
        self.connection = connection


_HeapEntry = Tuple[int, float, int, int, _SearchNode]


class SpaceTimePlanner:
    """Plans one drone at a time against a ``ReservationTable``."""

    def __init__(self, graph: Graph, heuristic: Dict[str, int]) -> None:
        """Create a planner.

        Args:
            graph: The network.
            heuristic: Static distances to the end zone.
        """
        self._graph = graph
        self._heuristic = heuristic

    def plan_drone(
        self,
        table: ReservationTable,
        max_time: int,
        rng: Optional[random.Random] = None,
    ) -> Optional[List[Leg]]:
        """Find the earliest-arriving conflict-free route for one drone.

        Args:
            table: Reservations made by already planned drones.
            max_time: Latest acceptable arrival time (search horizon).
            rng: If given, adds a small random tie-break noise.

        Returns:
            The list of legs, or ``None`` if no route arrives in time.
        """
        start = self._graph.start
        heuristic = self._heuristic
        if heuristic.get(start.name, max_time + 1) > max_time:
            return None
        order = itertools.count()
        root = _SearchNode(start, 0, None, None)
        heap: List[_HeapEntry] = []
        self._push(heap, order, rng, 0.0, root)
        closed: Set[Tuple[str, int]] = set()
        while heap:
            _f, soft, _neg, _n, node = heapq.heappop(heap)
            zone, now = node.zone, node.time
            if (zone.name, now) in closed:
                continue
            closed.add((zone.name, now))
            if zone.is_end:
                return self._extract_legs(node)
            self._expand_wait(heap, order, rng, table, node, soft,
                              max_time, closed)
            self._expand_moves(heap, order, rng, table, node, soft,
                               max_time, closed)
        return None

    def _expand_wait(
        self,
        heap: List[_HeapEntry],
        order: itertools.count[int],
        rng: Optional[random.Random],
        table: ReservationTable,
        node: _SearchNode,
        soft: float,
        max_time: int,
        closed: Set[Tuple[str, int]],
    ) -> None:
        """Push the 'stay in the same zone for one turn' successor."""
        zone, later = node.zone, node.time + 1
        if later + self._heuristic[zone.name] > max_time:
            return
        if (zone.name, later) in closed:
            return
        if not table.zone_has_room(zone, later):
            return
        penalty = 0.0 if zone.is_start else WAIT_PENALTY
        child = _SearchNode(zone, later, node, None)
        self._push(heap, order, rng, soft + penalty, child)

    def _expand_moves(
        self,
        heap: List[_HeapEntry],
        order: itertools.count[int],
        rng: Optional[random.Random],
        table: ReservationTable,
        node: _SearchNode,
        soft: float,
        max_time: int,
        closed: Set[Tuple[str, int]],
    ) -> None:
        """Push every legal 'move along a connection' successor."""
        now = node.time
        for other, conn in self._graph.accessible_neighbors(node.zone):
            remaining = self._heuristic.get(other.name)
            if remaining is None:
                continue
            arrival = now + other.move_cost
            if arrival + remaining > max_time:
                continue
            if (other.name, arrival) in closed:
                continue
            if not table.link_has_room(conn, now + 1, arrival):
                continue
            if not table.zone_has_room(other, arrival):
                continue
            penalty = (
                0.0 if other.zone_type is ZoneType.PRIORITY
                else NON_PRIORITY_PENALTY
            )
            child = _SearchNode(other, arrival, node, conn)
            self._push(heap, order, rng, soft + penalty, child)

    def _push(
        self,
        heap: List[_HeapEntry],
        order: itertools.count[int],
        rng: Optional[random.Random],
        soft: float,
        node: _SearchNode,
    ) -> None:
        """Insert a node, ordered by f = g + h, then soft cost, then depth."""
        if rng is not None:
            soft += rng.random() * JITTER
        priority = node.time + self._heuristic[node.zone.name]
        heapq.heappush(
            heap, (priority, soft, -node.time, next(order), node)
        )

    @staticmethod
    def _extract_legs(goal: _SearchNode) -> List[Leg]:
        """Turn the parent chain of the goal node into a list of legs."""
        legs: List[Leg] = []
        node = goal
        while node.parent is not None:
            parent = node.parent
            if node.connection is not None:
                legs.append(
                    Leg(
                        origin=parent.zone,
                        destination=node.zone,
                        connection=node.connection,
                        depart_turn=parent.time + 1,
                        duration=node.time - parent.time,
                    )
                )
            node = parent
        legs.reverse()
        return legs


class RoutePlanner:
    """Computes a conflict-free schedule for the whole fleet."""

    def __init__(
        self,
        graph: Graph,
        nb_drones: int,
        attempts: int = DEFAULT_ATTEMPTS,
        time_budget: float = DEFAULT_TIME_BUDGET,
        seed: int = 42,
    ) -> None:
        """Create a planner.

        Args:
            graph: The network to route on.
            nb_drones: Number of drones (positive).
            attempts: Maximum number of planning attempts.
            time_budget: Soft time limit (seconds) for extra attempts.
            seed: Seed of the random tie-breaking (reproducible runs).
        """
        if nb_drones < 1:
            raise ValueError("nb_drones must be a positive integer")
        self._graph = graph
        self._nb_drones = nb_drones
        self._attempts = max(1, attempts)
        self._time_budget = time_budget
        self._seed = seed
        self._attempts_done = 0

    @property
    def attempts_done(self) -> int:
        """Number of planning attempts actually run."""
        return self._attempts_done

    @property
    def lower_bound(self) -> int:
        """Proven lower bound on the number of turns."""
        return self._graph.turn_lower_bound(self._nb_drones)

    def plan(self) -> List[List[Leg]]:
        """Compute the routes of all drones.

        Returns:
            One list of legs per drone (index 0 is drone D1).

        Raises:
            GraphError: If the map has no solution.
            PlanningError: If planning fails unexpectedly.
        """
        self._graph.validate()
        heuristic = self._graph.distances_to(self._graph.end)
        planner = SpaceTimePlanner(self._graph, heuristic)
        shortest = heuristic[self._graph.start.name]
        horizon = shortest * self._nb_drones + 1
        lower = self.lower_bound
        deadline = time.monotonic() + self._time_budget
        best: Optional[List[List[Leg]]] = None
        best_turns = horizon + 1
        self._attempts_done = 0
        for attempt in range(self._attempts):
            rng = None if attempt == 0 else random.Random(
                self._seed + attempt
            )
            limit = horizon if best is None else best_turns - 1
            plans = self._plan_once(planner, limit, rng)
            self._attempts_done += 1
            if plans is not None:
                turns = self._makespan(plans)
                if turns < best_turns:
                    best, best_turns = plans, turns
            if best is not None and (
                best_turns <= lower or time.monotonic() > deadline
            ):
                break
        if best is None:
            raise PlanningError("could not compute a valid schedule")
        return best

    def _plan_once(
        self,
        planner: SpaceTimePlanner,
        max_time: int,
        rng: Optional[random.Random],
    ) -> Optional[List[List[Leg]]]:
        """Plan every drone in sequence; ``None`` if one cannot finish."""
        table = ReservationTable()
        plans: List[List[Leg]] = []
        for _ in range(self._nb_drones):
            legs = planner.plan_drone(table, max_time, rng)
            if legs is None:
                return None
            table.reserve(legs, self._graph.start)
            plans.append(legs)
        return plans

    @staticmethod
    def _makespan(plans: Sequence[Sequence[Leg]]) -> int:
        """Turn at which the last drone is delivered."""
        return max(
            (legs[-1].arrival_time for legs in plans if legs), default=0
        )
