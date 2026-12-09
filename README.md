# SKR Tek — OLIMEX ESP32-POE Pogo-Pin Test Jig Platform

**Status: CAD, PCB, & Software Validated (Mock Hardware) — Ready for Rev 1.0 Fabrication**

![SKR Tek Clamping Animation](showcase/jig_clamping.gif)

Full-resolution clamping animation: [showcase/jig_clamping.mp4](showcase/jig_clamping.mp4)

---

## System Architecture

```mermaid
flowchart LR
    GUI["Host PySide6 Test Runner<br/>(test_runner/app.py)"] -->|"USB Serial (115200) / Mock"| CTRL["Test Controller Interface<br/>(INA226 + MOSFET Switch + UART)"]
    CTRL -->|"J1 2x20 2.54 mm Ribbon<br/>(Non-RPi: Pin 4 = +3V3)"| PCB["2-Layer Carrier PCB<br/>(esp32_poe_carrier.kicad_pcb)"]
    PCB -->|"8x Replaceable R75-3W / P75<br/>Pogo Pins (9.99 mm Span)"| DUT["OLIMEX ESP32-POE DUT<br/>(EXT1 + BAT1)"]
```

- **Mechanical Fixture (`mech_fixture/build_fixture.py`)**: 3 mm laser-cut clear cast acrylic stack (`base_plate` extended to `X_max = 92 mm`, `dut_registration_plate`, `pressure_plate`), `GH-201A` horizontal toggle clamp on a `12–14 mm` riser pressing onto an `18.43 mm` solid acrylic landing pad, `Ø 2.1 mm` DUT guide pins (`MH1–MH3`), corner M4 guide posts with sliding stop collars & return springs, and 4 `Ø 2.0 mm` non-conductive Delrin (POM) pusher pins.
- **Carrier PCB (`carrier_pcb/generate_carrier_pcb.py`)**: 2-layer FR4 through-hole (100 × 120 mm, 1.6 mm board, hand-solderable THT assembly) routing all 8 test nets (`+5V`, `+3V3`, `GND`, `ESP_EN`, `GPIO0`, `U0TXD`, `U0RXD`, `VBAT`) to `J1` (`2x20` 2.54 mm IDC header) with odd pins `1..15` tied to the `B.Cu` `GND` pour and `0` KiCad 10 DRC errors.
- **Test Runner & Reporting (`test_runner/`)**: PySide6 desktop GUI with `Mock Hardware` fault-injection (`Nominal (PASS)`, `Fault: +3V3 Short-to-GND`, `Fault: UART Handshake Timeout`), `pyserial` hardware interface, fail-fast safety interlock, guaranteed `power_off()` cleanup, and ReportLab PDF + CSV inspection certificates.

---

## Engineering Catch Log (Pre-Fab DFM & Safety Verification)

1. **CadQuery Workplane Origin Drift & 3D Body vs. Footprint Clearance**
   - *Catch*: CadQuery `.faces(">Z").workplane()` defaulted to `CenterOfMass`, shifting all holes/cutouts by `+(14.0, 40.0) mm`; additionally, `LAN_CON1` 3D shield tabs (`20.28 mm`) and `C25`/`C27` cans (`6.35 mm`) exceeded `dut_map.json` footprint boxes.
   - *Fix*: Switched to global `cq.Workplane("XY")` boolean cutters (`cut_holes`, `cut_bounds`) with `1.25 mm` keepout margin and expanded `LAN_CON1` bounds (`X = [8.04, 28.32]`), verified via [top_alignment_check.png](showcase/top_alignment_check.png).
2. **Z-Stackup Collision Catch (`EXT1`/`EXT2` & `U6`)**
   - *Catch*: Downward-protruding `EXT1`/`EXT2` male pins (`Z = -8.62 mm`) collided by `1.13 mm` with `carrier_pcb` top (`7.51 mm`) at `dut = 15.0 mm`.
   - *Fix*: Raised clamped DUT bottom to `17.5 mm` (`9.99 mm` pogo span, `1.37 mm` clearance above `carrier_pcb`), added `dut_registration_plate` under-board relief cutouts, and raised `pressure_plate` underside to `24.3 mm` (clearing `U6` by `1.55 mm` under solid acrylic).
3. **Laser-Cut 3 mm Acrylic DFM & ESD Safety**
   - *Catch*: Narrow `< 3.5 mm` acrylic bridges, sharp inner corners, brass pusher pins over active circuitry, and `GH-201A` interference with `carrier_pcb`.
   - *Fix*: Merged Lower+Mid bays into a single `1.5 mm` corner-filleted opening, removed `U6`/`RST1`/`BUT1` cutouts, replaced brass pusher pins with `Ø 2.0 mm` white Delrin (POM) on verified bare FR4 zones, and extended `base_plate` (`X_max = 92 mm`) with `GH-201A` bolted at `(76, 40)` clear of `carrier_pcb`.
4. **Fail-Fast Electrical Interlock & Non-RPi Header Protection**
   - *Catch*: Energizing a shorted `+3V3` rail risks damaging the jig/DUT, and `J1` Pin 4 (`+3V3`) differs from Raspberry Pi 40-pin (`+5V`).
   - *Fix*: Added mandatory pre-power impedance check halting immediately on `+3V3` short-to-GND with guaranteed `power_off()` cleanup, plus top-silkscreen `J1` pinout legend and `"NOT RPi 40-PIN (P4=3V3)"` warning.

---

## Visual Gallery

| Exploded Assembly (Cycles) | Clamped Assembly (Cycles) | Top Orthographic Alignment |
|---|---|---|
| ![Exploded View](showcase/exploded.png) | ![Clamped View](showcase/clamped.png) | ![Top Alignment Check](showcase/top_alignment_check.png) |

| Carrier PCB Top (`F.Cu` + `F.SilkS`) | GUI — Nominal `PASS` (8 Nets) | GUI — `+3V3` Short Interlock `FAIL` |
|---|---|---|
| ![Carrier PCB Top](showcase/pcb_top.png) | ![GUI Pass](showcase/gui_pass.png) | ![GUI Fail](showcase/gui_fail.png) |

| Sample PASS Certificate Preview | Sample FAIL Certificate Preview |
|---|---|
| ![PASS Report](showcase/report_pass_preview.png) | ![FAIL Report](showcase/report_fail_preview.png) |

- Sample PASS PDF: [ESP32POE-PASS-001_PASS_20261209_222852.pdf](showcase/reports/ESP32POE-PASS-001_PASS_20261209_222852.pdf)
- Sample FAIL PDF: [ESP32POE-FAIL-002_FAIL_20261209_222852.pdf](showcase/reports/ESP32POE-FAIL-002_FAIL_20261209_222852.pdf)
- Bill of Materials: [bom.csv](bom.csv)
- Pre-Fabrication Checklist: [PRE_FAB_CHECKLIST.md](PRE_FAB_CHECKLIST.md)

---

## Quick-Start

```powershell
# Launch the PySide6 Test Jig GUI (defaults to Mock Hardware)
.\.venv\Scripts\python.exe .\test_runner\app.py

# Run the automated headless smoke test (verifies 8 nets, safety interlock, and PDF/CSV export)
.\.venv\Scripts\python.exe .\test_runner\app.py --smoke-test
```

---

Reference DUT: OLIMEX ESP32-POE, Apache-2.0 — SKR Tek
