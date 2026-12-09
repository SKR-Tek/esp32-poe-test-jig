"""Generate 3 laser-cuttable 3mm acrylic fixture plates from dut_map.json.

Reference DUT: OLIMEX ESP32-POE, Apache-2.0
"""

from __future__ import annotations

import json
from pathlib import Path

import cadquery as cq


ROOT = Path(__file__).resolve().parent.parent
DUT_MAP_PATH = ROOT / "extracted" / "dut_map.json"
OUT_DIR = Path(__file__).resolve().parent / "out"

ACRYLIC_THICKNESS_MM = 3.0
PLATE_W_MM = 100.0
PLATE_H_MM = 120.0
CORNER_FILLET_MM = 4.0

# 4 corner M4 standoff / guide-post holes
STANDOFF_INSET_MM = 8.0
M4_CLEARANCE_D_MM = 4.3
M4_SLIP_D_MM = 4.5

# DUT registration guide pins (2.2 mm DUT holes -> 2.1 mm pin for 0.1 mm clearance)
GUIDE_PIN_PRESS_D_MM = 2.1
GUIDE_PIN_CLEAR_D_MM = 2.5

# Keepout margin around tall top-side components
KEEPOUT_MARGIN_MM = 1.25

# GH-201A horizontal toggle clamp M4 mounting pattern (16 mm x 14 mm pitch)
# Mounted on extended base_plate (X_max = 92.0 mm) clear of carrier_pcb (X_max = 64.0 mm)
BASE_PLATE_X_MAX_MM = 92.0
GH201A_PITCH_X_MM = 16.0
GH201A_PITCH_Y_MM = 14.0
GH201A_CENTER_XY_MM = (76.0, 40.0)  # X=[68.0, 84.0], Y=[33.0, 47.0]

# Carrier PCB J1 (2x20 2.54 mm IDC header) clearance cutout (+1.5 mm margin on all sides)
J1_CENTER_XY_MM = (-21.88, 40.0)
J1_SIZE_XY_MM = (9.10, 58.46)
J1_MARGIN_MM = 1.5
INNER_FILLET_MM = 1.5


def make_plate_blank(cx: float, cy: float, width_mm: float = PLATE_W_MM) -> cq.Workplane:
    return (
        cq.Workplane("XY")
        .center(cx, cy)
        .rect(width_mm, PLATE_H_MM)
        .extrude(ACRYLIC_THICKNESS_MM)
        .edges("|Z")
        .fillet(CORNER_FILLET_MM)
    )


def corner_hole_positions(cx: float, cy: float) -> list[tuple[float, float]]:
    dx = PLATE_W_MM / 2.0 - STANDOFF_INSET_MM
    dy = PLATE_H_MM / 2.0 - STANDOFF_INSET_MM
    return [
        (cx - dx, cy - dy),
        (cx + dx, cy - dy),
        (cx + dx, cy + dy),
        (cx - dx, cy + dy),
    ]


def gh201a_hole_positions(clamp_cx: float, clamp_cy: float) -> list[tuple[float, float]]:
    hx = GH201A_PITCH_X_MM / 2.0
    hy = GH201A_PITCH_Y_MM / 2.0
    return [
        (clamp_cx - hx, clamp_cy - hy),
        (clamp_cx + hx, clamp_cy - hy),
        (clamp_cx + hx, clamp_cy + hy),
        (clamp_cx - hx, clamp_cy + hy),
    ]


def cut_holes(wp: cq.Workplane, pts: list[tuple[float, float]], diameter: float) -> cq.Workplane:
    if not pts:
        return wp
    cutter = (
        cq.Workplane("XY")
        .pushPoints(pts)
        .circle(diameter / 2.0)
        .extrude(ACRYLIC_THICKNESS_MM + 2.0)
        .translate((0.0, 0.0, -1.0))
    )
    return wp.cut(cutter)


