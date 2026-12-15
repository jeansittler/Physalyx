"""Diagnostic en lecture seule des interfaces USB-série présentes sous Windows."""

from dataclasses import dataclass
import re
import sys


FTDI_VCP_URL = "https://ftdichip.com/drivers/vcp-drivers/"
_USB_ID = re.compile(
    r"(?:USB\\|FTDIBUS\\(?:COMPORT&)?)VID_([0-9A-F]{4})[&+]PID_([0-9A-F]{4})(?=[&+\\]|$)"
)
_KNOWN_INTERFACES = {
    ("0403", "6001"): "FTDI",
    ("1A86", "7523"): "CH340",
    ("10C4", "EA60"): "CP210x",
}


@dataclass(frozen=True)
class UsbSerialDevice:
    hardware_ids: tuple[str, ...]
    name: str
    manufacturer: str
    interface: str
    problem: int | None
    driver_bound: bool | None
    port_name: str


def usb_serial_interface(ids):
    for hardware_id in ids:
        match = _USB_ID.match(hardware_id.upper())
        if match:
            vid, pid = match.groups()
            if vid in ("2341", "2A03") and pid in ("0001", "0043", "0243"):
                return "Arduino Uno"
            if (vid, pid) in _KNOWN_INTERFACES:
                return _KNOWN_INTERFACES[vid, pid]
    return ""


def connection_diagnostic(devices, available_ports):
    """Les ports énumérés restent la référence pour la disponibilité COM."""
    messages = []
    ftdi_help = False
    ports = {port.upper() for port in available_ports}
    for device in devices:
        name = device.name or device.manufacturer or device.interface
        if device.interface == "FTDI" and device.problem == 28:
            messages.append(
                "Un périphérique USB FTDI a été détecté, mais son pilote est "
                f"manquant ou n'est pas correctement installé ({name}, code Windows 28)."
            )
            ftdi_help = True
        elif device.problem:
            messages.append(f"{name} est indisponible (code Windows {device.problem}).")
        elif device.port_name and device.port_name.upper() not in ports:
            messages.append(f"{name} : le port {device.port_name} n'est pas disponible.")
    if not messages and devices and not ports:
        messages.append(
            "Une interface USB-série a été détectée. Aucun port COM n'est disponible."
        )
    elif not messages and not ports:
        messages.append(
            "Aucun périphérique série détecté. Vérifiez le branchement USB, "
            "puis actualisez la liste des ports."
        )
    return "\n".join(dict.fromkeys(messages)), ftdi_help


def present_usb_serial_devices():
    if sys.platform != "win32":
        return ()

    import ctypes as c
    from ctypes import wintypes as w
    import winreg

    cm = c.WinDLL("cfgmgr32.dll")
    ulong_ptr = c.POINTER(w.ULONG)

    def bind(name, *args):
        function = getattr(cm, name)
        function.argtypes = args
        function.restype = w.DWORD
        return function

    list_size = bind("CM_Get_Device_ID_List_SizeW", ulong_ptr, w.LPCWSTR, w.ULONG)
    get_list = bind("CM_Get_Device_ID_ListW", w.LPCWSTR, w.LPWSTR, w.ULONG, w.ULONG)
    locate = bind("CM_Locate_DevNodeW", ulong_ptr, w.LPCWSTR, w.ULONG)
    status = bind("CM_Get_DevNode_Status", ulong_ptr, ulong_ptr, w.ULONG, w.ULONG)
    property_value = bind(
        "CM_Get_DevNode_Registry_PropertyW",
        w.ULONG, w.ULONG, ulong_ptr, c.c_void_p, ulong_ptr, w.ULONG,
    )
    open_key = bind(
        "CM_Open_DevNode_Key",
        w.ULONG, w.ULONG, w.ULONG, w.ULONG, c.POINTER(w.HANDLE), w.ULONG,
    )

    def read_property(node, prop):
        buffer = c.create_unicode_buffer(4096)
        size = w.ULONG(c.sizeof(buffer))
        if property_value(node, prop, None, buffer, c.byref(size), 0):
            return None
        return buffer[:size.value // c.sizeof(c.c_wchar)].rstrip("\0")

    def port_name(node):
        handle = w.HANDLE()
        # Clé matérielle existante, accès minimal en lecture.
        if open_key(node, winreg.KEY_QUERY_VALUE, 0, 1, c.byref(handle), 0):
            return ""
        try:
            value, kind = winreg.QueryValueEx(handle.value, "PortName")
            return value if kind == winreg.REG_SZ else ""
        except OSError:
            return ""
        finally:
            winreg.CloseKey(handle.value)

    present_only = 0x100
    for _ in range(3):  # Un branchement peut changer la taille entre les deux appels.
        length = w.ULONG()
        if list_size(c.byref(length), None, present_only):
            raise OSError("Impossible de dimensionner la liste des périphériques USB.")
        instance_ids = c.create_unicode_buffer(length.value)
        result = get_list(None, instance_ids, length.value, present_only)
        if result == 0:
            break
        if result != 0x1A:  # CR_BUFFER_SMALL
            raise OSError(f"Énumération USB impossible (CONFIGRET {result}).")
    else:
        raise OSError("La liste des périphériques USB a changé pendant le diagnostic.")

    devices = []
    for instance in instance_ids[:].rstrip("\0").split("\0"):
        if not instance.upper().startswith(("USB\\", "FTDIBUS\\")):
            continue
        node = w.ULONG()
        if locate(c.byref(node), instance, 0):
            continue
        ids = tuple((read_property(node, 2) or instance).split("\0"))
        interface = usb_serial_interface((*ids, instance))
        if not interface:
            continue
        flags, problem = w.ULONG(), w.ULONG()
        result = status(c.byref(flags), c.byref(problem), node, 0)
        driver = read_property(node, 0x0A)  # CM_DRP_DRIVER, clé du pilote associé
        devices.append(UsbSerialDevice(
            ids,
            read_property(node, 0x0D) or read_property(node, 1) or "",
            read_property(node, 0x0C) or "",
            interface,
            None if result else (problem.value if flags.value & 0x400 else 0),
            True if driver else (False if not result and problem.value == 28 else None),
            port_name(node),
        ))
    return tuple(devices)
