# Pre-Fabrication & BOM Verification Checklist — SKR Tek Pogo-Pin Test Jig

Reference DUT: OLIMEX ESP32-POE, Apache-2.0

## 1. Mechanical & CAD Stackup (3 mm Laser-Cut Cast Acrylic)
- [ ] **Laser-cut inner corner fillets**: Verify all internal rectangular cutouts on `pressure_plate` have `>= 1.5 mm` inner corner fillets to prevent stress-riser cracking under clamping load.
- [ ] **No thin acrylic bridges**: Verify `pressure_plate` uses the single merged Lower+Mid bay (`X = [-1.26, 29.57], Y = [-6.95, 52.47]`) and omits `U6`/`RST1`/`BUT1` cutouts (`U6` top at `22.75 mm` clears `pressure_plate` underside `24.30 mm` by `1.55 mm`).
- [ ] **J1 2x20 IDC ribbon cable latch clearance**: Verify `12.10 × 61.46 mm` slot (`X = [-27.93, -15.83], Y = [9.27, 70.73]`) on both `dut_registration_plate` and `pressure_plate` clears the 2x20 IDC shroud and ejector latches when plugging/unplugging the ribbon cable.
- [ ] **EXT1 / EXT2 downward header clearance**: Verify `dut_registration_plate` (`14.5..17.5 mm`) relief slots clear `EXT1` and `EXT2` (`Z = -8.62 mm`, sitting at `8.88 mm` above base), leaving `1.37 mm` clearance above `carrier_pcb` top (`7.51 mm`).

## 2. GH-201A Horizontal Toggle Clamp
- [ ] **Base mounting & carrier clearance**: Verify `GH-201A` (`16 × 14 mm` M4 pattern) bolts onto extended `base_plate` (`X_max = 92.0 mm`) at `X_center = 76.0 mm, Y = 40.0 mm` (`X = [68.0, 84.0]`), clearing `carrier_pcb` (`X_max = 64.0 mm`).
- [ ] **GH-201A riser height**: Verify a `~12–14 mm` spacer/riser block under the `GH-201A` base on `base_plate` (`Z_top = 3.0 mm`) so its clamping arm clears and presses cleanly onto `pressure_plate` top (`Z = 27.3 mm`).
- [ ] **Spindle reach & landing pad**: Verify the `GH-201A` rubber spindle reaches over the `pressure_plate` right-edge notch (`X = [48.0, 64.0], Y = [22.0, 58.0]`) and lands squarely on the `18.43 mm` wide solid acrylic landing pad (`X = [29.57, 48.0]`).

## 3. Pogo Pins, Return Springs & Pusher Pins
- [ ] **Pogo-pin compressed working height**: Verify `R75-3W` receptacle + `P75` spring probe working stroke matches the clamped `9.99 mm` span (`carrier_pcb` top `7.51 mm` to `DUT` bottom `17.50 mm`) for all 8 test nets (`7` on `EXT1`, `1` on `VBAT` at `BAT1`).
- [ ] **Return spring spec**: Verify 4 helical return springs around the corner M4 guide posts (`ID >= 4.2 mm`, `OD <= 6.5 mm`, free length `~12 mm`, compressed working height `4.8 mm` between `19.5 mm` stop collar and `24.3 mm` `pressure_plate` underside).
- [ ] **Non-conductive Delrin (POM) pusher pins**: Verify 4 `Ø 2.0 mm × 5.20 mm` white Delrin pusher pins at `(2.0, 56.5)`, `(26.0, 56.5)`, `(2.0, 78.0)`, `(26.0, 78.0)` contact bare FR4 only (avoiding `EXT1`/`EXT2` and `RST1`/`BUT1`).
- [ ] **Lower-end hold-down check**: Since all 4 Delrin pusher pins sit in the upper half (`Y >= 56.5 mm`), check during first bench test whether pogo-pin upward spring force lifts the `LAN_CON1`/`BAT1` end; if so, add a simple bolt-on Delrin/silicone hold-down bridge over the `LAN_CON1` shield.

## 4. Carrier PCB (Pre-Gerber Export)
- [x] **Remove unused GH-201A holes**: Remove the 4 old unused `GH-201A` mounting holes on the right side of `.\carrier_pcb\esp32_poe_carrier.kicad_pcb` before Gerber export.
- [x] **J1 silkscreen & unused odd pins**: Add a `J1` pinout legend on top silkscreen and tie unused odd pins (`1, 3, 5, 7, 9, 11, 13, 15`) to GND plane before Gerber export.
- [x] **Hardware warning**: `J1` is **NOT** Raspberry Pi 2x20 compatible (Pin 4 is `+3V3` on `carrier_pcb` vs `+5V` on Raspberry Pi).

