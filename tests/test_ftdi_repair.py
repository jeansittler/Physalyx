import hashlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import contextmanager
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from physalix.arduino_usb import UsbSerialDevice
from physalix.ftdi_repair import _pin, installed_assistant, repair_ftdi
from physalix.ui.arduino_usb_status import ArduinoUsbStatus


class FtdiRepairTests(unittest.TestCase):
    def test_non_windows_and_missing_package(self):
        with patch("physalix.ftdi_repair.sys.platform", "linux"):
            self.assertIsNone(installed_assistant())
            self.assertEqual(repair_ftdi(), ("Le paquet FTDI local est indisponible.", False))

    def test_integrity_locks_and_elevation_results(self):
        content = b"assistant de test"
        locked = []

        @contextmanager
        def pin(path, directory=False):
            locked.append(path)
            try:
                yield None if directory else io.BytesIO(content)
            finally:
                locked.pop()

        path = Path("C:/Program Files/Physalyx FTDI/Physalyx-Ftdi-Repair.exe")

        def run(pinned_path):
            self.assertEqual(pinned_path, path)
            self.assertEqual(locked[-1], path)
            self.assertIn(path.parent, locked)
            return code

        with patch("physalix.ftdi_repair._pin", pin), patch(
            "physalix.ftdi_repair.installed_assistant", return_value=(path, "0" * 64)
        ) as installed, patch("physalix.ftdi_repair._run_elevated", side_effect=run) as launch:
            self.assertIn("intégrité", repair_ftdi()[0])
            launch.assert_not_called()
            installed.return_value = path, hashlib.sha256(content).hexdigest()
            for code, text, refresh in ((1223, "annulée", False), (13, "échoué", False),
                                        (0, "terminée", True), (3010, "redémarrage", True)):
                message, should_refresh = repair_ftdi()
                self.assertIn(text, message)
                self.assertEqual(should_refresh, refresh)
                self.assertEqual(locked, [])

    @unittest.skipUnless(sys.platform == "win32", "Windows sharing modes required")
    def test_native_pin_denies_write_and_rename(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "helper.exe"
            path.write_bytes(b"fixture")
            with _pin(path) as stream:
                self.assertEqual(stream.read(), b"fixture")
                with self.assertRaises(OSError):
                    path.write_bytes(b"substitution")
                with self.assertRaises(OSError):
                    path.rename(path.with_suffix(".old"))

    def test_contextual_link_and_refresh(self):
        app = QApplication.instance() or QApplication([])
        widget = ArduinoUsbStatus()
        missing = UsbSerialDevice((), "FT232R", "FTDI", "FTDI", 28, False, "")
        ready = UsbSerialDevice((), "FT232R", "FTDI", "FTDI", 0, True, "COM3")
        with patch("physalix.ui.arduino_usb_status.installed_assistant") as assistant:
            assistant.return_value = None
            widget._show_result((missing,))
            self.assertIn("officiels FTDI", widget.text())
            self.assertNotIn("ftdi-repair", widget.text())
            assistant.return_value = ("installed", "digest")
            widget._show_result((missing,))
            self.assertIn("ftdi-repair", widget.text())
            widget._show_result((ready,))
            self.assertNotIn("ftdi-repair", widget.text())
            calls = []
            widget.ports_changed.connect(lambda: calls.append(True))
            widget._repair_finished(("Annulé", False))
            self.assertEqual(calls, [])
            widget._repair_finished(("Pilote prêt", True))
            self.assertEqual(calls, [True])
        widget.deleteLater()
        app.processEvents()
