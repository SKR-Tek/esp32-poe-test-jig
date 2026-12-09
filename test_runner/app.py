"""PySide6 desktop GUI for the SKR Tek ESP32-POE Bed-of-Nails Test Jig.

Usage:
  python test_runner/app.py
  python test_runner/app.py --smoke-test

Reference DUT: OLIMEX ESP32-POE, Apache-2.0 — SKR Tek
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from test_runner.backend import (
    FAULT_MODES,
    MockJigBackend,
    SerialJigBackend,
    TestStepResult,
    TestStepSpec,
    list_serial_ports,
    load_dut_test_specs,
    run_test_sequence,
)
from test_runner.report_gen import REPORTS_DIR, export_csv, generate_pdf_report


STATUS_COLORS = {
    "PENDING": ("#475569", "#f1f5f9"),
    "RUNNING": ("#92400e", "#fef3c7"),
    "PASS": ("#166534", "#dcfce7"),
    "FAIL": ("#991b1b", "#fee2e2"),
}


class TestWorker(QObject):
    step_updated = Signal(int, object)
    log_message = Signal(str)
    finished = Signal(bool, list)

    def __init__(self, backend, specs: list[TestStepSpec]) -> None:
        super().__init__()
        self.backend = backend
        self.specs = specs
        self._abort = False

    def request_abort(self) -> None:
        self._abort = True

    def run(self) -> None:
        overall_pass, results = run_test_sequence(
            backend=self.backend,
            specs=self.specs,
            on_step_update=lambda idx, res: self.step_updated.emit(idx, res),
            on_log=lambda msg: self.log_message.emit(msg),
            should_abort=lambda: self._abort,
        )
        self.finished.emit(overall_pass, results)


class TestJigWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("SKR Tek — ESP32-POE Bed-of-Nails Test Jig (Stage 4)")
        self.resize(1060, 740)

        self.specs = load_dut_test_specs()
        self.results: list[TestStepResult] = [
            TestStepResult(
                net_name=s.net_name,
                pad_ref=s.pad_ref,
                test_name=s.test_name,
                unit=s.unit,
                min_limit=f"{s.min_limit:g}",
                max_limit=f"{s.max_limit:g}",
                status="PENDING",
            )
            for s in self.specs
        ]
        self.overall_pass: bool | None = None
        self._thread: QThread | None = None
        self._worker: TestWorker | None = None

        self._build_ui()
        self._populate_table()
        self._on_backend_changed()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setSpacing(10)
        root_layout.setContentsMargins(14, 14, 14, 14)

        # Row 1: Backend & Fault Injection
        hw_row = QHBoxLayout()
        hw_row.addWidget(QLabel("Backend:"))
        self.backend_combo = QComboBox()
        self.backend_combo.addItems(["Mock Hardware", "Serial Hardware"])
        self.backend_combo.currentIndexChanged.connect(self._on_backend_changed)
        hw_row.addWidget(self.backend_combo)

        self.port_label = QLabel("COM Port:")
        hw_row.addWidget(self.port_label)
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(120)
        hw_row.addWidget(self.port_combo)

        self.refresh_ports_btn = QPushButton("Refresh")
        self.refresh_ports_btn.clicked.connect(self._refresh_ports)
        hw_row.addWidget(self.refresh_ports_btn)

        self.fault_label = QLabel("Mock Mode:")
        hw_row.addWidget(self.fault_label)
        self.fault_combo = QComboBox()
        self.fault_combo.addItems(FAULT_MODES)
        self.fault_combo.setMinimumWidth(210)
        hw_row.addWidget(self.fault_combo)
        hw_row.addStretch()
        root_layout.addLayout(hw_row)

        # Row 2: DUT Serial, Operator, Start / Abort
        ctrl_row = QHBoxLayout()
        ctrl_row.addWidget(QLabel("DUT Serial:"))
        self.serial_input = QLineEdit("ESP32POE-0001")
        self.serial_input.setMaximumWidth(180)
        ctrl_row.addWidget(self.serial_input)

        ctrl_row.addWidget(QLabel("Operator:"))
        self.operator_input = QLineEdit("SKR_ENG")
        self.operator_input.setMaximumWidth(150)
        ctrl_row.addWidget(self.operator_input)

        ctrl_row.addStretch()
        self.start_btn = QPushButton("Start Test")
        self.start_btn.setStyleSheet("background-color: #166534; color: white; font-weight: bold; padding: 6px 16px;")
        self.start_btn.clicked.connect(self.start_test)
        ctrl_row.addWidget(self.start_btn)

        self.abort_btn = QPushButton("Abort")
        self.abort_btn.setEnabled(False)
        self.abort_btn.setStyleSheet("background-color: #991b1b; color: white; font-weight: bold; padding: 6px 14px;")
        self.abort_btn.clicked.connect(self.abort_test)
        ctrl_row.addWidget(self.abort_btn)
        root_layout.addLayout(ctrl_row)

        # Overall Banner
        self.banner = QLabel("READY — Place DUT on guide pins, close GH-201A clamp, and click Start Test")
        self.banner.setAlignment(Qt.AlignCenter)
        self.banner.setFont(QFont("Segoe UI", 12, QFont.Bold))
        self.banner.setStyleSheet("background-color: #e2e8f0; color: #1e293b; padding: 10px; border-radius: 6px;")
        root_layout.addWidget(self.banner)

        # Live Test Sequence Table
        self.table = QTableWidget(len(self.specs), 7)
        self.table.setHorizontalHeaderLabels(["Net", "Pad/Ref", "Test Step", "Measured", "Min", "Max", "Status"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        root_layout.addWidget(self.table, stretch=3)

        # Live Log Console
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setFont(QFont("Consolas", 9))
        self.log_box.setMaximumHeight(165)
        root_layout.addWidget(self.log_box, stretch=1)

        # Bottom Actions + Attribution
        foot_row = QHBoxLayout()
        self.attr_label = QLabel("Reference DUT: OLIMEX ESP32-POE, Apache-2.0 — SKR Tek")
        self.attr_label.setStyleSheet("color: #475569; font-style: italic;")
        foot_row.addWidget(self.attr_label)
        foot_row.addStretch()

        self.pdf_btn = QPushButton("Generate PDF Report")
        self.pdf_btn.clicked.connect(self.export_reports)
        foot_row.addWidget(self.pdf_btn)
        root_layout.addLayout(foot_row)

    def _refresh_ports(self) -> None:
        self.port_combo.clear()
        ports = list_serial_ports()
        self.port_combo.addItems(ports if ports else ["(no ports)"])

    def _on_backend_changed(self) -> None:
        is_mock = self.backend_combo.currentText() == "Mock Hardware"
        self.fault_label.setVisible(is_mock)
        self.fault_combo.setVisible(is_mock)
        self.port_label.setVisible(not is_mock)
        self.port_combo.setVisible(not is_mock)
        self.refresh_ports_btn.setVisible(not is_mock)
        if not is_mock:
            self._refresh_ports()

    def _populate_table(self) -> None:
        for row, res in enumerate(self.results):
            self._set_row(row, res)

    def _set_row(self, row: int, res: TestStepResult) -> None:
        vals = [res.net_name, res.pad_ref, res.test_name, res.measured, res.min_limit, res.max_limit, res.status]
        for col, text in enumerate(vals):
            item = QTableWidgetItem(text)
            if col in (0, 1, 3, 4, 5, 6):
                item.setTextAlignment(Qt.AlignCenter)
            if col == 6:
                fg, bg = STATUS_COLORS.get(res.status, ("#1e293b", "#f1f5f9"))
                item.setForeground(QColor(fg))
                item.setBackground(QColor(bg))
                f = item.font()
                f.setBold(True)
                item.setFont(f)
            self.table.setItem(row, col, item)

    def _append_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_box.appendPlainText(f"[{ts}] {msg}")

    def start_test(self) -> None:
        if self._thread and self._thread.isRunning():
            return

        is_mock = self.backend_combo.currentText() == "Mock Hardware"
        if is_mock:
            backend = MockJigBackend(fault_mode=self.fault_combo.currentText())
        else:
            port = self.port_combo.currentText()
            if not port or port == "(no ports)":
                QMessageBox.warning(self, "Serial Port", "No physical serial port detected.")
                return
            backend = SerialJigBackend(port=port)

        self.results = [
            TestStepResult(
                net_name=s.net_name,
                pad_ref=s.pad_ref,
                test_name=s.test_name,
                unit=s.unit,
                min_limit=f"{s.min_limit:g}",
                max_limit=f"{s.max_limit:g}",
                status="PENDING",
            )
            for s in self.specs
        ]
        self._populate_table()
        self.overall_pass = None
        self.banner.setText("RUNNING — Executing mandatory test sequence...")
        self.banner.setStyleSheet("background-color: #fef3c7; color: #92400e; padding: 10px; border-radius: 6px;")
        self.start_btn.setEnabled(False)
        self.abort_btn.setEnabled(True)
        self.pdf_btn.setEnabled(False)
        self._append_log(f"Starting test for DUT={self.serial_input.text().strip()} ({self.backend_combo.currentText()})")

        self._thread = QThread()
        self._worker = TestWorker(backend, self.specs)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.step_updated.connect(self._on_step_updated)
        self._worker.log_message.connect(self._append_log)
        self._worker.finished.connect(self._on_test_finished)
        self._worker.finished.connect(self._thread.quit)
        self._thread.start()

    def abort_test(self) -> None:
        if self._worker:
            self._worker.request_abort()
            self.abort_btn.setEnabled(False)

    def _on_step_updated(self, idx: int, res: TestStepResult) -> None:
        self.results[idx] = res
        self._set_row(idx, res)

    def _on_test_finished(self, overall_pass: bool, results: list[TestStepResult]) -> None:
        self.results = results
        self.overall_pass = overall_pass
        self._populate_table()
        self.start_btn.setEnabled(True)
        self.abort_btn.setEnabled(False)
        self.pdf_btn.setEnabled(True)

        if overall_pass:
            self.banner.setText("OVERALL RESULT: PASS — All 8 test nets within specification")
            self.banner.setStyleSheet("background-color: #dcfce7; color: #166534; padding: 10px; border-radius: 6px;")
        else:
            self.banner.setText("OVERALL RESULT: FAIL — Inspect failed step(s) in table & log")
            self.banner.setStyleSheet("background-color: #fee2e2; color: #991b1b; padding: 10px; border-radius: 6px;")

        self.export_reports()

    def export_reports(self) -> tuple[Path, Path]:
        is_mock = self.backend_combo.currentText() == "Mock Hardware"
        backend_label = (
            f"Mock ({self.fault_combo.currentText()})"
            if is_mock
            else f"Serial ({self.port_combo.currentText()})"
        )
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        passed = bool(self.overall_pass) if self.overall_pass is not None else all(r.status == "PASS" for r in self.results)
        csv_path = export_csv(
            results=self.results,
            serial_number=self.serial_input.text().strip(),
            operator=self.operator_input.text().strip(),
            backend_label=backend_label,
            overall_pass=passed,
            out_dir=REPORTS_DIR,
            stamp=stamp,
        )
        pdf_path = generate_pdf_report(
            results=self.results,
            serial_number=self.serial_input.text().strip(),
            operator=self.operator_input.text().strip(),
            backend_label=backend_label,
            overall_pass=passed,
            out_dir=REPORTS_DIR,
            stamp=stamp,
        )
        self._append_log(f"Exported CSV: {csv_path}")
        self._append_log(f"Exported PDF: {pdf_path}")
        return csv_path, pdf_path


def run_smoke_test() -> int:
    """Headless automated smoke test: instantiate GUI, run nominal & fault checks, and generate sample PDF."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    win = TestJigWindow()

    specs = load_dut_test_specs()
    backend = MockJigBackend(fault_mode="Nominal (PASS)", step_delay_s=0.0)
    overall_pass, results = run_test_sequence(backend, specs)
    assert overall_pass, "Expected Nominal (PASS) smoke test to pass!"
    assert len({r.net_name for r in results}) == 8, "Expected all 8 test nets!"

    win.results = results
    win.overall_pass = overall_pass
    win._populate_table()
    csv_path, pdf_path = win.export_reports()
    assert pdf_path.exists() and pdf_path.stat().st_size > 0, f"PDF missing or empty: {pdf_path}"
    assert pdf_path.read_bytes().startswith(b"%PDF"), "Generated file is not a valid PDF!"
    assert csv_path.exists() and csv_path.stat().st_size > 0, f"CSV missing or empty: {csv_path}"

    # Verify safety interlock on +3V3 Short-to-GND fault
    short_backend = MockJigBackend(fault_mode="Fault: +3V3 Short-to-GND", step_delay_s=0.0)
    short_pass, short_results = run_test_sequence(short_backend, specs)
    assert not short_pass, "Expected +3V3 short fault to fail!"
    assert not short_backend.powered, "Safety interlock failed: DUT left powered!"
    assert short_results[2].status == "PENDING", "Expected sequence to halt before Step 3 (5V power-on)!"

    print(f"SMOKE_TEST_PASS: 8 nets verified, PDF={pdf_path} ({pdf_path.stat().st_size} bytes), CSV={csv_path}")
    return 0