def cut_rect(
    wp: cq.Workplane,
    rcx: float,
    rcy: float,
    rw: float,
    rh: float,
    fillet_r: float = 0.0,
) -> cq.Workplane:
    cutter = cq.Workplane("XY").center(rcx, rcy).rect(rw, rh).extrude(ACRYLIC_THICKNESS_MM + 2.0)
    if fillet_r > 0.0:
        cutter = cutter.edges("|Z").fillet(fillet_r)
    cutter = cutter.translate((0.0, 0.0, -1.0))
    return wp.cut(cutter)


def cut_bounds(
    wp: cq.Workplane,
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    fillet_r: float = 0.0,
) -> cq.Workplane:
    return cut_rect(
        wp,
        0.5 * (x_min + x_max),
        0.5 * (y_min + y_max),
        x_max - x_min,
        y_max - y_min,
        fillet_r=fillet_r,
    )


def build_base_plate(
    cx: float,
    cy: float,
    corners: list[tuple[float, float]],
    mh_pts: list[tuple[float, float]],
    clamp_pts: list[tuple[float, float]],
) -> cq.Workplane:
    # Extended right edge (X_min=-36.0 to X_max=92.0 -> width=128.0 mm, center_x=28.0 mm)
    base_x_min = cx - PLATE_W_MM / 2.0
    base_w = BASE_PLATE_X_MAX_MM - base_x_min
    base_cx = 0.5 * (base_x_min + BASE_PLATE_X_MAX_MM)
    plate = make_plate_blank(base_cx, cy, width_mm=base_w)
    plate = cut_holes(plate, corners, M4_CLEARANCE_D_MM)
    plate = cut_holes(plate, mh_pts, GUIDE_PIN_PRESS_D_MM)
    plate = cut_holes(plate, clamp_pts, M4_CLEARANCE_D_MM)
    return plate


def build_registration_plate(
    cx: float,
    cy: float,
    corners: list[tuple[float, float]],
    mh_pts: list[tuple[float, float]],
    test_pads: dict,
) -> cq.Workplane:
    plate = make_plate_blank(cx, cy)
    plate = cut_holes(plate, corners, M4_CLEARANCE_D_MM)
    plate = cut_holes(plate, mh_pts, GUIDE_PIN_PRESS_D_MM)

    # Relief cutouts for downward-protruding DUT headers (EXT1/EXT2, Z=-8.62 mm)
    # and under-board leads (LAN_CON1 tabs, C25/C27, D1/D8, BAT1, MICRO_SD1)
    # EXT1 slot also clears all 7 EXT1 pogo-pin locations (X=1.29, Y=29.15..46.93)
    plate = cut_bounds(plate, -0.8, 3.4, 21.8, 49.2, fillet_r=0.8)    # EXT1 + 7 pogos
    plate = cut_bounds(plate, 24.6, 28.8, 21.8, 49.2, fillet_r=0.8)   # EXT2
    plate = cut_bounds(plate, -0.8, 5.2, -0.9, 6.7, fillet_r=0.8)     # BAT1 + VBAT pogo
    plate = cut_bounds(plate, 7.5, 29.0, -6.2, 16.8, fillet_r=1.0)    # LAN_CON1 tabs
    plate = cut_bounds(plate, 1.8, 9.4, 31.7, 39.4, fillet_r=0.8)     # C25 leads
    plate = cut_bounds(plate, 18.2, 25.8, 34.0, 41.6, fillet_r=0.8)   # C27 leads
    plate = cut_bounds(plate, 3.2, 7.0, 38.3, 44.7, fillet_r=0.6)     # D1 leads
    plate = cut_bounds(plate, 24.2, 28.0, 10.5, 16.9, fillet_r=0.6)   # D8 leads
    plate = cut_bounds(plate, 7.8, 20.6, 60.2, 77.2, fillet_r=1.0)    # MICRO_SD1

    # Ensure every pogo-pin location has explicit clearance
    if test_pads:
        pogo_pts = [
            (v["primary"]["x"], v["primary"]["y"])
            for v in test_pads.values()
            if v.get("primary")
        ]
        plate = cut_holes(plate, pogo_pts, 2.0)

    # Right-edge clearance notch matching pressure_plate for GH-201A linkage
    plate = cut_bounds(plate, 48.0, 66.0, 22.0, 58.0, fillet_r=INNER_FILLET_MM)
    # Clearance cutout for Carrier PCB J1 (2x20 IDC header)
    plate = cut_rect(
        plate,
        J1_CENTER_XY_MM[0],
        J1_CENTER_XY_MM[1],
        J1_SIZE_XY_MM[0] + 2.0 * J1_MARGIN_MM,
        J1_SIZE_XY_MM[1] + 2.0 * J1_MARGIN_MM,
        fillet_r=INNER_FILLET_MM,
    )
    return plate


