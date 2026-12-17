#!/usr/bin/env python3
"""Convert a GEMINI JSON plant definition to an editable draw.io (.drawio) diagram.

Usage:
    python gemini_json_to_drawio.py input.json
    python gemini_json_to_drawio.py input.json -o output.drawio

Expected GEMINI connection form:
    {"predecessor": "A", "successor": "B",
     "ports": [["output_a", "input_b"], ...]}
"""

from __future__ import annotations
import argparse
import heapq
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

COLORS = {
    "heat_pump": ("#dae8fc", "#6c8ebf"),
    "heatpump": ("#dae8fc", "#6c8ebf"),
    "geoloop": ("#d5e8d4", "#82b366"),
    "bhe_geoloop": ("#d5e8d4", "#82b366"),
    "dry_cooler": ("#fff2cc", "#d6b656"),
    "boiler": ("#f8cecc", "#b85450"),
    "splitter": ("#e1d5e7", "#9673a6"),
    "mixer": ("#e1d5e7", "#9673a6"),
    "adder": ("#e1d5e7", "#9673a6"),
}


def esc_label(s: object) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def component_label(name: str, data: dict) -> str:
    return esc_label(name)


def component_size(ctype: str) -> tuple[int, int]:
    return (130, 80) if ctype in {"splitter", "mixer", "adder"} else (180, 90)


def component_rects(components: dict, pos: dict[str, tuple[int, int]]) -> dict[str, tuple[float, float, float, float]]:
    """Axis-aligned (x, y, w, h) bounding box per component, used for edge routing."""
    rects = {}
    for name, data in components.items():
        ctype = str(data.get("type", "component"))
        w, h = component_size(ctype)
        x, y = pos[name]
        rects[name] = (x, y, w, h)
    return rects


def _rect_center(rect: tuple[float, float, float, float]) -> tuple[float, float]:
    x, y, w, h = rect
    return x + w / 2, y + h / 2


def _anchor_point(rect: tuple[float, float, float, float], fx: float, fy: float) -> tuple[float, float]:
    """Absolute pixel coordinate for a fractional (fx, fy) anchor on rect."""
    x, y, w, h = rect
    return x + fx * w, y + fy * h


def _point_in_rect(px: float, py: float, rect: tuple[float, float, float, float]) -> bool:
    x, y, w, h = rect
    return x <= px <= x + w and y <= py <= y + h


def _segments_intersect(p1, p2, p3, p4) -> bool:
    """Standard orientation-based test for whether segment p1-p2 crosses p3-p4."""

    def orientation(a, b, c):
        val = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(val) < 1e-9:
            return 0
        return 1 if val > 0 else 2

    def on_segment(a, b, c):
        return min(a[0], b[0]) - 1e-9 <= c[0] <= max(a[0], b[0]) + 1e-9 and \
            min(a[1], b[1]) - 1e-9 <= c[1] <= max(a[1], b[1]) + 1e-9

    o1 = orientation(p1, p2, p3)
    o2 = orientation(p1, p2, p4)
    o3 = orientation(p3, p4, p1)
    o4 = orientation(p3, p4, p2)

    if o1 != o2 and o3 != o4:
        return True
    if o1 == 0 and on_segment(p1, p2, p3):
        return True
    if o2 == 0 and on_segment(p1, p2, p4):
        return True
    if o3 == 0 and on_segment(p3, p4, p1):
        return True
    if o4 == 0 and on_segment(p3, p4, p2):
        return True
    return False


def _segment_crosses_rect(x1: float, y1: float, x2: float, y2: float,
                           rect: tuple[float, float, float, float], margin: float = 8.0) -> bool:
    """Whether the straight line from (x1,y1) to (x2,y2) crosses an obstacle's box."""
    x, y, w, h = rect
    x -= margin
    y -= margin
    w += 2 * margin
    h += 2 * margin
    p1, p2 = (x1, y1), (x2, y2)
    if _point_in_rect(x1, y1, (x, y, w, h)) or _point_in_rect(x2, y2, (x, y, w, h)):
        return True
    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    for i in range(4):
        if _segments_intersect(p1, p2, corners[i], corners[(i + 1) % 4]):
            return True
    return False


