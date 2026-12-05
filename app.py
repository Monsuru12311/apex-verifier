from __future__ import annotations

import csv
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PyQt6.QtCore import QObject, QThread, pyqtSignal, Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QPlainTextEdit, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from verifier import MAX_ADDRESSES, VerificationResult, check_domain_dns, parse_addresses


class VerifyWorker(QObject):
    progress = pyqtSignal(object, int, int)
    finished = pyqtSignal(bool)

    def __init__(self, addresses: list[str], cancel_event: threading.Event) -> None:
        super().__init__()
        self.addresses = addresses
        self.cancel_event = cancel_event

    def run(self) -> None:
        cancelled = False
        completed = 0
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = {executor.submit(check_domain_dns, email): email for email in self.addresses}
            for future in as_completed(futures):
                if self.cancel_event.is_set():
                    cancelled = True
                    for pending in futures:
                        pending.cancel()
                    break
                try:
                    result = future.result()
                except Exception as exc:  # Keep a bad row from stopping the batch.
                    result = VerificationResult(futures[future], "DNS error", f"Unexpected check failure: {exc.__class__.__name__}.")
                completed += 1
                self.progress.emit(result, completed, len(self.addresses))
        self.finished.emit(cancelled)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Apex Verifier")
        self.resize(1000, 700)
        self.addresses: list[str] = []
        self.results: list[VerificationResult] = []
        self.thread: QThread | None = None
        self.cancel_event: threading.Event | None = None

        root = QWidget()
        layout = QVBoxLayout(root)
        self.setCentralWidget(root)

        title = QLabel("Apex Verifier")
        title.setObjectName("title")
        subtitle = QLabel("Check address syntax and domain DNS mail routing. No emails are sent.")
        subtitle.setObjectName("subtitle")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        actions = QHBoxLayout()
        self.open_button = QPushButton("Import TXT / CSV")
        self.open_button.clicked.connect(self.open_file)
        self.verify_button = QPushButton("Verify addresses")
        self.verify_button.setObjectName("primary")
        self.verify_button.clicked.connect(self.start_verification)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_verification)
        self.export_button = QPushButton("Export results")
        self.export_button.clicked.connect(self.export_results)
        actions.addWidget(self.open_button)
        actions.addWidget(self.verify_button)
        actions.addWidget(self.cancel_button)
        actions.addStretch(1)
        actions.addWidget(self.export_button)
        layout.addLayout(actions)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Paste addresses here, one per line (or comma-separated).\nExample: person@example.com")
        self.input.setMaximumHeight(135)
        layout.addWidget(self.input)

        self.summary = QLabel("No addresses loaded")
        self.summary.setObjectName("summary")
        layout.addWidget(self.summary)
        self.progress = QProgressBar()
        self.progress.setValue(0)
        layout.addWidget(self.progress)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Email address", "Result", "Details"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(0, self.table.horizontalHeader().ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, self.table.horizontalHeader().ResizeMode.ResizeToContents)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)

        self.setStyleSheet("""
            QMainWindow, QWidget { background: #f5f7fb; color: #172033; font-family: 'Segoe UI', sans-serif; font-size: 13px; }
            QLabel#title { font-size: 27px; font-weight: 700; color: #182b55; }
            QLabel#subtitle { color: #63708a; margin-bottom: 8px; }
            QLabel#summary { font-weight: 600; padding: 5px 0; }
            QPushButton { background: white; border: 1px solid #d5dbea; border-radius: 7px; padding: 9px 14px; }
            QPushButton:hover { border-color: #5478d4; }
            QPushButton#primary { background: #315ed1; border-color: #315ed1; color: white; font-weight: 600; }
            QPushButton#primary:hover { background: #244bb1; }
            QPushButton:disabled { color: #9aa3b4; }
            QPlainTextEdit, QTableWidget { background: white; border: 1px solid #dce2ee; border-radius: 7px; }
            QHeaderView::section { background: #edf1f8; padding: 8px; border: 0; font-weight: 600; }
            QProgressBar { background: white; border: 1px solid #dce2ee; border-radius: 5px; text-align: center; min-height: 16px; }
            QProgressBar::chunk { background: #315ed1; border-radius: 4px; }
        """)
        self._create_menu()

    def _create_menu(self) -> None:
        file_menu = self.menuBar().addMenu("File")
        import_action = QAction("Import…", self)
        import_action.triggered.connect(self.open_file)
        export_action = QAction("Export results…", self)
        export_action.triggered.connect(self.export_results)
        file_menu.addAction(import_action)
        file_menu.addAction(export_action)

    def open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import email list", "", "Email lists (*.txt *.csv);;All files (*)")
        if not path:
            return
        try:
            content = Path(path).read_text(encoding="utf-8-sig")
            emails = parse_addresses(content, path)
            if not emails:
                raise ValueError("No addresses were found in that file.")
            self.load_addresses(emails)
        except (OSError, UnicodeError, ValueError) as exc:
            QMessageBox.warning(self, "Import failed", str(exc))

    def load_addresses(self, emails: list[str]) -> None:
        self.addresses = emails[:MAX_ADDRESSES]
        self.input.setPlainText("\n".join(self.addresses))
        self.results.clear()
        self.table.setRowCount(0)
        self.progress.setValue(0)
        self.summary.setText(f"Loaded {len(self.addresses):,} unique address(es)")

    def start_verification(self) -> None:
        try:
            emails = parse_addresses(self.input.toPlainText())
        except ValueError as exc:
            QMessageBox.warning(self, "Cannot verify", str(exc))
            return
        if not emails:
            QMessageBox.information(self, "No addresses", "Import a TXT/CSV file or paste one or more addresses first.")
            return
        self.load_addresses(emails)
        self.progress.setRange(0, len(emails))
        self.progress.setValue(0)
        self._set_running(True)

        self.cancel_event = threading.Event()
        self.thread = QThread(self)
        self.worker = VerifyWorker(emails, self.cancel_event)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self.add_result)
        self.worker.finished.connect(self.verification_finished)
        self.worker.finished.connect(self.thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.start()

    def add_result(self, result: VerificationResult, completed: int, total: int) -> None:
        self.results.append(result)
        row = self.table.rowCount()
        self.table.insertRow(row)
        for column, value in enumerate((result.email, result.status, result.detail)):
            self.table.setItem(row, column, QTableWidgetItem(value))
        self.progress.setValue(completed)
        counts: dict[str, int] = {}
        for item in self.results:
            counts[item.status] = counts.get(item.status, 0) + 1
        self.summary.setText(f"Checked {completed:,} / {total:,}   •   " + "   •   ".join(f"{key}: {value}" for key, value in sorted(counts.items())))

    def verification_finished(self, cancelled: bool) -> None:
        self._set_running(False)
        if cancelled:
            self.summary.setText(self.summary.text() + "   •   Cancelled")
        self.thread = None
        self.cancel_event = None

    def _set_running(self, running: bool) -> None:
        self.open_button.setEnabled(not running)
        self.verify_button.setEnabled(not running)
        self.cancel_button.setEnabled(running)
        self.export_button.setEnabled(not running)

    def cancel_verification(self) -> None:
        if self.cancel_event:
            self.cancel_event.set()
            self.cancel_button.setEnabled(False)

    def export_results(self) -> None:
        if not self.results:
            QMessageBox.information(self, "No results", "Run verification before exporting results.")
            return
        path, selected_filter = QFileDialog.getSaveFileName(self, "Export results", "apex-verifier-results.csv", "CSV (*.csv);;Text (*.txt)")
        if not path:
            return
        try:
            if path.lower().endswith(".txt") or "Text" in selected_filter:
                if not path.lower().endswith(".txt"):
                    path += ".txt"
                with open(path, "w", encoding="utf-8", newline="") as handle:
                    for result in self.results:
                        handle.write(f"{result.email}\t{result.status}\t{result.detail}\n")
            else:
                if not path.lower().endswith(".csv"):
                    path += ".csv"
                with open(path, "w", encoding="utf-8-sig", newline="") as handle:
                    writer = csv.writer(handle)
                    writer.writerow(["email", "status", "details"])
                    writer.writerows((item.email, item.status, item.detail) for item in self.results)
            QMessageBox.information(self, "Export complete", f"Saved {len(self.results):,} result(s) to:\n{path}")
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Apex Verifier")
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
