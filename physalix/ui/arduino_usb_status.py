"""État de connexion USB partagé par les deux modules Arduino."""

from html import escape
import logging
import sys

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel

from physalix.arduino_usb import FTDI_VCP_URL, connection_diagnostic, present_usb_serial_devices
from physalix.ftdi_repair import installed_assistant, repair_ftdi
from physalix.ui.components import role
from physalix.ui.theme import LIGHT


class _ScanResult(QObject):
    ready = Signal(object)


class _Scan(QRunnable):
    def __init__(self, port_reader=None):
        super().__init__()
        self.result = _ScanResult()
        self.port_reader = port_reader

    def run(self):
        try:
            devices = present_usb_serial_devices()
        except (OSError, AttributeError):
            logging.getLogger(__name__).debug("Diagnostic USB Windows indisponible", exc_info=True)
            devices = ()
        if self.port_reader is None:
            self.result.ready.emit(devices)
        else:
            try:
                self.result.ready.emit((self.port_reader(), devices))
            except (OSError, RuntimeError):
                self.result.ready.emit(None)


class _Repair(QRunnable):
    def __init__(self):
        super().__init__()
        self.result = _ScanResult()

    def run(self):
        self.result.ready.emit(repair_ftdi())


class ArduinoUsbStatus(QLabel):
    ports_changed = Signal()

    def __init__(self):
        super().__init__()
        role(self, "muted")
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.linkActivated.connect(self._activate_link)
        self.hide()
        self._running = False
        self._refresh_pending = False
        self._ports = ()
        self._devices = ()
        self._repair_available = False
        self._repair_running = False
        self._repair_message = ""
        self._polling = False
        self._automatic_timer = QTimer(self)
        self._automatic_timer.setInterval(2500)
        self._automatic_timer.timeout.connect(self._poll_ports)

    def watch_ports(self, read, apply, idle):
        self._read_ports, self._apply_ports, self._idle = read, apply, idle
        self._automatic_timer.start()

    def stop_watching(self):
        self._automatic_timer.stop()

    def _poll_ports(self):
        parent = self.parentWidget()
        if (self._polling or self._running or self._repair_running or not self._idle()
                or parent is None or not parent.isVisible()):
            return
        self._polling = True
        scan = _Scan(self._read_ports)
        scan.result.ready.connect(self._polled, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(scan)

    def _polled(self, result):
        self._polling = False
        if (result is None or not self._automatic_timer.isActive()
                or not self._idle() or self._running or self._repair_running):
            return
        rows, devices = result
        ports = tuple(name for name, _ in rows)
        changed = ports != self._ports
        if changed:
            self._apply_ports(rows)
            self._ports = ports
        if changed or devices != self._devices:
            self._show_result(devices)

    def refresh(self, available_ports):
        self._ports = tuple(available_ports)
        self._repair_available = False
        self.hide()
        if sys.platform != "win32":
            self._show_result(())
        elif self._running:
            self._refresh_pending = True
        else:
            self._start_scan()

    def _start_scan(self):
        self._running = True
        scan = _Scan()
        scan.result.ready.connect(self._scan_finished, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(scan)

    def _scan_finished(self, devices):
        self._running = False
        if self._refresh_pending:
            self._refresh_pending = False
            self._start_scan()
            return
        self._show_result(devices)

    def _show_result(self, devices):
        self._devices = devices
        message, ftdi_help = connection_diagnostic(devices, self._ports)
        html = escape(message).replace("\n", "<br>")
        self._repair_available = bool(ftdi_help and installed_assistant())
        if ftdi_help:
            html += (
                f'<br><a style="color:{LIGHT.primary_pressed}" href="{FTDI_VCP_URL}">'
                "Consulter les pilotes officiels FTDI</a>."
            )
        if self._repair_available and not self._repair_running:
            html += f' <a style="color:{LIGHT.primary_pressed}" href="ftdi-repair">Installer le pilote FTDI</a>'
        if self._repair_running:
            html += "<br>Assistant FTDI en cours…"
        elif self._repair_message:
            html += "<br>" + escape(self._repair_message)
        self.setText(html)
        self.setVisible(bool(html))

    def _activate_link(self, link):
        if link == FTDI_VCP_URL:
            QDesktopServices.openUrl(QUrl(link))
        elif link == "ftdi-repair" and self._repair_available and not self._repair_running:
            self._repair_running = True
            self.setText("Assistant FTDI en cours…")
            repair = _Repair()
            repair.result.ready.connect(self._repair_finished, Qt.ConnectionType.QueuedConnection)
            QThreadPool.globalInstance().start(repair)

    def _repair_finished(self, result):
        self._repair_running = False
        self._repair_message, refresh = result
        if refresh:
            self.ports_changed.emit()
        else:
            self._show_result(self._devices)