def _anchor_style(side: str, frac: float) -> tuple[float, float]:
    """Fractional (X, Y) anchor point (0..1 of the box) for a given side + offset."""
    frac = min(max(frac, 0.08), 0.92)
    if side == "right":
        return 1.0, frac
    if side == "left":
        return 0.0, frac
    if side == "bottom":
        return frac, 1.0
    return frac, 0.0  # "top"


class _ObstacleRouter:
    """Grid-based orthogonal (Manhattan) router used for edges whose direct
    line would cross another component.

    Builds a coarse occupancy grid over the diagram's bounding box, marking
    every *other* component's box (inflated by a small margin) as blocked,
    and finds a shortest 4-directional path from an exit anchor to an entry
    anchor with A*. A shared "congestion" cost discourages (without
    forbidding) later edges from reusing cells already used by earlier
    routed edges, so multiple detours fan out into separate lanes instead
    of overlapping each other.
    """

    def __init__(self, rects: dict[str, tuple[float, float, float, float]], cell: float = 15.0, margin: float = 50.0):
        self.cell = cell
        xs = [x for x, _, _, _ in rects.values()] + [x + w for x, _, w, _ in rects.values()]
        ys = [y for _, y, _, _ in rects.values()] + [y + h for _, y, _, h in rects.values()]
        self.min_x = (min(xs) if xs else 0) - margin
        self.min_y = (min(ys) if ys else 0) - margin
        max_x = (max(xs) if xs else 0) + margin
        max_y = (max(ys) if ys else 0) + margin
        self.cols = max(1, int(math.ceil((max_x - self.min_x) / cell)))
        self.rows = max(1, int(math.ceil((max_y - self.min_y) / cell)))
        self.rects = rects
        self.congestion: dict[tuple[int, int], int] = {}

    def _cell_of(self, px: float, py: float) -> tuple[int, int]:
        r = min(max(int((py - self.min_y) / self.cell), 0), self.rows - 1)
        c = min(max(int((px - self.min_x) / self.cell), 0), self.cols - 1)
        return r, c

    def _cell_center(self, r: int, c: int) -> tuple[float, float]:
        return self.min_x + (c + 0.5) * self.cell, self.min_y + (r + 0.5) * self.cell

    def _blocked_grid(self, exclude: set[str], inflate: float = 6.0) -> list[list[bool]]:
        blocked = [[False] * self.cols for _ in range(self.rows)]
        for name, (x, y, w, h) in self.rects.items():
            if name in exclude:
                continue
            x0, y0 = x - inflate, y - inflate
            x1, y1 = x + w + inflate, y + h + inflate
            r0, c0 = self._cell_of(x0, y0)
            r1, c1 = self._cell_of(x1, y1)
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    blocked[r][c] = True
        return blocked

    def route(self, start_xy: tuple[float, float], goal_xy: tuple[float, float],
              exclude: set[str]) -> list[tuple[float, float]] | None:
        """Shortest obstacle-avoiding orthogonal path from start to goal.

        Returns a simplified list of waypoints (direction-change points
        only), or ``None`` if no path exists on the grid.
        """
        blocked = self._blocked_grid(exclude)
        start = self._cell_of(*start_xy)
        goal = self._cell_of(*goal_xy)

        def heuristic(a, b):
            return abs(a[0] - b[0]) + abs(a[1] - b[1])

        penalty = 4
        open_heap = [(heuristic(start, goal), 0, start)]
        came_from: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        best_cost = {start: 0}
        while open_heap:
            _, cost, cur = heapq.heappop(open_heap)
            if cur == goal:
                break
            if cost > best_cost.get(cur, math.inf):
                continue
            r, c = cur
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nr, nc = r + dr, c + dc
                if not (0 <= nr < self.rows and 0 <= nc < self.cols):
                    continue
                if blocked[nr][nc]:
                    continue
                step_cost = 1 + penalty * self.congestion.get((nr, nc), 0)
                new_cost = cost + step_cost
                if new_cost < best_cost.get((nr, nc), math.inf):
                    best_cost[(nr, nc)] = new_cost
                    came_from[(nr, nc)] = cur
                    heapq.heappush(open_heap, (new_cost + heuristic((nr, nc), goal), new_cost, (nr, nc)))

        if goal not in came_from:
            return None

        cells = []
        node = goal
        while node is not None:
            cells.append(node)
            node = came_from[node]
        cells.reverse()
        for cell in cells:
            self.congestion[cell] = self.congestion.get(cell, 0) + 1

        points = [self._cell_center(r, c) for r, c in cells]
        return _simplify_orthogonal_path(points)


