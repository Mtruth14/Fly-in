"""Colored terminal output of a finished simulation."""

from __future__ import annotations

import sys
import time
from typing import Dict, List, Optional, TextIO

from colors import resolve_rgb, rgb_to_ansi256
from graph import Graph
from simulation import DroneSnapshot, Move, SimulationResult

RESET = "\033[0m"


class TerminalRenderer:
    """Prints simulation results in the terminal, optionally in color."""

    def __init__(self, graph: Graph, use_color: bool = True) -> None:
        """Create a renderer.

        Args:
            graph: The network (used to look up zone colors).
            use_color: Emit ANSI color codes when ``True``.
        """
        self._graph = graph
        self._use_color = use_color

    def paint(self, text: str, color: Optional[str]) -> str:
        """Wrap ``text`` in the ANSI code of ``color`` (if enabled)."""
        if not self._use_color or color is None:
            return text
        code = rgb_to_ansi256(resolve_rgb(color))
        return f"\033[38;5;{code}m{text}{RESET}"

    def format_move(self, move: Move) -> str:
        """Return one move, colored like its destination zone."""
        return self.paint(move.token, move.zone.color)

    def print_turns(
        self,
        result: SimulationResult,
        stream: Optional[TextIO] = None,
    ) -> None:
        """Print the normalized output, one line per turn."""
        out = stream or sys.stdout
        for moves in result.turns:
            out.write(" ".join(self.format_move(m) for m in moves) + "\n")

    def capacity_rows(
        self, result: SimulationResult, turn: int
    ) -> List[str]:
        """Describe zone and link usage after a 1-based turn."""
        counts: Dict[str, int] = {}
        for state in result.snapshots[turn]:
            if state.zone is not None:
                counts[state.zone] = counts.get(state.zone, 0) + 1
        rows: List[str] = []
        for zone in self._graph.zones:
            if zone.name in counts:
                cap = zone.capacity
                limit = "inf" if cap is None else str(cap)
                rows.append(
                    f"Zone {zone.name}: {counts[zone.name]}/{limit} drones"
                )
        for key, used in result.link_usage[turn - 1].items():
            conn = self._graph.get_connection(*key)
            if conn is not None:
                rows.append(
                    f"Connection {conn.name}: {used}/{conn.capacity} "
                    "capacity used"
                )
        return rows

    def print_visual(
        self,
        result: SimulationResult,
        delay: float = 0.0,
        stream: Optional[TextIO] = None,
    ) -> None:
        """Print a step-by-step view with zone states after every turn."""
        out = stream or sys.stdout
        total = result.total_turns
        for index, moves in enumerate(result.turns, start=1):
            out.write(f"--- Turn {index}/{total} ---\n")
            line = " ".join(self.format_move(m) for m in moves)
            out.write(line + "\n")
            for row in self._state_rows(result.snapshots[index]):
                out.write("  " + row + "\n")
            out.flush()
            if delay > 0:
                time.sleep(delay)

    def print_stats(
        self, result: SimulationResult, stream: Optional[TextIO] = None
    ) -> None:
        """Print the secondary evaluation metrics."""
        out = stream or sys.stderr
        out.write(f"Total turns            : {result.total_turns}\n")
        out.write(f"Theoretical lower bound: {result.lower_bound}\n")
        out.write(
            f"Moves per turn (avg)   : {result.average_moves_per_turn:.2f}\n"
        )
        out.write(
            "Turns per drone (avg)  : "
            f"{result.average_turns_per_drone:.2f}\n"
        )
        out.write(f"Total path cost        : {result.total_cost}\n")

    def _state_rows(self, snapshot: List[DroneSnapshot]) -> List[str]:
        """Describe where the drones are after a turn."""
        by_zone: Dict[str, List[str]] = {}
        flying: List[str] = []
        delivered = 0
        for index, state in enumerate(snapshot, start=1):
            if state.delivered:
                delivered += 1
            elif state.zone is not None:
                by_zone.setdefault(state.zone, []).append(f"D{index}")
            else:
                flying.append(
                    f"D{index}({state.transit_from}-{state.transit_to})"
                )
        rows: List[str] = []
        for zone in self._graph.zones:
            names = by_zone.get(zone.name)
            if not names:
                continue
            cap = zone.capacity
            limit = "inf" if cap is None else str(cap)
            label = self.paint(zone.name, zone.color)
            rows.append(
                f"{label} [{len(names)}/{limit}]: {' '.join(names)}"
            )
        if flying:
            rows.append("in flight: " + " ".join(flying))
        rows.append(f"delivered: {delivered}/{len(snapshot)}")
        return rows
