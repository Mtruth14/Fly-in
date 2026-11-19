"""Turn-by-turn simulation engine.

The engine replays the planned legs of every drone one turn at a time and
checks every rule on the way (zone capacity, link capacity, movement cost,
adjacency). It therefore doubles as an independent validator of the
schedule computed by the planner.
"""

from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Tuple

from graph import Graph, RoutePlanner
from models import Drone, FlyInError, Leg, Zone


class SimulationError(FlyInError):
    """Raised when a schedule breaks a rule of the simulation."""


class Move:
    """One drone movement printed on a turn line."""

    def __init__(
        self, drone_id: int, label: str, zone: Zone, in_flight: bool
    ) -> None:
        """Create a move.

        Args:
            drone_id: Identifier of the drone.
            label: Destination zone, or connection name while in flight.
            zone: Destination zone (used to pick a display color).
            in_flight: ``True`` if the drone is still on a connection.
        """
        self._drone_id = drone_id
        self._label = label
        self._zone = zone
        self._in_flight = in_flight

    @property
    def drone_id(self) -> int:
        """Identifier of the drone."""
        return self._drone_id

    @property
    def zone(self) -> Zone:
        """Destination zone."""
        return self._zone

    @property
    def in_flight(self) -> bool:
        """Whether the drone is still travelling toward a restricted zone."""
        return self._in_flight

    @property
    def token(self) -> str:
        """Text printed in the output, for example ``D1-roof1``."""
        return f"D{self._drone_id}-{self._label}"


class DroneSnapshot(NamedTuple):
    """Position of one drone at the end of a turn."""

    zone: Optional[str]
    transit_from: Optional[str]
    transit_to: Optional[str]
    delivered: bool


class SimulationResult:
    """Everything produced by a run: moves, positions and statistics."""

    def __init__(
        self,
        nb_drones: int,
        turns: List[List[Move]],
        snapshots: List[List[DroneSnapshot]],
        arrival_turns: List[int],
        total_cost: int,
        lower_bound: int,
        link_usage: List[Dict[Tuple[str, str], int]],
    ) -> None:
        """Store the raw results of a run."""
        self._link_usage = link_usage
        self._nb_drones = nb_drones
        self._turns = turns
        self._snapshots = snapshots
        self._arrival_turns = arrival_turns
        self._total_cost = total_cost
        self._lower_bound = lower_bound

    @property
    def nb_drones(self) -> int:
        """Number of simulated drones."""
        return self._nb_drones

    @property
    def turns(self) -> List[List[Move]]:
        """Moves of every turn, in turn order."""
        return self._turns

    @property
    def snapshots(self) -> List[List[DroneSnapshot]]:
        """Drone states: index 0 is the start, index k is after turn k."""
        return self._snapshots

    @property
    def link_usage(self) -> List[Dict[Tuple[str, str], int]]:
        """For each turn, drones on each used connection."""
        return self._link_usage

    @property
    def total_turns(self) -> int:
        """Number of simulation turns."""
        return len(self._turns)

    @property
    def lower_bound(self) -> int:
        """Proven lower bound of the number of turns."""
        return self._lower_bound

    @property
    def total_cost(self) -> int:
        """Sum of the weighted movement costs of every drone."""
        return self._total_cost

    @property
    def average_turns_per_drone(self) -> float:
        """Average delivery turn over all drones."""
        if not self._arrival_turns:
            return 0.0
        return sum(self._arrival_turns) / len(self._arrival_turns)

    @property
    def average_moves_per_turn(self) -> float:
        """Average number of drone movements printed per turn."""
        if not self._turns:
            return 0.0
        return sum(len(moves) for moves in self._turns) / len(self._turns)

    def lines(self) -> List[str]:
        """Return the output lines, one per turn."""
        return [" ".join(move.token for move in turn) for turn in self._turns]


