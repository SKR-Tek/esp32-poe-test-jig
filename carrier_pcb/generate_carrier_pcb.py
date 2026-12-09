"""Generate the 2-layer KiCad carrier PCB for the OLIMEX ESP32-POE test jig.

Reference DUT: OLIMEX ESP32-POE, Apache-2.0
"""

from __future__ import annotations

import json
import math
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DUT_MAP_PATH = ROOT / "extracted" / "dut_map.json"
OUT_DIR = Path(__file__).resolve().parent
PCB_PATH = OUT_DIR / "esp32_poe_carrier.kicad_pcb"
PRO_PATH = OUT_DIR / "esp32_poe_carrier.kicad_pro"

# Fixture plate geometry (matching mech_fixture/build_fixture.py)
PLATE_W_MM = 100.0
PLATE_H_MM = 120.0
CORNER_FILLET_MM = 4.0
STANDOFF_INSET_MM = 8.0
M4_CLEARANCE_D_MM = 4.3
GUIDE_PIN_D_MM = 2.1

GH201A_PITCH_X_MM = 16.0
GH201A_PITCH_Y_MM = 14.0
GH201A_CENTER_OFFSET_X_MM = 32.0

# KiCad sheet placement offset:
# CAD (x_cad, y_cad) -> KiCad (x_cad + 100.0, 140.0 - y_cad)
OFFSET_X = 100.0
OFFSET_Y = 140.0


def uid() -> str:
    return str(uuid.uuid4())


def to_kicad(x_cad: float, y_cad: float) -> tuple[float, float]:
    return round(x_cad + OFFSET_X, 4), round(OFFSET_Y - y_cad, 4)


def make_board_outline(cx_cad: float, cy_cad: float) -> str:
    """Create rounded-rectangle Edge.Cuts segments matching base_plate.dxf."""
    x0 = cx_cad - PLATE_W_MM / 2.0
    x1 = cx_cad + PLATE_W_MM / 2.0
    y0 = cy_cad - PLATE_H_MM / 2.0
    y1 = cy_cad + PLATE_H_MM / 2.0
    r = CORNER_FILLET_MM
    k_diag = r * (1.0 - math.sqrt(2.0) / 2.0)

    lines = [
        ((x0 + r, y0), (x1 - r, y0)),
        ((x1, y0 + r), (x1, y1 - r)),
        ((x1 - r, y1), (x0 + r, y1)),
        ((x0, y1 - r), (x0, y0 + r)),
    ]
    arcs = [
        ((x1 - r, y0), (x1 - k_diag, y0 + k_diag), (x1, y0 + r)),
        ((x1, y1 - r), (x1 - k_diag, y1 - k_diag), (x1 - r, y1)),
        ((x0 + r, y1), (x0 + k_diag, y1 - k_diag), (x0, y1 - r)),
        ((x0, y0 + r), (x0 + k_diag, y0 + k_diag), (x0 + r, y0)),
    ]

    out: list[str] = []
    for p1, p2 in lines:
        kx1, ky1 = to_kicad(*p1)
        kx2, ky2 = to_kicad(*p2)
        out.append(
            f'  (gr_line (start {kx1} {ky1}) (end {kx2} {ky2}) '
            f'(stroke (width 0.1) (type solid)) (layer "Edge.Cuts") (tstamp "{uid()}"))'
        )
    for p1, pm, p2 in arcs:
        kx1, ky1 = to_kicad(*p1)
        kxm, kym = to_kicad(*pm)
        kx2, ky2 = to_kicad(*p2)
        out.append(
            f'  (gr_arc (start {kx1} {ky1}) (mid {kxm} {kym}) (end {kx2} {ky2}) '
            f'(stroke (width 0.1) (type solid)) (layer "Edge.Cuts") (tstamp "{uid()}"))'
        )
    return "\n".join(out)


