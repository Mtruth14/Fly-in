*This project has been created as part of the 42 curriculum by imoundhi.*

# Fly-in

## Description

Fly-in routes a fleet of drones from a start zone to an end zone through a
network of connected zones, in the fewest possible simulation turns.
The network comes from a map file. Zones have a type (`normal`, `priority`,
`restricted`, `blocked`) and a capacity (`max_drones`). Connections have a
capacity too (`max_link_capacity`).

The project contains:

| File | Role |
| --- | --- |
| `main.py` | Command line entry point |
| `models.py` | `Zone`, `Connection`, `Leg`, `Drone` (object model) |
| `parser.py` | Map parser with line-accurate error messages |
| `graph.py` | Hand-made graph, Dijkstra, reservation-based scheduler |
| `simulation.py` | Turn-by-turn engine and rule validator |
| `visual.py` | Public entry of the display layer (re-exports the classes below) |
| `colors.py` | Color names to RGB and terminal color codes |
| `terminal_view.py` | Colored terminal output |
| `gui_renderer.py` | Interactive Raylib window (state, input, map drawing) |
| `gui_layout.py` | Zone sizes and drone positions |
| `gui_painter.py` | Drawing helpers on top of Raylib |
| `gui_hud.py` | Title bar, key bar, buttons and timeline |
| `gui_theme.py` | Dark and light color schemes |

No graph library is used (no `networkx`, no `graphlib`). The code is fully
object-oriented, typed, and passes `flake8` and `mypy --strict`.

## Instructions

```bash
make install            # installs raylib (+ flake8, mypy, pytest)
make run MAP=example_map.txt
make debug MAP=example_map.txt
make lint               # flake8 + mypy (mandatory flags)
make lint-strict        # flake8 + mypy --strict
make clean
```

Direct usage:

```bash
python3 main.py <map_file> [options]
```

| Option | Effect |
| --- | --- |
| `--visual` | Step-by-step view with the state of every zone (`--delay S`) |
| `--gui` | Interactive Raylib window |
| `--stats` | Secondary metrics on stderr |
| `--no-color` | Disable ANSI colors |
| `--attempts N`, `--time-budget S` | Tune the planner |

Colors are only emitted when stdout is a terminal, so piped output stays in
the exact format of the subject.

## Example

Input (`example_map.txt`): 5 drones, a restricted zone, a priority corridor.

Output:

```
D1-corridorA D3-hub-roof1
D1-tunnelB D2-corridorA D3-roof1
D1-goal D2-tunnelB D3-roof2 D4-corridorA
D2-goal D3-goal D4-tunnelB D5-corridorA
D4-goal D5-tunnelB
D5-goal
```

`D3-hub-roof1` means D3 is in flight on the connection toward the restricted
zone `roof1`. It lands on the next turn (`D3-roof1`). Turn count: 6.

## Algorithm explanation

**Time model.** Positions are evaluated after each turn. A drone leaving a
zone frees its place for the same turn. A move toward a restricted zone uses
the link during two turns and cannot wait on the link.

**Static heuristic.** A reverse Dijkstra from the end zone gives the cost of
every zone to the goal (normal = 1, priority = 1, restricted = 2, blocked
excluded). It is admissible and consistent.

**Space-time A\*.** Each drone is planned with an A\* over `(zone, time)`
states. Moving, entering a restricted zone and *waiting* are all legal
transitions, so strategic waiting is part of the search. Ties on equal
arrival time prefer priority zones, then waiting on the (unlimited) start
zone rather than inside a capacity-limited zone.

**Reservations.** After a drone is planned, it reserves its zone occupancy
(per time step) and link usage (per turn). Next drones must fit around
these reservations, so the final schedule has no conflict and no deadlock by
construction. The search horizon `d * n + 1` is always sufficient because a
drone can wait on the start zone until the previous ones are delivered.

**Multiple attempts.** The first attempt is deterministic. Following
attempts add a small seeded random noise to tie-breaks and must beat the
best makespan found so far (`best - 1` is used as horizon, which prunes the
search). Planning stops at a proven lower bound, at `--attempts`, or when the
time budget is spent.

