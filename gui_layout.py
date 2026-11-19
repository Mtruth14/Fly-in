"""Geometry of the animated scene: zone sizes and drone positions.

Everything here is computed once from the graph and the simulation result.
No drawing happens in this module.
"""

from __future__ import annotations

import math
from typing import Dict, List, NamedTuple, Tuple

from graph import Graph
from models import Zone
from simulation import DroneSnapshot, SimulationResult

GOLDEN_ANGLE = 2.39996323


class Pose(NamedTuple):
    """Where a drone is drawn: map position plus a pixel offset."""

    wx: float
    wy: float
    ox: float
    oy: float
    flying: bool


class SceneLayout:
    """Sizes of the zones and pose of every drone at every turn."""

    def __init__(self, graph: Graph, result: SimulationResult) -> None:
        """Compute the whole layout.

        Args:
            graph: The network.
            result: The finished simulation.
        """
        self._graph = graph
        self._result = result
        count = result.nb_drones
        self._drone_r = 9.0 if count <= 30 else (7.0 if count <= 90 else 5.0)
        self._spacing = 2 * self._drone_r + 3
        self._zone_r = {
            zone.name: self._base_radius(zone) for zone in graph.zones
        }
        xs = [zone.x for zone in graph.zones]
        ys = [zone.y for zone in graph.zones]
        self._span = (max(max(xs) - min(xs), 1), max(max(ys) - min(ys), 1))
        self._center = ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)
        self._min_gap = self._smallest_link_length()
        self._label_room = self._compute_label_room()
        self._poses = self._build_poses()

    @property
    def drone_radius(self) -> float:
        """Radius of a drone, in pixels at unit size."""
        return self._drone_r

    @property
    def span(self) -> Tuple[int, int]:
        """Width and height of the map, in map units (at least 1)."""
        return self._span

    @property
    def center(self) -> Tuple[float, float]:
        """Center of the map, in map units."""
        return self._center

    @property
    def min_gap(self) -> float:
        """Shortest connection length, in map units."""
        return self._min_gap

    @property
    def poses(self) -> List[List[Pose]]:
        """Pose of every drone: ``poses[turn][drone_index]``."""
        return self._poses

    def zone_radius(self, name: str) -> float:
        """Radius of a zone, in pixels at unit size."""
        return self._zone_r[name]

    def label_room(self, name: str) -> float:
        """Horizontal room (map units) before the next zone of its row."""
        return self._label_room[name]

    def _base_radius(self, zone: Zone) -> float:
        """Radius (pixels at unit size) of a zone, sized for its drones."""
        drone_r = self._drone_r
        cap = zone.capacity
        count = self._result.nb_drones if cap is None else min(
            cap, self._result.nb_drones
        )
        if cap is None:
            return max(
                34.0,
                0.6 * self._spacing * math.sqrt(max(count - 1, 0))
                + drone_r + 16,
            )
        if count <= 1:
            return 27.0
        if count <= 10:
            ring = (drone_r + 1.5) / math.sin(math.pi / count)
            return max(27.0, ring + drone_r + 10)
        return min(
            84.0, 0.6 * self._spacing * math.sqrt(count - 1) + drone_r + 12
        )

    def _smallest_link_length(self) -> float:
        """Shortest connection length in map units (for size fitting)."""
        best = math.inf
        for conn in self._graph.connections:
            a, b = conn.zone_a, conn.zone_b
            best = min(best, math.hypot(a.x - b.x, a.y - b.y))
        return 1.0 if math.isinf(best) or best <= 0 else best

    def _compute_label_room(self) -> Dict[str, float]:
        """Horizontal room (map units) before the next zone of a row."""
        room: Dict[str, float] = {}
        zones = self._graph.zones
        for zone in zones:
            best = math.inf
            for other in zones:
                if other is not zone and abs(other.y - zone.y) <= 0.75:
                    best = min(best, abs(other.x - zone.x))
            room[zone.name] = best
        return room

    def _delivery_ranks(self) -> Dict[int, int]:
        """Order in which drones reached the end zone."""
        ranks: Dict[int, int] = {}
        for snap in self._result.snapshots:
            for index, state in enumerate(snap):
                if state.delivered and index not in ranks:
                    ranks[index] = len(ranks)
        return ranks

    def _sunflower(self, k: int) -> Tuple[float, float]:
        """Offset of the k-th drone in a dense, non-overlapping spiral."""
        if k == 0:
            return (0.0, 0.0)
        radius = 0.6 * self._spacing * math.sqrt(k)
        angle = k * GOLDEN_ANGLE
        return (radius * math.cos(angle), radius * math.sin(angle))

    def _ring(self, k: int, count: int) -> Tuple[float, float]:
        """Offset of the k-th of ``count`` drones placed on a ring."""
        if count == 1:
            return (0.0, 0.0)
        if count > 10:
            return self._sunflower(k)
        radius = (self._drone_r + 1.5) / math.sin(math.pi / count)
        angle = -math.pi / 2 + 2 * math.pi * k / count
        return (radius * math.cos(angle), radius * math.sin(angle))

    def _build_poses(self) -> List[List[Pose]]:
        """Compute the drawing pose of every drone at every turn."""
        ranks = self._delivery_ranks()
        poses: List[List[Pose]] = []
        for snap in self._result.snapshots:
            row = [Pose(0.0, 0.0, 0.0, 0.0, False)] * len(snap)
            groups: Dict[str, List[int]] = {}
            for index, state in enumerate(snap):
                groups.setdefault(self._group_key(state), []).append(index)
            for key, members in groups.items():
                if key.startswith("~"):
                    self._place_on_link(row, key[1:], members)
                else:
                    self._place_in_zone(row, key, members, ranks)
            poses.append(row)
        return poses

    @staticmethod
    def _group_key(state: DroneSnapshot) -> str:
        """Group drones that share a zone or a connection."""
        if state.zone is not None:
            return state.zone
        names = sorted((state.transit_from or "", state.transit_to or ""))
        return "~" + "|".join(names)

    def _place_in_zone(
        self,
        row: List[Pose],
        name: str,
        members: List[int],
        ranks: Dict[int, int],
    ) -> None:
        """Assign offsets to the drones parked in a zone."""
        zone = self._graph.get_zone(name)
        for order, index in enumerate(members):
            if zone.is_end:
                offset = self._sunflower(ranks.get(index, index))
            elif zone.is_start:
                offset = self._sunflower(index)
            else:
                offset = self._ring(order, len(members))
            row[index] = Pose(zone.x, zone.y, offset[0], offset[1], False)

    def _place_on_link(
        self, row: List[Pose], key: str, members: List[int]
    ) -> None:
        """Spread the drones flying on one connection side by side."""
        name_a, _, name_b = key.partition("|")
        a, b = self._graph.get_zone(name_a), self._graph.get_zone(name_b)
        dx, dy = b.x - a.x, -(b.y - a.y)
        length = math.hypot(dx, dy) or 1.0
        perp = (-dy / length, dx / length)
        mid = ((a.x + b.x) / 2, (a.y + b.y) / 2)
        for order, index in enumerate(members):
            shift = (order - (len(members) - 1) / 2) * self._spacing
            row[index] = Pose(
                mid[0], mid[1], perp[0] * shift, perp[1] * shift, True
            )