def run_capture_showcase() -> int:
    """Offscreen capture of PASS and FAIL GUI states + sample PDF/CSV reports in showcase/."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    for fpath in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if Path(fpath).exists():
            QFontDatabase.addApplicationFont(fpath)
    app.setFont(QFont("Segoe UI", 9))
    showcase_dir = ROOT / "showcase"
    reports_dir = showcase_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    specs = load_dut_test_specs()

    def run_and_capture(fault_mode: str, serial: str, png_name: str, tag: str) -> None:
        win = TestJigWindow()
        win.serial_input.setText(serial)
        win.fault_combo.setCurrentText(fault_mode)
        win.show()
        app.processEvents()

        backend = MockJigBackend(fault_mode=fault_mode, step_delay_s=0.0)
        logs: list[str] = []
        overall_pass, results = run_test_sequence(
            backend=backend,
            specs=specs,
            on_log=logs.append,
        )
        win.results = results
        win.overall_pass = overall_pass
        win._populate_table()
        for line in logs:
            win._append_log(line)
        if overall_pass:
            win.banner.setText("OVERALL RESULT: PASS — All 8 test nets within specification")
            win.banner.setStyleSheet("background-color: #dcfce7; color: #166534; padding: 10px; border-radius: 6px;")
        else:
            win.banner.setText("OVERALL RESULT: FAIL — Inspect failed step(s) in table & log")
            win.banner.setStyleSheet("background-color: #fee2e2; color: #991b1b; padding: 10px; border-radius: 6px;")

        stamp = f"{tag}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        backend_lbl = f"Mock ({fault_mode})"
        csv_p = export_csv(results, serial, "SKR_ENG", backend_lbl, overall_pass, out_dir=reports_dir, stamp=stamp)
        pdf_p = generate_pdf_report(results, serial, "SKR_ENG", backend_lbl, overall_pass, out_dir=reports_dir, stamp=stamp)
        win._append_log(f"Exported PDF: {pdf_p.name}")
        app.processEvents()

        pix = win.grab()
        pix.save(str(showcase_dir / png_name))
        print(f"SHOWCASE_CAPTURED: {png_name}, PDF={pdf_p}, CSV={csv_p}")

    run_and_capture("Nominal (PASS)", "ESP32POE-PASS-001", "gui_pass.png", "PASS")
    run_and_capture("Fault: +3V3 Short-to-GND", "ESP32POE-FAIL-002", "gui_fail.png", "FAIL")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="SKR Tek ESP32-POE Test Jig GUI")
    parser.add_argument("--smoke-test", action="store_true", help="Run headless smoke test and generate sample PDF")
    parser.add_argument("--capture-showcase", action="store_true", help="Capture PASS/FAIL GUI screenshots and reports")
    args = parser.parse_args()

    if args.smoke_test:
        return run_smoke_test()
    if args.capture_showcase:
        return run_capture_showcase()

    app = QApplication(sys.argv)
    win = TestJigWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
