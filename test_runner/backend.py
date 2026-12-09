"""Hardware backend & mandatory test sequence for the SKR Tek ESP32-POE Test Jig.

Reference DUT: OLIMEX ESP32-POE, Apache-2.0 — SKR Tek
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

import serial
import serial.tools.list_ports


ROOT = Path(__file__).resolve().parent.parent
DUT_MAP_PATH = ROOT / "extracted" / "dut_map.json"

FAULT_MODES = [
    "Nominal (PASS)",
    "Fault: +3V3 Short-to-GND",
    "Fault: UART Handshake Timeout",
]


@dataclass
class TestStepSpec:
    net_name: str
    pad_ref: str
    test_name: str
    unit: str
    min_limit: float
    max_limit: float
    safety_critical: bool = False


@dataclass
class TestStepResult:
    net_name: str
    pad_ref: str
    test_name: str
    measured: str = "—"
    unit: str = ""
    min_limit: str = ""
    max_limit: str = ""
    status: str = "PENDING"
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))


def load_dut_test_specs(dut_map_path: Path = DUT_MAP_PATH) -> list[TestStepSpec]:
    """Load the 8 test nets from extracted/dut_map.json in mandatory test order."""
    data = json.loads(dut_map_path.read_text(encoding="utf-8"))
    pads = data.get("test_net_pads", {})

    def pad_label(net: str) -> str:
        p = pads.get(net, {}).get("primary")
        if not p:
            return "N/A"
        return f"{p['ref']}.{p['pad']}"

    # Ordered per AGENTS.md mandatory test sequence across all 8 test nets:
    # (1) Open/short impedance -> (2/3) Power-on & rail windows -> (4) EN/GPIO0 -> (5) UART handshake
    return [
        TestStepSpec("GND", pad_label("GND"), "GND Continuity", "Ohm", 0.0, 0.25, safety_critical=True),
        TestStepSpec("+3V3", pad_label("+3V3"), "3V3-to-GND Impedance (Short Check)", "kOhm", 1.0, 999.0, safety_critical=True),
        TestStepSpec("+5V", pad_label("+5V"), "5V Rail Voltage (INA226)", "V", 4.75, 5.25, safety_critical=True),
        TestStepSpec("+3V3", pad_label("+3V3"), "3V3 Rail Voltage", "V", 3.15, 3.45, safety_critical=False),
        TestStepSpec("VBAT", pad_label("VBAT"), "VBAT Rail Voltage", "V", 3.55, 4.25, safety_critical=False),
        TestStepSpec("ESP_EN", pad_label("ESP_EN"), "ESP_EN Reset Pulse High", "V", 2.80, 3.45, safety_critical=False),
        TestStepSpec("GPIO0", pad_label("GPIO0"), "GPIO0 Boot Strap Low", "V", 0.00, 0.40, safety_critical=False),
        TestStepSpec("U0TXD", pad_label("U0TXD"), "UART TX Loopback / Esptool Sync", "ms", 1.0, 150.0, safety_critical=False),
        TestStepSpec("U0RXD", pad_label("U0RXD"), "UART RX Bootloader Handshake", "kbps", 110.0, 120.0, safety_critical=False),
    ]


def list_serial_ports() -> list[str]:
    return [p.device for p in serial.tools.list_ports.comports()]


class JigBackend:
    """Base interface for Mock and Serial test-jig backends."""

    def connect(self) -> None:
        raise NotImplementedError

    def disconnect(self) -> None:
        raise NotImplementedError

    def power_off(self) -> None:
        raise NotImplementedError

    def measure_step(self, spec: TestStepSpec) -> tuple[float, bool, str]:
        """Return (measured_value, passed, log_detail)."""
        raise NotImplementedError


class MockJigBackend(JigBackend):
    """Deterministic/realistic mock hardware backend with fault injection."""

    def __init__(self, fault_mode: str = "Nominal (PASS)", step_delay_s: float = 0.12) -> None:
        self.fault_mode = fault_mode
        self.step_delay_s = step_delay_s
        self.powered = False
        self._rng = random.Random(42)

    def connect(self) -> None:
        self.powered = False

    def disconnect(self) -> None:
        self.power_off()

    def power_off(self) -> None:
        self.powered = False

    def measure_step(self, spec: TestStepSpec) -> tuple[float, bool, str]:
        if self.step_delay_s > 0:
            time.sleep(self.step_delay_s)

        if spec.test_name.startswith("5V Rail"):
            self.powered = True

        # Fault injection modes
        if self.fault_mode == "Fault: +3V3 Short-to-GND" and spec.net_name == "+3V3" and "Short Check" in spec.test_name:
            val = 0.003
            return val, False, "INTERLOCK TRIP: +3V3-to-GND dead short (3.0 Ohm < 1.0 kOhm). Halting before power-on!"

        if self.fault_mode == "Fault: UART Handshake Timeout" and spec.net_name in ("U0TXD", "U0RXD"):
            if spec.net_name == "U0TXD":
                val = 1500.0
                return val, False, "esptool sync timeout after 1500.0 ms on U0TXD"
            val = 0.0
            return val, False, "No bootloader response on U0RXD (0.0 kbps)"

        # Nominal values
        nominal_map = {
            ("GND", "GND Continuity"): (0.08 + self._rng.uniform(-0.02, 0.02), "GND continuity OK"),
            ("+3V3", "3V3-to-GND Impedance (Short Check)"): (18.4 + self._rng.uniform(-0.8, 0.8), "No rail short detected"),
            ("+5V", "5V Rail Voltage (INA226)"): (5.02 + self._rng.uniform(-0.04, 0.04), "MOSFET switch ON; INA226 I_in=48 mA"),
            ("+3V3", "3V3 Rail Voltage"): (3.31 + self._rng.uniform(-0.02, 0.02), "3V3 LDO within window"),
            ("VBAT", "VBAT Rail Voltage"): (3.85 + self._rng.uniform(-0.05, 0.05), "VBAT rail within window"),
            ("ESP_EN", "ESP_EN Reset Pulse High"): (3.28 + self._rng.uniform(-0.03, 0.03), "EN reset pulse verified"),
            ("GPIO0", "GPIO0 Boot Strap Low"): (0.04 + self._rng.uniform(0.0, 0.03), "GPIO0 strapped low for ROM bootloader"),
            ("U0TXD", "UART TX Loopback / Esptool Sync"): (18.5 + self._rng.uniform(-2.0, 3.0), "esptool ROM sync OK"),
            ("U0RXD", "UART RX Bootloader Handshake"): (115.2, "ESP32-D0WD-V3 MAC read OK"),
        }
        val, note = nominal_map[(spec.net_name, spec.test_name)]
        val = round(val, 3)
        passed = spec.min_limit <= val <= spec.max_limit
        return val, passed, note


class SerialJigBackend(JigBackend):
    """pyserial backend for physical SKR Tek controller firmware."""

    def __init__(self, port: str, baudrate: int = 115200, timeout: float = 2.0) -> None:
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self._ser: serial.Serial | None = None

    def connect(self) -> None:
        if not self.port:
            raise RuntimeError("No serial COM port selected.")
        self._ser = serial.Serial(self.port, self.baudrate, timeout=self.timeout)
        self._send_cmd("PING")

    def disconnect(self) -> None:
        try:
            self.power_off()
        finally:
            if self._ser and self._ser.is_open:
                self._ser.close()
            self._ser = None

    def power_off(self) -> None:
        if self._ser and self._ser.is_open:
            try:
                self._send_cmd("PWR_OFF")
            except Exception:
                pass

    def _send_cmd(self, cmd: str) -> str:
        if not self._ser or not self._ser.is_open:
            raise RuntimeError("Serial port is not open.")
        self._ser.write((cmd.strip() + "\n").encode("utf-8"))
        line = self._ser.readline().decode("utf-8", errors="replace").strip()
        if not line:
            raise TimeoutError(f"No response from jig for command: {cmd}")
        return line

    def measure_step(self, spec: TestStepSpec) -> tuple[float, bool, str]:
        resp = self._send_cmd(f"MEAS {spec.net_name} {spec.test_name}")
        # Expected firmware response: "VAL=<float> NOTE=<text>"
        parts = dict(tok.split("=", 1) for tok in resp.split(" ", 1) if "=" in tok)
        val = float(parts.get("VAL", "0.0"))
        note = parts.get("NOTE", resp)
        passed = spec.min_limit <= val <= spec.max_limit
        return val, passed, note


def run_test_sequence(
    backend: JigBackend,
    specs: list[TestStepSpec],
    on_step_update: Callable[[int, TestStepResult], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    should_abort: Callable[[], bool] | None = None,
) -> tuple[bool, list[TestStepResult]]:
    """Execute the mandatory test sequence with safety interlock and guaranteed power_off()."""
    results = [
        TestStepResult(
            net_name=s.net_name,
            pad_ref=s.pad_ref,
            test_name=s.test_name,
            unit=s.unit,
            min_limit=f"{s.min_limit:g}",
            max_limit=f"{s.max_limit:g}",
            status="PENDING",
        )
        for s in specs
    ]

    def log(msg: str) -> None:
        if on_log:
            on_log(msg)

    overall_pass = True
    try:
        backend.connect()
        log("Backend connected. Starting mandatory SKR Tek test sequence...")

        for idx, spec in enumerate(specs):
            if should_abort and should_abort():
                overall_pass = False
                log("ABORT requested by operator. Halting sequence and cutting DUT power.")
                break

            results[idx].status = "RUNNING"
            results[idx].timestamp = datetime.now().strftime("%H:%M:%S")
            if on_step_update:
                on_step_update(idx, results[idx])

            val, passed, detail = backend.measure_step(spec)
            results[idx].measured = f"{val:g} {spec.unit}"
            results[idx].status = "PASS" if passed else "FAIL"
            results[idx].timestamp = datetime.now().strftime("%H:%M:%S")
            if on_step_update:
                on_step_update(idx, results[idx])

            log(
                f"[{results[idx].status}] {spec.net_name} ({spec.pad_ref}) - "
                f"{spec.test_name}: {results[idx].measured} "
                f"[{spec.min_limit:g}..{spec.max_limit:g}] | {detail}"
            )

            if not passed:
                overall_pass = False
                if spec.safety_critical:
                    log(
                        f"SAFETY INTERLOCK: {spec.test_name} failed! "
                        "Halting test sequence immediately without energizing/continuing."
                    )
                    break

    except Exception as exc:
        overall_pass = False
        log(f"[ERROR] Test sequence aborted due to exception: {exc}")
    finally:
        # Guarantee DUT is never left energized on completion, failure, or abort
        try:
            backend.power_off()
            backend.disconnect()
            log("Safety cleanup: DUT power_off() executed and backend disconnected.")
        except Exception as cleanup_exc:
            log(f"[WARN] Cleanup error during power_off(): {cleanup_exc}")

    if any(r.status != "PASS" for r in results):
        overall_pass = False

    return overall_pass, results