def make_mounting_hole(ref: str, x_cad: float, y_cad: float, drill_mm: float, label: str) -> str:
    kx, ky = to_kicad(x_cad, y_cad)
    crtyd_r = round(drill_mm / 2.0 + 0.5, 3)
    return f"""  (footprint "MountingHole:MountingHole_{drill_mm}mm" (layer "F.Cu")
    (tstamp "{uid()}")
    (at {kx} {ky})
    (descr "{label}")
    (attr exclude_from_pos_files exclude_from_bom)
    (fp_text reference "{ref}" (at 0 {-crtyd_r - 1.2}) (layer "F.SilkS")
      (effects (font (size 0.8 0.8) (thickness 0.15)))
      (tstamp "{uid()}")
    )
    (fp_text value "{label}" (at 0 {crtyd_r + 1.2}) (layer "F.Fab")
      (effects (font (size 0.8 0.8) (thickness 0.15)))
      (tstamp "{uid()}")
    )
    (fp_circle (center 0 0) (end {crtyd_r} 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") (tstamp "{uid()}"))
    (pad "" np_thru_hole circle (at 0 0) (size {drill_mm} {drill_mm}) (drill {drill_mm}) (layers "*.Cu" "*.Mask") (tstamp "{uid()}"))
  )"""


def make_fiducial(ref: str, x_cad: float, y_cad: float) -> str:
    kx, ky = to_kicad(x_cad, y_cad)
    return f"""  (footprint "Fiducial:Fiducial_1mm_Mask2mm" (layer "F.Cu")
    (tstamp "{uid()}")
    (at {kx} {ky})
    (attr smd)
    (fp_text reference "{ref}" (at 0 -1.8) (layer "F.SilkS")
      (effects (font (size 0.8 0.8) (thickness 0.15)))
      (tstamp "{uid()}")
    )
    (fp_text value "FID" (at 0 1.8) (layer "F.Fab")
      (effects (font (size 0.8 0.8) (thickness 0.15)))
      (tstamp "{uid()}")
    )
    (fp_circle (center 0 0) (end 1.25 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") (tstamp "{uid()}"))
    (pad "1" smd circle (at 0 0) (size 1.0 1.0) (layers "F.Cu" "F.Mask") (solder_mask_margin 0.5) (tstamp "{uid()}"))
  )"""


def make_pogo_receptacle(ref: str, x_cad: float, y_cad: float, net_id: int, net_name: str) -> str:
    kx, ky = to_kicad(x_cad, y_cad)
    return f"""  (footprint "SKR_Pogo:Pogo_Receptacle_R75-3W" (layer "F.Cu")
    (tstamp "{uid()}")
    (at {kx} {ky})
    (descr "Replaceable pogo receptacle R75-3W + P75 probe")
    (attr through_hole)
    (fp_text reference "{ref}" (at 2.0 0) (layer "F.SilkS")
      (effects (font (size 0.8 0.8) (thickness 0.15)))
      (tstamp "{uid()}")
    )
    (fp_text value "{net_name}" (at -2.2 0) (layer "F.Fab")
      (effects (font (size 0.8 0.8) (thickness 0.15)))
      (tstamp "{uid()}")
    )
    (fp_circle (center 0 0) (end 1.15 0) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") (tstamp "{uid()}"))
    (pad "1" thru_hole circle (at 0 0) (size 2.15 2.15) (drill 1.35) (layers "*.Cu" "*.Mask")
      (net {net_id} "{net_name}") (tstamp "{uid()}"))
  )"""


