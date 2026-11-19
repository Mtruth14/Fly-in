#!/usr/bin/env python3
"""Fly-in: route a fleet of drones through a network of zones.

Usage::

    python3 main.py <map_file> [--gui] [--visual]
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Optional, Sequence

from graph import DEFAULT_ATTEMPTS, DEFAULT_TIME_BUDGET, RoutePlanner
from models import FlyInError
from parser import MapParser
from simulation import Simulation
from visual import GraphicalRenderer, TerminalRenderer


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the command line parser."""
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Route drones from the start zone to the end zone in "
                    "the fewest simulation turns.",
    )
    parser.add_argument("map_file", help="path of the map file to load")
    parser.add_argument(
        "--gui", action="store_true",
        help="replay the simulation in an interactive Raylib window",
    )
    parser.add_argument(
        "--visual", action="store_true",
        help="print a step-by-step view with the state of every zone",
    )
    parser.add_argument(
        "--delay", type=float, default=0.0,
        help="seconds to wait between turns in --visual mode",
    )
    parser.add_argument(
        "--stats", action="store_true",
        help="print secondary metrics on the standard error",
    )
    parser.add_argument(
        "--no-color", action="store_true",
        help="disable ANSI colors (also disabled when output is piped)",
    )
    parser.add_argument(
        "--attempts", type=int, default=DEFAULT_ATTEMPTS,
        help="maximum number of planning attempts (default: %(default)s)",
    )
    parser.add_argument(
        "--time-budget", type=float, default=DEFAULT_TIME_BUDGET,
        help="soft time limit in seconds for extra planning attempts "
             "(default: %(default)s)",
    )
    return parser


def run(args: argparse.Namespace) -> int:
    """Execute the program with parsed arguments."""
    map_data = MapParser().parse_file(args.map_file)
    graph, nb_drones = map_data.graph, map_data.nb_drones
    use_color = not args.no_color and (
        sys.stdout.isatty() or args.visual
    )
    renderer = TerminalRenderer(graph, use_color)
    graph.validate()
    planner = RoutePlanner(
        graph, nb_drones, args.attempts, args.time_budget
    )
    result = Simulation(graph, nb_drones, planner).run()
    if args.visual:
        renderer.print_visual(result, max(args.delay, 0.0))
    else:
        renderer.print_turns(result)
    sys.stdout.flush()
    if args.stats:
        renderer.print_stats(result)
    if args.gui:
        GraphicalRenderer(
            graph, result, os.path.basename(args.map_file)
        ).run()
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Program entry point.

    Returns:
        The process exit code (0 on success).
    """
    args = build_arg_parser().parse_args(argv)
    try:
        return run(args)
    except FlyInError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
