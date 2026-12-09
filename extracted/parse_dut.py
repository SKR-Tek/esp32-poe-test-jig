"""Parse the latest OLIMEX ESP32-PoE .kicad_pcb S-expression into dut_map.json.

Reference DUT: OLIMEX ESP32-POE, Apache-2.0
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
PCB_PATH = (
    ROOT
    / "dut_source"
    / "HARDWARE"
    / "ESP32-PoE-hardware-revision-M2"
    / "ESP32-PoE_Rev_M2.kicad_pcb"
)
OUT_PATH = Path(__file__).resolve().parent / "dut_map.json"

TARGET_KEEPOUTS = [
    "LAN_CON1",
    "UEXT1",
    "L4",
    "U6",
    "C25",
    "C27",
    "USB-UART1",
    "BAT1",
    "RST1",
    "BUT1",
]

# Logical test net name -> list of candidate KiCad net names (exact match first)
TARGET_NETS = {
    "+5V": ["+5V"],
    "+3V3": ["+3.3V"],
    "GND": ["GND"],
    "ESP_EN": ["/ESP_EN"],
    "GPIO0": ["/GPIO0"],
    "U0TXD": ["/GPIO1\\U0TXD"],
    "U0RXD": ["/GPIO3\\U0RXD"],
    "VBAT": ["Net-(U3-VBAT)"],
}


def parse_sexp(text: str) -> list[Any]:
    """Iterative S-expression parser for KiCad .kicad_pcb files."""
    stack: list[list[Any]] = [[]]
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
        elif ch == "(":
            new_list: list[Any] = []
            stack[-1].append(new_list)
            stack.append(new_list)
            i += 1
        elif ch == ")":
            stack.pop()
            i += 1
        elif ch == '"':
            i += 1
            buf: list[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt in ('"', "\\"):
                        buf.append(nxt)
                        i += 2
                        continue
                    if nxt == "n":
                        buf.append("\n")
                        i += 2
                        continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            stack[-1].append("".join(buf))
        else:
            start = i
            while i < n and text[i] not in " \t\r\n()\"":
                i += 1
            stack[-1].append(text[start:i])
    return stack[0][0]


def find_children(node: list[Any], tag: str) -> list[list[Any]]:
    return [c for c in node if isinstance(c, list) and c and c[0] == tag]


def find_child(node: list[Any], tag: str) -> list[Any] | None:
    for c in node:
        if isinstance(c, list) and c and c[0] == tag:
            return c
    return None


def get_layer(node: list[Any]) -> str | None:
    c = find_child(node, "layer")
    if c and len(c) >= 2:
        return str(c[1])
    return None


def kicad_transform(lx: float, ly: float, fx: float, fy: float, rot_deg: float) -> tuple[float, float]:
    """Transform footprint-local (lx, ly) to KiCad world (x, y).

    KiCad uses Y-down coordinates with CCW-positive rotation.
    """
    rad = math.radians(rot_deg)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    wx = fx + lx * cos_a + ly * sin_a
    wy = fy - lx * sin_a + ly * cos_a
    return wx, wy


def sample_arc(start: tuple[float, float], mid: tuple[float, float], end: tuple[float, float], steps: int = 8) -> list[tuple[float, float]]:
    """Sample a KiCad 3-point arc (start, mid, end) into polyline points."""
    x1, y1 = start
    x2, y2 = mid
    x3, y3 = end
    d = 2.0 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-9:
        return [start, end]
    ux = ((x1**2 + y1**2) * (y2 - y3) + (x2**2 + y2**2) * (y3 - y1) + (x3**2 + y3**2) * (y1 - y2)) / d
    uy = ((x1**2 + y1**2) * (x3 - x2) + (x2**2 + y2**2) * (x1 - x3) + (x3**2 + y3**2) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)

    a1 = math.atan2(y1 - uy, x1 - ux)
    a2 = math.atan2(y2 - uy, x2 - ux)
    a3 = math.atan2(y3 - uy, x3 - ux)

    def norm_angle(a: float) -> float:
        return a % (2.0 * math.pi)

    # Determine sweep direction so that a2 lies between a1 and a3
    da_ccw = (a3 - a1) % (2.0 * math.pi)
    dm_ccw = (a2 - a1) % (2.0 * math.pi)
    if dm_ccw <= da_ccw:
        sweep = da_ccw
    else:
        sweep = da_ccw - 2.0 * math.pi

    pts: list[tuple[float, float]] = []
    for k in range(steps + 1):
        ang = a1 + sweep * (k / steps)
        pts.append((ux + r * math.cos(ang), uy + r * math.sin(ang)))
    return pts


def extract_edge_cuts(root: list[Any]) -> list[list[tuple[float, float]]]:
    """Extract Edge.Cuts segments as polylines in KiCad world coordinates."""
    polylines: list[list[tuple[float, float]]] = []

    for gr in find_children(root, "gr_line"):
        if get_layer(gr) == "Edge.Cuts":
            s = find_child(gr, "start")
            e = find_child(gr, "end")
            if s and e:
                polylines.append([(float(s[1]), float(s[2])), (float(e[1]), float(e[2]))])

    for gr in find_children(root, "gr_arc"):
        if get_layer(gr) == "Edge.Cuts":
            s = find_child(gr, "start")
            m = find_child(gr, "mid")
            e = find_child(gr, "end")
            if s and m and e:
                pts = sample_arc(
                    (float(s[1]), float(s[2])),
                    (float(m[1]), float(m[2])),
                    (float(e[1]), float(e[2])),
                    steps=12,
                )
                polylines.append(pts)

    for gr in find_children(root, "gr_rect"):
        if get_layer(gr) == "Edge.Cuts":
            s = find_child(gr, "start")
            e = find_child(gr, "end")
            if s and e:
                x1, y1 = float(s[1]), float(s[2])
                x2, y2 = float(e[1]), float(e[2])
                polylines.append([(x1, y1), (x2, y1), (x2, y2), (x1, y2), (x1, y1)])

    return polylines


def chain_polylines(segments: list[list[tuple[float, float]]], tol: float = 0.05) -> list[tuple[float, float]]:
    """Chain unordered Edge.Cuts segments into a single closed polygon."""
    if not segments:
        return []
    remaining = [list(seg) for seg in segments]
    poly = remaining.pop(0)

    def dist(a: tuple[float, float], b: tuple[float, float]) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])

    while remaining:
        tail = poly[-1]
        best_idx = None
        best_rev = False
        best_d = 1e9
        for idx, seg in enumerate(remaining):
            d_start = dist(tail, seg[0])
            if d_start < best_d:
                best_d = d_start
                best_idx = idx
                best_rev = False
            d_end = dist(tail, seg[-1])
            if d_end < best_d:
                best_d = d_end
                best_idx = idx
                best_rev = True
        if best_idx is None or best_d > tol:
            break
        seg = remaining.pop(best_idx)
        if best_rev:
            seg.reverse()
        poly.extend(seg[1:])

    if len(poly) > 1 and dist(poly[0], poly[-1]) < tol:
        poly.pop()
    return poly


def get_footprint_ref(fp: list[Any]) -> str:
    for ft in find_children(fp, "fp_text"):
        if len(ft) >= 3 and ft[1] == "reference":
            return str(ft[2])
    for prop in find_children(fp, "property"):
        if len(prop) >= 3 and prop[1] == "Reference":
            return str(prop[2])
    return ""


def get_footprint_value(fp: list[Any]) -> str:
    for ft in find_children(fp, "fp_text"):
        if len(ft) >= 3 and ft[1] == "value":
            return str(ft[2])
    for prop in find_children(fp, "property"):
        if len(prop) >= 3 and prop[1] == "Value":
            return str(prop[2])
    return ""


def get_footprint_pose(fp: list[Any]) -> tuple[float, float, float]:
    at = find_child(fp, "at")
    if not at:
        return 0.0, 0.0, 0.0
    x = float(at[1])
    y = float(at[2])
    rot = float(at[3]) if len(at) >= 4 else 0.0
    return x, y, rot


def extract_footprint_bbox_kicad(fp: list[Any], preferred_layers: tuple[str, ...]) -> tuple[float, float, float, float] | None:
    """Compute world-space KiCad bounding box (min_x, min_y, max_x, max_y) for a footprint."""
    fx, fy, frot = get_footprint_pose(fp)
    pts: list[tuple[float, float]] = []

    for layer in preferred_layers:
        layer_pts: list[tuple[float, float]] = []
        for tag in ("fp_line", "fp_rect"):
            for item in find_children(fp, tag):
                if get_layer(item) != layer:
                    continue
                s = find_child(item, "start")
                e = find_child(item, "end")
                if s and e:
                    x1, y1 = float(s[1]), float(s[2])
                    x2, y2 = float(e[1]), float(e[2])
                    if tag == "fp_rect":
                        for lx, ly in [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]:
                            layer_pts.append(kicad_transform(lx, ly, fx, fy, frot))
                    else:
                        layer_pts.append(kicad_transform(x1, y1, fx, fy, frot))
                        layer_pts.append(kicad_transform(x2, y2, fx, fy, frot))
        for item in find_children(fp, "fp_poly"):
            if get_layer(item) != layer:
                continue
            pnode = find_child(item, "pts")
            if pnode:
                for xy in find_children(pnode, "xy"):
                    layer_pts.append(kicad_transform(float(xy[1]), float(xy[2]), fx, fy, frot))
        for item in find_children(fp, "fp_circle"):
            if get_layer(item) != layer:
                continue
            c = find_child(item, "center")
            e = find_child(item, "end")
            if c and e:
                cx, cy = float(c[1]), float(c[2])
                ex, ey = float(e[1]), float(e[2])
                r = math.hypot(ex - cx, ey - cy)
                for lx, ly in [(cx - r, cy - r), (cx + r, cy + r)]:
                    layer_pts.append(kicad_transform(lx, ly, fx, fy, frot))
        if layer_pts:
            pts.extend(layer_pts)
            break

    # Include pads so pins/tabs are always covered
    for pad in find_children(fp, "pad"):
        at = find_child(pad, "at")
        sz = find_child(pad, "size")
        if at and sz:
            px, py = float(at[1]), float(at[2])
            pw, ph = float(sz[1]), float(sz[2])
            for dx, dy in [(-pw / 2, -ph / 2), (pw / 2, ph / 2)]:
                pts.append(kicad_transform(px + dx, py + dy, fx, fy, frot))

    if not pts:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def main() -> None:
    text = PCB_PATH.read_text(encoding="utf-8")
    root = parse_sexp(text)

    # Aux origin
    aux_origin = None
    setup = find_child(root, "setup")
    if setup:
        aux = find_child(setup, "aux_axis_origin")
        if aux and len(aux) >= 3:
            aux_origin = [float(aux[1]), float(aux[2])]

    # 1. Edge.Cuts polygon & bounding box
    edge_segs = extract_edge_cuts(root)
    poly_kicad = chain_polylines(edge_segs)
    xs = [p[0] for p in poly_kicad]
    ys = [p[1] for p in poly_kicad]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    board_w = round(max_x - min_x, 4)
    board_h = round(max_y - min_y, 4)

    def to_cad(kx: float, ky: float) -> tuple[float, float]:
        """Normalize to board bottom-left in top-view CAD coordinates (+X right, +Y up)."""
        return round(kx - min_x, 4), round(max_y - ky, 4)

    poly_cad = [list(to_cad(x, y)) for x, y in poly_kicad]

    # 2. Mounting holes, 3. Test net pads, 4. Keepout bounding boxes
    mounting_holes: list[dict[str, Any]] = []
    net_pads: dict[str, list[dict[str, Any]]] = {k: [] for k in TARGET_NETS}
    keepouts: dict[str, dict[str, Any]] = {}

    for fp in find_children(root, "footprint"):
        fp_name = str(fp[1]) if len(fp) >= 2 else ""
        ref = get_footprint_ref(fp)
        val = get_footprint_value(fp)
        fx, fy, frot = get_footprint_pose(fp)

        # Mounting holes: NPTH pads or MountingHole footprints
        for pad in find_children(fp, "pad"):
            pad_num = str(pad[1]) if len(pad) >= 2 else ""
            pad_type = str(pad[2]) if len(pad) >= 3 else ""
            at = find_child(pad, "at")
            drill_node = find_child(pad, "drill")
            if at and drill_node and (pad_type == "np_thru_hole" or "mount" in fp_name.lower() or "mount" in ref.lower()):
                px, py = float(at[1]), float(at[2])
                wx, wy = kicad_transform(px, py, fx, fy, frot)
                cx, cy = to_cad(wx, wy)
                drill_d = float(drill_node[1]) if len(drill_node) >= 2 and drill_node[1] not in ("oval",) else float(drill_node[2])
                if ref.upper().startswith("MH") or "mount" in fp_name.lower() or "mount" in ref.lower():
                    mounting_holes.append({
                        "ref": ref,
                        "footprint": fp_name,
                        "pad": pad_num,
                        "type": pad_type,
                        "x": cx,
                        "y": cy,
                        "drill_mm": round(drill_d, 4),
                    })

            # Net pad matching
            net_node = find_child(pad, "net")
            if at and net_node and len(net_node) >= 3:
                net_name = str(net_node[2])
                for logical_name, candidates in TARGET_NETS.items():
                    if net_name in candidates:
                        px, py = float(at[1]), float(at[2])
                        wx, wy = kicad_transform(px, py, fx, fy, frot)
                        cx, cy = to_cad(wx, wy)
                        drill_mm = None
                        if drill_node and len(drill_node) >= 2:
                            try:
                                drill_mm = round(float(drill_node[1]), 4)
                            except ValueError:
                                pass
                        net_pads[logical_name].append({
                            "ref": ref,
                            "value": val,
                            "footprint": fp_name,
                            "pad": pad_num,
                            "pad_type": pad_type,
                            "net": net_name,
                            "x": cx,
                            "y": cy,
                            "drill_mm": drill_mm,
                        })

        # Keepout components
        if ref in TARGET_KEEPOUTS:
            bbox = extract_footprint_bbox_kicad(fp, ("F.CrtYd", "F.Fab", "F.SilkS"))
            if bbox:
                bx1, by1, bx2, by2 = bbox
                cad_x1, cad_y2 = to_cad(bx1, by1)  # top-left in KiCad -> (min_x, max_y) in CAD
                cad_x2, cad_y1 = to_cad(bx2, by2)  # bottom-right in KiCad -> (max_x, min_y) in CAD
                w = round(cad_x2 - cad_x1, 4)
                h = round(cad_y2 - cad_y1, 4)
                keepouts[ref] = {
                    "ref": ref,
                    "value": val,
                    "footprint": fp_name,
                    "x": cad_x1,
                    "y": cad_y1,
                    "width": w,
                    "height": h,
                    "center_x": round((cad_x1 + cad_x2) / 2.0, 4),
                    "center_y": round((cad_y1 + cad_y2) / 2.0, 4),
                }

    # Select best test pad per net (prefer perimeter headers UEXT1 / EXT* / GPIO* / BAT1 / thru_hole pads)
    selected_test_pads: dict[str, dict[str, Any]] = {}
    for logical_name, pads in net_pads.items():
        def pad_score(p: dict[str, Any]) -> tuple[int, int, str]:
            r = p["ref"].upper()
            if r.startswith("EXT"):
                cat = 0
            elif r.startswith("UEXT"):
                cat = 1
            elif r.startswith("BAT"):
                cat = 2
            elif r.startswith(("CON", "J")):
                cat = 3
            else:
                cat = 4
            is_th = 0 if p["pad_type"] == "thru_hole" else 1
            return (cat, is_th, r)

        ranked = sorted(pads, key=pad_score)
        selected_test_pads[logical_name] = {
            "primary": ranked[0] if ranked else None,
            "all_candidates": ranked,
        }

    out = {
        "attribution": "Reference DUT: OLIMEX ESP32-POE, Apache-2.0",
        "source_pcb": str(PCB_PATH.relative_to(ROOT)).replace("\\", "/"),
        "coordinate_system": {
            "units": "mm",
            "origin": "board_bottom_left_top_view",
            "axes": "+X right, +Y up (converted from KiCad Y-down)",
            "kicad_bbox": {
                "min_x": round(min_x, 4),
                "min_y": round(min_y, 4),
                "max_x": round(max_x, 4),
                "max_y": round(max_y, 4),
            },
            "kicad_aux_axis_origin": aux_origin,
        },
        "board_outline": {
            "width_mm": board_w,
            "height_mm": board_h,
            "bbox": {"x": 0.0, "y": 0.0, "width": board_w, "height": board_h},
            "polygon_vertices": poly_cad,
        },
        "mounting_holes": mounting_holes,
        "test_net_pads": selected_test_pads,
        "keepout_components": keepouts,
    }

    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Wrote {OUT_PATH}")
    print(f"Board: {board_w} x {board_h} mm, {len(poly_cad)} outline vertices")
    print(f"Mounting holes: {len(mounting_holes)}")
    for mh in mounting_holes:
        print(f"  {mh['ref']} ({mh['type']}): x={mh['x']}, y={mh['y']}, drill={mh['drill_mm']}")
    print("Primary test pads:")
    for k, v in selected_test_pads.items():
        p = v["primary"]
        if p:
            print(f"  {k}: {p['ref']}.{p['pad']} ({p['pad_type']}) @ ({p['x']}, {p['y']}) [{len(v['all_candidates'])} total]")
        else:
            print(f"  {k}: NOT FOUND")
    print(f"Keepouts found: {len(keepouts)}/{len(TARGET_KEEPOUTS)}")
    for k in TARGET_KEEPOUTS:
        ko = keepouts.get(k)
        if ko:
            print(f"  {k}: x={ko['x']}, y={ko['y']}, w={ko['width']}, h={ko['height']}")
        else:
            print(f"  {k}: MISSING")


if __name__ == "__main__":
    main()