def make_idc_header_2x20(
    ref: str,
    x_cad: float,
    y_cad: float,
    pin_nets: dict[int, tuple[int, str]],
) -> str:
    """Create a standard 2x20 2.54 mm IDC vertical box header footprint."""
    kx, ky = to_kicad(x_cad, y_cad)
    # Center the 2x20 array around (0, 0) in footprint local coords:
    # Odd pins (1,3..39) on left column x = -1.27, Even pins (2,4..40) on right column x = +1.27
    # Row 0 (pins 1,2) at top (local y = -24.13 in KiCad Y-down), Row 19 (pins 39,40) at bottom (local y = +24.13)
    pads: list[str] = []
    for row in range(20):
        ly = round(-24.13 + row * 2.54, 4)
        for col, lx in enumerate((-1.27, 1.27)):
            pin_num = row * 2 + col + 1
            shape = "rect" if pin_num == 1 else "oval"
            net_id, net_name = pin_nets.get(pin_num, (0, ""))
            net_str = f'(net {net_id} "{net_name}") ' if net_id > 0 else ""
            pads.append(
                f'    (pad "{pin_num}" thru_hole {shape} (at {lx} {ly}) (size 1.7 1.7) (drill 1.0) '
                f'(layers "*.Cu" "*.Mask") {net_str}(tstamp "{uid()}"))'
            )

    pads_block = "\n".join(pads)
    return f"""  (footprint "Connector_IDC:IDC-Header_2x20_P2.54mm_Vertical" (layer "F.Cu")
    (tstamp "{uid()}")
    (at {kx} {ky})
    (descr "2x20 2.54mm IDC controller header")
    (attr through_hole)
    (fp_text reference "{ref}" (at 0 -30.5) (layer "F.SilkS")
      (effects (font (size 1.0 1.0) (thickness 0.15)))
      (tstamp "{uid()}")
    )
    (fp_text value "IDC_2x20_2.54mm" (at 0 30.5) (layer "F.Fab")
      (effects (font (size 1.0 1.0) (thickness 0.15)))
      (tstamp "{uid()}")
    )
    (fp_rect (start -4.5 -29.2) (end 4.5 29.2) (stroke (width 0.12) (type solid)) (fill none) (layer "F.SilkS") (tstamp "{uid()}"))
    (fp_rect (start -5.0 -29.7) (end 5.0 29.7) (stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd") (tstamp "{uid()}"))
{pads_block}
    (model "C:/Program Files/KiCad/10.0/share/kicad/3dmodels/Connector_IDC.3dshapes/IDC-Header_2x20_P2.54mm_Vertical.step"
      (offset (xyz -1.27 24.13 0))
      (scale (xyz 1 1 1))
      (rotate (xyz 0 0 0))
    )
  )"""


def make_segment(p1_cad: tuple[float, float], p2_cad: tuple[float, float], width: float, layer: str, net_id: int) -> str:
    x1, y1 = to_kicad(*p1_cad)
    x2, y2 = to_kicad(*p2_cad)
    return (
        f'  (segment (start {x1} {y1}) (end {x2} {y2}) (width {width}) '
        f'(layer "{layer}") (net {net_id}) (tstamp "{uid()}"))'
    )


def make_via(x_cad: float, y_cad: float, net_id: int) -> str:
    kx, ky = to_kicad(x_cad, y_cad)
    return (
        f'  (via (at {kx} {ky}) (size 0.7) (drill 0.3) (layers "F.Cu" "B.Cu") '
        f'(net {net_id}) (tstamp "{uid()}"))'
    )


