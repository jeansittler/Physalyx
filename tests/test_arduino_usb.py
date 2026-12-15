import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from physalix.arduino_usb import (
    UsbSerialDevice, connection_diagnostic, present_usb_serial_devices, usb_serial_interface,
)
from physalix.ui.acquisition_tab import AcquisitionTab
from physalix.ui.spectrophotometry_tab import SpectrophotometryTab


def device(hardware_id, name, problem=0, port="", driver=True):
    ids = (hardware_id,)
    return UsbSerialDevice(ids, name, "", usb_serial_interface(ids), problem, driver, port)


def ftdi(problem=28, port=""):
    return device(r"USB\VID_0403&PID_6001&REV_0600", "FT232R USB UART", problem, port, problem != 28)


class ArduinoUsbTests(unittest.TestCase):
    def test_empty_and_recognized_uno(self):
        self.assertIn("Aucun périphérique série", connection_diagnostic((), ())[0])
        uno = device(r"USB\VID_2341&PID_0043", "Arduino Uno", port="COM3")
        self.assertEqual(uno.interface, "Arduino Uno")
        self.assertEqual(connection_diagnostic((uno,), ("com3",)), ("", False))

    def test_missing_driver_is_detected_even_with_another_port(self):
        message, help_link = connection_diagnostic((ftdi(),), ("COM8",))
        self.assertTrue(help_link)
        self.assertIn("FT232R USB UART", message)
        self.assertIn("code Windows 28", message)

    def test_other_failures_do_not_suggest_ftdi(self):
        ch340 = device(r"USB\VID_1A86&PID_7523", "CH340", 28)
        message, help_link = connection_diagnostic((ftdi(43), ch340), ())
        self.assertFalse(help_link)
        self.assertIn("code Windows 43", message)
        self.assertIn("CH340 est indisponible", message)
        self.assertEqual(usb_serial_interface((r"USB\VID_0403&PID_60010",)), "")
        self.assertEqual(usb_serial_interface((r"FTDIBUS\VID_0403+PID_6001+AB",)), "FTDI")
        self.assertEqual(usb_serial_interface((r"FTDIBUS\COMPORT&VID_0403&PID_6001",)), "FTDI")

    def test_driver_associated_but_port_unavailable(self):
        message, help_link = connection_diagnostic((ftdi(0, "COM3"),), ("COM8",))
        self.assertIn("COM3 n'est pas disponible", message)
        self.assertFalse(help_link)
        self.assertEqual(connection_diagnostic((ftdi(0, "COM3"),), ("COM3",)), ("", False))

    def test_non_windows(self):
        with patch("physalix.arduino_usb.sys.platform", "linux"):
            self.assertEqual(present_usb_serial_devices(), ())

    def test_both_tabs_show_the_same_diagnostic_and_clear_it_on_refresh(self):
        app = QApplication.instance() or QApplication([])
        for tab_class in (AcquisitionTab, SpectrophotometryTab):
            with self.subTest(tab=tab_class.__name__), patch(
                "physalix.ui.arduino_usb_status.ArduinoUsbStatus._start_scan"
            ):
                tab = tab_class()
                try:
                    tab.refresh_ports()
                    tab.usb_status._scan_finished((ftdi(),))
                    self.assertIn("Consulter les pilotes officiels FTDI", tab.usb_status.text())
                    tab.usb_status.refresh(("COM3",))
                    tab.usb_status._scan_finished((ftdi(0, "COM3"),))
                    self.assertTrue(tab.usb_status.isHidden())
                finally:
                    tab.shutdown()
                    tab.deleteLater()
                    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                    app.processEvents()

    def test_hotplug_preserves_selection_and_does_not_change_busy_tabs(self):
        app = QApplication.instance() or QApplication([])
        for cls in (AcquisitionTab, SpectrophotometryTab):
            with self.subTest(tab=cls.__name__):
                tab = cls()
                try:
                    tab.usb_status._scan_finished(())
                    tab._apply_port_rows((("COM1", "COM1"), ("COM2", "COM2")))
                    tab.port_combo.setCurrentIndex(1)
                    tab.usb_status._ports = ("COM1", "COM2")
                    tab.usb_status._polled(((("COM2", "COM2"), ("COM3", "COM3")), ()))
                    self.assertEqual(tab.port_combo.currentData(), "COM2")
                    with patch.object(tab.usb_status, "_idle", return_value=False):
                        tab.usb_status._polled(((("COM3", "COM3"),), ()))
                        self.assertEqual(tab.port_combo.currentData(), "COM2")
                    tab.usb_status._polled(((("COM3", "COM3"),), ()))
                    self.assertEqual(tab.port_combo.currentData(), "COM3")
                finally:
                    tab.shutdown()
                    tab.deleteLater()
                    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                    app.processEvents()