def _simplify_orthogonal_path(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Collapse collinear runs, keeping only direction-change waypoints."""
    if len(points) <= 2:
        return points
    simplified = [points[0]]
    for i in range(1, len(points) - 1):
        x0, y0 = simplified[-1]
        x1, y1 = points[i]
        x2, y2 = points[i + 1]
        d1 = (x1 - x0 != 0, y1 - y0 != 0)
        d2 = (x2 - x1 != 0, y2 - y1 != 0)
        if d1 != d2:
            simplified.append(points[i])
    simplified.append(points[-1])
    return simplified


def positions(names: list[str], components: dict) -> dict[str, tuple[int, int]]:
    """Deterministic readable layout, specialized lightly for the Figure-39 topology."""
    preferred = {
        "dry_coolers": (80, 100),
        "cold_side_splitter": (310, 150),
        "borehole_field": (80, 430),
        "cold_side_mixer": (310, 430),
        "heat_pump": (560, 290),
        "hot_side_adder": (810, 180),
        "peak_load_heating": (1030, 180),
    }
    out = {}
    remaining = []
    for n in names:
        if n in preferred:
            out[n] = preferred[n]
        else:
            remaining.append(n)
    cols = 4
    for i, n in enumerate(remaining):
        out[n] = (80 + (i % cols) * 250, 650 + (i // cols) * 160)
    return out


def make_drawio(project: dict, output: Path, show_ports: bool = False) -> None:
    components = project.get("components", {})
    connections = project.get("connections", [])
    if not isinstance(components, dict):
        raise ValueError("'components' must be a JSON object")
    if not isinstance(connections, list):
        raise ValueError("'connections' must be a JSON array")

    mxfile = ET.Element("mxfile", {"host": "app.diagrams.net", "type": "device"})
    diagram = ET.SubElement(mxfile, "diagram", {"name": project.get("name", "GEMINI flow diagram")})
    model = ET.SubElement(diagram, "mxGraphModel", {
        "dx": "1200", "dy": "800", "grid": "1", "gridSize": "10", "guides": "1",
        "tooltips": "1", "connect": "1", "arrows": "1", "fold": "1", "page": "1",
        "pageScale": "1", "pageWidth": "1600", "pageHeight": "1000", "math": "0", "shadow": "0"
    })
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", {"id": "0"})
    ET.SubElement(root, "mxCell", {"id": "1", "parent": "0"})

    pos = positions(list(components), components)
    ids = {}
    next_id = 2

    for name, data in components.items():
        cid = str(next_id); next_id += 1; ids[name] = cid
        ctype = str(data.get("type", "component"))
        fill, stroke = COLORS.get(ctype, ("#f5f5f5", "#666666"))
        shape = "rhombus" if ctype in {"splitter", "mixer", "adder"} else "rounded=1"
        style = (
            f"{shape};whiteSpace=wrap;html=0;fillColor={fill};strokeColor={stroke};"
            "fontSize=14;fontStyle=1;align=center;verticalAlign=middle;"
        )
        cell = ET.SubElement(root, "mxCell", {
            "id": cid, "value": component_label(name, data), "style": style,
            "vertex": "1", "parent": "1"
        })
        x, y = pos[name]
        w, h = component_size(ctype)
        ET.SubElement(cell, "mxGeometry", {
            "x": str(x), "y": str(y), "width": str(w), "height": str(h), "as": "geometry"
        })

    rects = component_rects(components, pos)
    router = _ObstacleRouter(rects)

    # Fan out parallel edges between the same unordered pair of components (in
    # either direction) so they don't render stacked on top of one another.
    pair_groups: dict[frozenset, list[int]] = {}
    for i, conn in enumerate(connections):
        src, dst = conn.get("predecessor"), conn.get("successor")
        if src in ids and dst in ids:
            pair_groups.setdefault(frozenset((src, dst)), []).append(i)

    for i, conn in enumerate(connections):
        src, dst = conn.get("predecessor"), conn.get("successor")
        if src not in ids or dst not in ids:
            print(f"Warning: skipping connection {src!r} -> {dst!r}: component missing")
            continue
        ports = conn.get("ports")
        if ports is None:
            out_key, in_key = conn.get("predecessor_output"), conn.get("successor_input")
            ports = [[out_key, in_key]] if out_key and in_key else []
        label = ""
        if show_ports and ports:
            pairs = []
            for p in ports:
                if isinstance(p, list) and len(p) == 2:
                    pairs.append(f"{p[0]} -> {p[1]}")
            label = "\n".join(pairs)

        # Color edge by recognized hot/cold variable wording.
        low = label.lower()
        if "cold_" in low:
            stroke = "#00A6D6"
        elif "hot_" in low or "water_flow_rate" in low:
            stroke = "#D9534F"
        else:
            stroke = "#666666"

        group = pair_groups[frozenset((src, dst))]
        group_index = group.index(i)
        group_count = len(group)
        frac = (group_index + 1) / (group_count + 1)

        src_rect, dst_rect = rects[src], rects[dst]
        scx, scy = _rect_center(src_rect)
        dcx, dcy = _rect_center(dst_rect)
        obstacles = [r for n, r in rects.items() if n not in (src, dst)]

        ddx, ddy = dcx - scx, dcy - scy
        if abs(ddx) >= abs(ddy):
            exit_side = "right" if ddx > 0 else "left"
            entry_side = "left" if ddx > 0 else "right"
        else:
            exit_side = "bottom" if ddy > 0 else "top"
            entry_side = "top" if ddy > 0 else "bottom"
        exit_x, exit_y = _anchor_style(exit_side, frac)
        entry_x, entry_y = _anchor_style(entry_side, frac)
        ex_px, ex_py = _anchor_point(src_rect, exit_x, exit_y)
        en_px, en_py = _anchor_point(dst_rect, entry_x, entry_y)
        blocked = any(_segment_crosses_rect(ex_px, ex_py, en_px, en_py, r) for r in obstacles)

        points_xml = None
        if blocked:
            # Obstacle-avoiding orthogonal detour via a shared, congestion-
            # aware grid router, instead of a straight line through other
            # components.
            waypoints = router.route((ex_px, ex_py), (en_px, en_py), exclude={src, dst})
            if waypoints:
                points_xml = waypoints[1:-1]
        anchor_style = (
            f"exitX={exit_x};exitY={exit_y};exitDx=0;exitDy=0;exitPerimeter=0;"
            f"entryX={entry_x};entryY={entry_y};entryDx=0;entryDy=0;entryPerimeter=0;"
        )

        style = (
            f"edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=0;"
            f"strokeColor={stroke};strokeWidth=2;endArrow=block;endFill=1;fontSize=10;"
            f"labelBackgroundColor=#ffffff;{anchor_style}"
        )
        edge = ET.SubElement(root, "mxCell", {
            "id": str(next_id), "value": label, "style": style, "edge": "1", "parent": "1",
            "source": ids[src], "target": ids[dst]
        })
        next_id += 1
        geometry = ET.SubElement(edge, "mxGeometry", {"relative": "1", "as": "geometry"})
        if points_xml:
            points_el = ET.SubElement(geometry, "Array", {"as": "points"})
            for px, py in points_xml:
                ET.SubElement(points_el, "mxPoint", {"x": str(px), "y": str(py)})

    ET.indent(mxfile, space="  ")
    ET.ElementTree(mxfile).write(output, encoding="utf-8", xml_declaration=True)



def main() -> None:
    ap = argparse.ArgumentParser(description="Convert GEMINI JSON to editable draw.io XML")
    ap.add_argument("input", type=Path, help="GEMINI JSON input file")
    ap.add_argument("-o", "--output", type=Path, help="Output .drawio file")
    ap.add_argument("--show-ports", action="store_true", help="Show variable mappings as labels on arrows")
    args = ap.parse_args()

    with args.input.open("r", encoding="utf-8") as f:
        project = json.load(f)
    output = args.output or args.input.with_suffix(".drawio")
    make_drawio(project, output, show_ports=args.show_ports)
    print(f"Created: {output}")

if __name__ == "__main__":
    main()