def main() -> None:
    dut = json.loads(DUT_MAP_PATH.read_text(encoding="utf-8"))
    board_w = dut["board_outline"]["width_mm"]
    board_h = dut["board_outline"]["height_mm"]
    cx_cad = board_w / 2.0
    cy_cad = board_h / 2.0

    # Define nets
    nets = [
        (0, ""),
        (1, "GND"),
        (2, "+5V"),
        (3, "+3V3"),
        (4, "ESP_EN"),
        (5, "GPIO0"),
        (6, "U0TXD"),
        (7, "U0RXD"),
        (8, "VBAT"),
    ]
    net_id_by_name = {name: nid for nid, name in nets}

    # Pogo receptacles from dut_map.json
    pogo_order = ["+5V", "+3V3", "GND", "ESP_EN", "GPIO0", "U0TXD", "U0RXD", "VBAT"]
    pogo_coords: dict[str, tuple[float, float]] = {}
    footprints: list[str] = []

    for idx, net_name in enumerate(pogo_order, start=1):
        pad_info = dut["test_net_pads"][net_name]["primary"]
        px, py = pad_info["x"], pad_info["y"]
        pogo_coords[net_name] = (px, py)
        footprints.append(make_pogo_receptacle(f"P{idx}", px, py, net_id_by_name[net_name], net_name))

    # 2x20 IDC Header at x_cad = -22.0, y_cad = 40.0
    j1_x_cad = -22.0
    j1_y_cad = cy_cad
    # Map even pins 2..16 to the 8 test nets in top-to-bottom order so traces never cross
    even_net_map = {
        2: "+5V",
        4: "+3V3",
        6: "GND",
        8: "ESP_EN",
        10: "GPIO0",
        12: "U0TXD",
        14: "U0RXD",
        16: "VBAT",
    }
    j1_pin_nets: dict[int, tuple[int, str]] = {}
    for pin, nname in even_net_map.items():
        j1_pin_nets[pin] = (net_id_by_name[nname], nname)
    # Additional GND return pins on IDC header (including unused odd pins 1..15)
    for gnd_pin in (1, 3, 5, 7, 9, 11, 13, 15, 20, 25, 30, 34, 39):
        j1_pin_nets[gnd_pin] = (net_id_by_name["GND"], "GND")

    footprints.append(make_idc_header_2x20("J1", j1_x_cad, j1_y_cad, j1_pin_nets))

    # Corner M4 holes
    dx = PLATE_W_MM / 2.0 - STANDOFF_INSET_MM
    dy = PLATE_H_MM / 2.0 - STANDOFF_INSET_MM
    corners = [
        ("H1", cx_cad - dx, cy_cad - dy),
        ("H2", cx_cad + dx, cy_cad - dy),
        ("H3", cx_cad + dx, cy_cad + dy),
        ("H4", cx_cad - dx, cy_cad + dy),
    ]
    for ref, hx, hy in corners:
        footprints.append(make_mounting_hole(ref, hx, hy, M4_CLEARANCE_D_MM, "M4_Standoff"))

    # DUT registration guide-pin holes (MH1, MH2, MH3)
    for mh in dut["mounting_holes"]:
        footprints.append(make_mounting_hole(mh["ref"], mh["x"], mh["y"], GUIDE_PIN_D_MM, "DUT_GuidePin"))

    # 4 board fiducials
    fid_dx = PLATE_W_MM / 2.0 - 4.0
    fid_dy = PLATE_H_MM / 2.0 - 4.0
    for idx, (fx, fy) in enumerate(
        [
            (cx_cad - fid_dx, cy_cad - fid_dy),
            (cx_cad + fid_dx, cy_cad - fid_dy),
            (cx_cad + fid_dx, cy_cad + fid_dy),
            (cx_cad - fid_dx, cy_cad + fid_dy),
        ],
        start=1,
    ):
        footprints.append(make_fiducial(f"FID{idx}", fx, fy))

    # Route F.Cu traces cleanly from P1..P8 to J1 even pins 2..16 (zero crossovers)
    segments: list[str] = []
    vias: list[str] = []
    power_nets = {"+5V", "+3V3", "GND", "VBAT"}

    for pin, nname in even_net_map.items():
        row = (pin - 1) // 2
        # J1 even pin CAD coordinates (local y_kicad = -24.13 + row*2.54 -> y_cad = j1_y_cad - local_y_kicad)
        jx_cad = j1_x_cad + 1.27
        jy_cad = j1_y_cad - (-24.13 + row * 2.54)
        px_cad, py_cad = pogo_coords[nname]
        w = 0.5 if nname in power_nets else 0.3
        nid = net_id_by_name[nname]

        # 45-degree dogleg from J1 pin -> intermediate X -> Pogo pad
        mid_x = -8.0 - row * 1.1
        dy_seg = py_cad - jy_cad
        if abs(dy_seg) < 0.01:
            segments.append(make_segment((jx_cad, jy_cad), (px_cad, py_cad), w, "F.Cu", nid))
        else:
            # Horizontal from J1 to mid_x, then 45-deg or vertical/horizontal cleanly
            segments.append(make_segment((jx_cad, jy_cad), (mid_x, jy_cad), w, "F.Cu", nid))
            segments.append(make_segment((mid_x, jy_cad), (mid_x + 2.0, py_cad), w, "F.Cu", nid))
            segments.append(make_segment((mid_x + 2.0, py_cad), (px_cad, py_cad), w, "F.Cu", nid))

    # Add GND stitching vias connecting B.Cu ground pour around the board
    stitch_pts = [
        (cx_cad - 35.0, cy_cad - 35.0),
        (cx_cad - 35.0, cy_cad + 35.0),
        (cx_cad + 35.0, cy_cad - 35.0),
        (cx_cad + 35.0, cy_cad + 35.0),
        (cx_cad, cy_cad - 45.0),
        (cx_cad, cy_cad + 45.0),
        (-10.0, 41.85),
    ]
    for vx, vy in stitch_pts:
        vias.append(make_via(vx, vy, net_id_by_name["GND"]))

    # Solid B.Cu GND copper pour zone (inset 0.5 mm from board edges)
    zx0, zy0 = to_kicad(cx_cad - PLATE_W_MM / 2.0 + 0.5, cy_cad + PLATE_H_MM / 2.0 - 0.5)
    zx1, zy1 = to_kicad(cx_cad + PLATE_W_MM / 2.0 - 0.5, cy_cad - PLATE_H_MM / 2.0 + 0.5)
    gnd_zone = f"""  (zone (net 1) (net_name "GND") (layer "B.Cu") (tstamp "{uid()}") (hatch edge 0.5)
    (connect_pads yes (clearance 0.25))
    (min_thickness 0.25)
    (filled_areas_thickness no)
    (fill yes (thermal_gap 0.25) (thermal_bridge_width 0.3))
    (polygon
      (pts
        (xy {zx0} {zy0})
        (xy {zx1} {zy0})
        (xy {zx1} {zy1})
        (xy {zx0} {zy1})
      )
    )
  )"""

    # Silkscreen attribution, title, and J1 pinout legend
    tx, ty = to_kicad(cx_cad, cy_cad + PLATE_H_MM / 2.0 - 6.0)
    bx, by = to_kicad(cx_cad, cy_cad - PLATE_H_MM / 2.0 + 6.0)
    wx, wy = to_kicad(j1_x_cad, 74.0)
    j1_legend_lines: list[str] = []
    short_labels = {
        2: "P2:+5V",
        4: "P4:+3V3",
        6: "P6:GND",
        8: "P8:ESP_EN",
        10: "P10:GPIO0",
        12: "P12:U0TXD",
        14: "P14:U0RXD",
        16: "P16:VBAT",
    }
    for pin, lbl in short_labels.items():
        row = (pin - 1) // 2
        ly_cad = j1_y_cad - (-24.13 + row * 2.54)
        lx, ly = to_kicad(-27.4, ly_cad)
        j1_legend_lines.append(
            f'  (gr_text "{lbl}" (at {lx} {ly}) (layer "F.SilkS")\n'
            f'    (effects (font (size 0.8 0.8) (thickness 0.15)) (justify right)) (tstamp "{uid()}")\n'
            f'  )'
        )
    j1_legend_block = "\n".join(j1_legend_lines)
    silk_texts = f"""  (gr_text "SKR Tek Carrier PCB - ESP32-POE Test Jig" (at {tx} {ty}) (layer "F.SilkS")
    (effects (font (size 1.5 1.5) (thickness 0.25))) (tstamp "{uid()}")
  )
  (gr_text "Reference DUT: OLIMEX ESP32-POE, Apache-2.0" (at {bx} {by}) (layer "F.SilkS")
    (effects (font (size 1.2 1.2) (thickness 0.2))) (tstamp "{uid()}")
  )
  (gr_text "NOT RPi 40-PIN (P4=3V3)" (at {wx} {wy}) (layer "F.SilkS")
    (effects (font (size 0.85 0.85) (thickness 0.16))) (tstamp "{uid()}")
  )
{j1_legend_block}"""

    nets_block = "\n".join(f'  (net {nid} "{nname}")' for nid, nname in nets)
    pcb_text = f"""(kicad_pcb (version 20221018) (generator "skr_carrier_gen")

  (general
    (thickness 1.6)
  )

  (paper "A4")
  (title_block
    (title "ESP32-POE Carrier PCB")
    (date "2026-12-09")
    (rev "1.0")
    (company "SKR Tek")
    (comment 1 "Reference DUT: OLIMEX ESP32-POE, Apache-2.0")
  )

  (layers
    (0 "F.Cu" signal)
    (31 "B.Cu" signal)
    (32 "B.Adhes" user "B.Adhesive")
    (33 "F.Adhes" user "F.Adhesive")
    (34 "B.Paste" user)
    (35 "F.Paste" user)
    (36 "B.SilkS" user "B.Silkscreen")
    (37 "F.SilkS" user "F.Silkscreen")
    (38 "B.Mask" user)
    (39 "F.Mask" user)
    (40 "Dwgs.User" user "User.Drawings")
    (41 "Cmts.User" user "User.Comments")
    (42 "Eco1.User" user "User.Eco1")
    (43 "Eco2.User" user "User.Eco2")
    (44 "Edge.Cuts" user)
    (45 "Margin" user)
    (46 "B.CrtYd" user "B.Courtyard")
    (47 "F.CrtYd" user "F.Courtyard")
    (48 "B.Fab" user)
    (49 "F.Fab" user)
  )

  (setup
    (pad_to_mask_clearance 0.05)
    (pcbplotparams
      (layerselection 0x00010fc_ffffffff)
      (plot_on_all_layers_selection 0x0000000_00000000)
      (disableapertmacros false)
      (usegerberextensions false)
      (usegerberattributes true)
      (usegerberadvancedattributes true)
      (creategerberjobfile true)
      (svgprecision 4)
      (plotframeref false)
      (viasonmask false)
      (mode 1)
      (useauxorigin false)
      (hpglpennumber 1)
      (hpglpenspeed 20)
      (hpglpendiameter 15.000000)
      (dxfpolygonmode true)
      (dxfimperialunits true)
      (dxfusepcbnewfont true)
      (psnegative false)
      (psa4output false)
      (plotreference true)
      (plotvalue true)
      (plotinvisibletext false)
      (sketchpadsonfab false)
      (subtractmaskfromsilk false)
      (outputformat 1)
      (mirror false)
      (drillshape 1)
      (scaleselection 1)
      (outputdirectory "")
    )
  )

{nets_block}

{make_board_outline(cx_cad, cy_cad)}

{silk_texts}

{chr(10).join(footprints)}

{chr(10).join(segments)}

{chr(10).join(vias)}

{gnd_zone}

)
"""
    PCB_PATH.write_text(pcb_text, encoding="utf-8")

    # Minimal .kicad_pro for clean KiCad 10 CLI DRC & stackup
    pro_data = {
        "board": {
            "design_settings": {
                "rules": {
                    "min_clearance": 0.2,
                    "min_track_width": 0.2,
                    "min_via_diameter": 0.5,
                    "min_via_drill": 0.3,
                }
            }
        },
        "meta": {"filename": "esp32_poe_carrier.kicad_pro", "version": 1},
    }
    PRO_PATH.write_text(json.dumps(pro_data, indent=2), encoding="utf-8")
    print(f"Generated {PCB_PATH}")


if __name__ == "__main__":
    main()