def build_pressure_plate(
    cx: float,
    cy: float,
    corners: list[tuple[float, float]],
    mh_pts: list[tuple[float, float]],
) -> cq.Workplane:
    plate = make_plate_blank(cx, cy)
    plate = cut_holes(plate, corners, M4_SLIP_D_MM)
    plate = cut_holes(plate, mh_pts, GUIDE_PIN_CLEAR_D_MM)

    # Clearance cutout for Carrier PCB J1 (2x20 IDC header) so ribbon cable plugs in unobstructed
    plate = cut_rect(
        plate,
        J1_CENTER_XY_MM[0],
        J1_CENTER_XY_MM[1],
        J1_SIZE_XY_MM[0] + 2.0 * J1_MARGIN_MM,
        J1_SIZE_XY_MM[1] + 2.0 * J1_MARGIN_MM,
        fillet_r=INNER_FILLET_MM,
    )

    # Single merged Lower+Mid opening (LAN_CON1 + BAT1 + USB-UART1 + L4 + C25 + C27 + UEXT1)
    # Eliminates all <3.5 mm acrylic bridges; U6/RST1/BUT1 clear 24.3 mm underside without cutouts
    plate = cut_bounds(plate, -1.26, 29.57, -6.95, 52.47, fillet_r=INNER_FILLET_MM)

    # Right-edge GH-201A toggle clamp notch (X=[48.0, 64.0], Y=[22.0, 58.0])
    # Leaves 18.43 mm solid acrylic landing pad (X=[29.57, 48.0]) under the clamp spindle
    plate = cut_bounds(plate, 48.0, 66.0, 22.0, 58.0, fillet_r=INNER_FILLET_MM)
    return plate


def export_plate(plate: cq.Workplane, name: str) -> None:
    step_path = OUT_DIR / f"{name}.step"
    dxf_path = OUT_DIR / f"{name}.dxf"
    cq.exporters.export(plate, str(step_path))
    # Export 2D top-face projection for laser cutting
    cq.exporters.export(plate.faces(">Z"), str(dxf_path))
    print(f"Exported {step_path.name} and {dxf_path.name}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dut = json.loads(DUT_MAP_PATH.read_text(encoding="utf-8"))

    board_w = dut["board_outline"]["width_mm"]
    board_h = dut["board_outline"]["height_mm"]
    cx = board_w / 2.0
    cy = board_h / 2.0

    corners = corner_hole_positions(cx, cy)
    mh_pts = [(m["x"], m["y"]) for m in dut["mounting_holes"]]

    clamp_cx, clamp_cy = GH201A_CENTER_XY_MM
    clamp_pts = gh201a_hole_positions(clamp_cx, clamp_cy)

    base_plate = build_base_plate(cx, cy, corners, mh_pts, clamp_pts)
    reg_plate = build_registration_plate(
        cx, cy, corners, mh_pts, dut["test_net_pads"]
    )
    pressure_plate = build_pressure_plate(cx, cy, corners, mh_pts)

    export_plate(base_plate, "base_plate")
    export_plate(reg_plate, "dut_registration_plate")
    export_plate(pressure_plate, "pressure_plate")


if __name__ == "__main__":
    main()