**Lower bound.** `distance(start, end) + ceil(n / R) - 1`, where `R` is the
maximum number of arrivals per turn allowed by the links and zones next to
the end zone.

**Independent validation.** The simulation engine replays the plan and checks
adjacency, blocked zones, movement cost, zone capacity and link capacity on
every turn. It raises `SimulationError` on any violation.

**Complexity.** One A\* costs roughly O(Z * T * deg * log) with Z zones and T
the horizon. Total cost is about n times that, plus the extra attempts. Memory
is O(Z * T) per search and O(n * path length) for the schedule. The
result is a strong heuristic, not a proof of optimality.

## Performance results (bonus)

All the provided maps are solved at or below the reference targets, and the
Challenger map beats the reference record.

| Map | Drones | Turns | Target |
| --- | --- | --- | --- |
| Linear path | 2 | 4 | <= 6 |
| Simple fork | 4 | 4 | <= 8 |
| Basic capacity | 4 | 4 | <= 6 |
| Dead end trap | 5 | 8 | <= 12 |
| Circular loop | 6 | 15 | <= 15 |
| Priority puzzle | 5 | 7 | <= 12 |
| Maze nightmare | 8 | 13 | <= 30 |
| Capacity hell | 12 | 16 | <= 35 |
| Ultimate challenge | 15 | 26 | <= 45 |
| The Impossible Dream (Challenger) | 25 | 43 | record: 45 |

Average turns per category: **Easy 4.0**, **Medium 10.0**, **Hard 18.3**.

On Capacity hell, Ultimate challenge and The Impossible Dream, the result
equals the proven lower bound printed by `--stats`, so it cannot be improved.

### Reproduce the results

Number of turns of every map (each output line is one turn):

```bash
M=maps
for f in $M/easy/*.txt $M/medium/*.txt $M/hard/*.txt; do
  echo "$(basename $f): $(python3 main.py "$f" --no-color | wc -l) turns"
done
```

Average per category (requires `bc`):

```bash
M=maps
for d in easy medium hard; do
  tot=0; n=0
  for f in $M/$d/*.txt; do
    t=$(python3 main.py "$f" --no-color | wc -l)
    tot=$((tot+t)); n=$((n+1))
  done
  echo "$d: average $(echo "scale=1; $tot/$n" | bc)"
done
```

Challenger map, with its turn count and the lower bound:

```bash
python3 main.py maps/challenger/01_the_impossible_dream.txt --no-color --stats 2>&1 >/dev/null
```

## Visual representation

* **Terminal:** every move is printed in the color of its destination zone.
  `--visual` also lists, after each turn, the drones in each zone
  (`name [used/capacity]`), the drones in flight and the delivered count.
* **Raylib window (`--gui`):** a clean, full-width map with a header, a
  bar listing the useful keys, and a footer with transport buttons and a
  clickable timeline.
  * Zones use the colors of the map file. Each zone shows an occupancy
    badge `used/capacity` (green = room left, red = full) and a badge for
    its type (`x2` restricted, `P` priority, X blocked). `START` and `END`
    tags mark the extremities.
  * Links are thicker when their `max_link_capacity` is higher and light up
    in amber when they are used during the current turn.
  * Drones are numbered, color-coded and glide between turns; a drone in
    flight toward a restricted zone has an amber outline.
  * Hover a zone for its details.
  * Keys: `SPACE` play/pause, `LEFT/RIGHT` step, `HOME/END` first/last,
    `UP/DOWN` speed, `F` fit, `T` dark/light theme, `R` restart, mouse
    wheel zoom, drag to pan, `ESC` quit.

## Resources

* Dijkstra and A\*: Hart, Nilsson, Raphael (1968); Red Blob Games A\* pages.
* Space-time A\* and prioritized planning: Silver, *Cooperative Pathfinding*
  (2005).
* Python docs: `heapq`, `argparse`, `typing`; PEP 257, PEP 484; flake8 and
  mypy documentation; Raylib cheatsheet.

**Use of AI.** AI was used to discuss the algorithm choice (space-time A\*
with reservations), to draft the first version of the modules, and to write
the test suite and edge-case maps. Every part was then read, tested and
reviewed by the author, who can explain it. *(Edit this paragraph so it
matches your real usage.)*