class Simulation:
    """Plans and executes the whole drone fleet."""

    def __init__(
        self,
        graph: Graph,
        nb_drones: int,
        planner: Optional[RoutePlanner] = None,
    ) -> None:
        """Create a simulation.

        Args:
            graph: The validated network.
            nb_drones: Number of drones.
            planner: Route planner; a default one is built if omitted.
        """
        self._graph = graph
        self._nb_drones = nb_drones
        self._planner = planner or RoutePlanner(graph, nb_drones)

    def run(self) -> SimulationResult:
        """Plan the routes, then execute them turn by turn.

        Raises:
            GraphError: If the map has no solution.
            SimulationError: If the schedule breaks a rule.
        """
        plans = self._planner.plan()
        drones = [
            Drone(index, self._graph.start)
            for index in range(1, self._nb_drones + 1)
        ]
        for drone, legs in zip(drones, plans):
            drone.set_plan(legs)
        return self._execute(drones, self._planner.lower_bound)

    def _execute(
        self, drones: List[Drone], lower_bound: int
    ) -> SimulationResult:
        """Run turns until every drone is delivered."""
        limit = max(
            (leg.arrival_time for d in drones for leg in d.legs), default=0
        )
        turns: List[List[Move]] = []
        usages: List[Dict[Tuple[str, str], int]] = []
        snapshots = [self._snapshot(drones)]
        arrivals: Dict[int, int] = {}
        turn = 0
        while not all(drone.delivered for drone in drones):
            turn += 1
            if turn > limit:
                raise SimulationError(
                    "simulation did not terminate: plans are exhausted but "
                    "some drones are not delivered"
                )
            moves, usage = self._play_turn(drones, turn)
            usages.append(usage)
            self._check_occupancy(drones, turn)
            for drone in drones:
                if drone.delivered and drone.id not in arrivals:
                    arrivals[drone.id] = turn
            turns.append(moves)
            snapshots.append(self._snapshot(drones))
        total_cost = sum(
            leg.duration for drone in drones for leg in drone.legs
        )
        return SimulationResult(
            len(drones),
            turns,
            snapshots,
            [arrivals[drone.id] for drone in drones],
            total_cost,
            lower_bound,
            usages,
        )

    def _play_turn(
        self, drones: List[Drone], turn: int
    ) -> Tuple[List[Move], Dict[Tuple[str, str], int]]:
        """Apply one turn; return the printed moves and link usage."""
        moves: List[Move] = []
        link_usage: Dict[Tuple[str, str], int] = {}
        for drone in drones:
            if drone.delivered:
                continue
            if drone.in_transit:
                leg = drone.transit_leg
                if leg is None:
                    raise SimulationError(f"{drone.name}: lost its leg")
                self._use_link(link_usage, leg, turn)
                landed = drone.advance_transit()
                moves.append(self._make_move(drone, leg, landed))
                continue
            leg = drone.peek_leg()
            if leg is None or leg.depart_turn > turn:
                continue
            if leg.depart_turn < turn:
                raise SimulationError(
                    f"turn {turn}: {drone.name} missed its departure "
                    f"planned for turn {leg.depart_turn}"
                )
            self._validate_leg(drone, leg, turn)
            self._use_link(link_usage, leg, turn)
            drone.start_leg(leg)
            moves.append(self._make_move(drone, leg, not drone.in_transit))
        return moves, link_usage

    def _validate_leg(self, drone: Drone, leg: Leg, turn: int) -> None:
        """Check adjacency, accessibility and movement cost of a leg."""
        if drone.zone is not leg.origin:
            where = drone.zone.name if drone.zone else "a connection"
            raise SimulationError(
                f"turn {turn}: {drone.name} is at {where}, not at "
                f"'{leg.origin.name}'"
            )
        known = self._graph.get_connection(
            leg.origin.name, leg.destination.name
        )
        if known is not leg.connection:
            raise SimulationError(
                f"turn {turn}: {drone.name} uses a non-existent connection "
                f"'{leg.origin.name}-{leg.destination.name}'"
            )
        if not leg.destination.is_accessible:
            raise SimulationError(
                f"turn {turn}: {drone.name} enters blocked zone "
                f"'{leg.destination.name}'"
            )
        if leg.duration != leg.destination.move_cost:
            raise SimulationError(
                f"turn {turn}: {drone.name} has a wrong movement cost "
                f"toward '{leg.destination.name}'"
            )

    @staticmethod
    def _use_link(
        usage: Dict[Tuple[str, str], int], leg: Leg, turn: int
    ) -> None:
        """Count one drone on a link and enforce ``max_link_capacity``."""
        key = leg.connection.key
        usage[key] = usage.get(key, 0) + 1
        if usage[key] > leg.connection.capacity:
            raise SimulationError(
                f"turn {turn}: connection '{leg.connection.name}' exceeds "
                f"its capacity of {leg.connection.capacity}"
            )

    @staticmethod
    def _make_move(drone: Drone, leg: Leg, arrived: bool) -> Move:
        """Build the printable move of a drone for the current turn."""
        if arrived:
            return Move(drone.id, leg.destination.name, leg.destination,
                        False)
        return Move(drone.id, leg.connection.name, leg.destination, True)

    @staticmethod
    def _check_occupancy(drones: List[Drone], turn: int) -> None:
        """Enforce ``max_drones`` on every zone after a turn."""
        counts: Dict[str, int] = {}
        zones: Dict[str, Zone] = {}
        for drone in drones:
            zone = drone.zone
            if zone is None or drone.delivered:
                continue
            counts[zone.name] = counts.get(zone.name, 0) + 1
            zones[zone.name] = zone
        for name, count in counts.items():
            capacity = zones[name].capacity
            if capacity is not None and count > capacity:
                raise SimulationError(
                    f"turn {turn}: zone '{name}' holds {count} drones "
                    f"(max_drones={capacity})"
                )

    @staticmethod
    def _snapshot(drones: List[Drone]) -> List[DroneSnapshot]:
        """Capture the state of every drone."""
        states: List[DroneSnapshot] = []
        for drone in drones:
            leg = drone.transit_leg
            if leg is not None:
                states.append(DroneSnapshot(
                    None, leg.origin.name, leg.destination.name, False
                ))
            else:
                zone = drone.zone
                states.append(DroneSnapshot(
                    zone.name if zone else None, None, None, drone.delivered
                ))
        return states
