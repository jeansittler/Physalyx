"""Launch only the installer-registered FTDI assistant, with a pinned executable."""

from contextlib import ExitStack, contextmanager
import hashlib
import os
from pathlib import Path
import re
import stat
import sys


_KEY = r"Software\Physalyx\FtdiRepair"
_EXE = "Physalyx-Ftdi-Repair.exe"


def installed_assistant():
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _KEY, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            path, kind = winreg.QueryValueEx(key, "Path")
            digest, hash_kind = winreg.QueryValueEx(key, "SHA256")
        if kind != winreg.REG_SZ or hash_kind != winreg.REG_SZ:
            return None
        path = Path(path)
        if (path.is_absolute() and re.fullmatch(r"[a-zA-Z]:", path.drive)
                and path.name == _EXE and ".." not in path.parts
                and re.fullmatch(r"[a-fA-F0-9]{64}", digest) and path.is_file()):
            return path, digest.lower()
    except OSError:
        pass
    return None


@contextmanager
def _pin(path, *, directory=False):
    import ctypes as c
    from ctypes import wintypes as w
    import msvcrt

    kernel = c.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    flags = 0x00200000 | (0x02000000 if directory else 0)  # OPEN_REPARSE_POINT, BACKUP_SEMANTICS
    handle = create(str(path), 0x80000000, 1, None, 3, flags, None)  # only FILE_SHARE_READ
    if handle == c.c_void_p(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError("Un lien Windows remplace le fichier ou son dossier.")
        if directory:
            yield
        else:
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
            handle = None  # The descriptor owns the handle.
            with os.fdopen(fd, "rb") as stream:
                yield stream
    finally:
        if handle is not None:
            kernel.CloseHandle(handle)


def _run_elevated(path):
    import ctypes as c
    from ctypes import wintypes as w

    class ShellExecuteInfo(c.Structure):
        _fields_ = [
            ("cbSize", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND),
            ("verb", w.LPCWSTR), ("file", w.LPCWSTR), ("parameters", w.LPCWSTR),
            ("directory", w.LPCWSTR), ("show", c.c_int), ("instance", w.HINSTANCE),
            ("idList", w.LPVOID), ("className", w.LPCWSTR), ("classKey", w.HKEY),
            ("hotKey", w.DWORD), ("iconOrMonitor", w.HANDLE), ("process", w.HANDLE),
        ]

    shell = c.WinDLL("shell32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    ole = c.WinDLL("ole32")
    kernel.GetSystemDirectoryW.argtypes = (w.LPWSTR, w.UINT)
    kernel.WaitForSingleObject.argtypes = (w.HANDLE, w.DWORD)
    kernel.WaitForSingleObject.restype = w.DWORD
    kernel.GetExitCodeProcess.argtypes = (w.HANDLE, c.POINTER(w.DWORD))
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    shell.ShellExecuteExW.argtypes = (c.POINTER(ShellExecuteInfo),)
    directory = c.create_unicode_buffer(32768)
    if not 0 < kernel.GetSystemDirectoryW(directory, len(directory)) < len(directory):
        raise c.WinError(c.get_last_error())
    info = ShellExecuteInfo(cbSize=c.sizeof(ShellExecuteInfo), fMask=0x540,
                            verb="runas", file=str(path), directory=directory.value, show=1)
    hr = ole.CoInitializeEx(None, 0x6)
    if hr < 0:
        raise OSError("Initialisation de l'assistant Windows impossible.")
    try:
        if not shell.ShellExecuteExW(c.byref(info)):
            error = c.get_last_error()
            if error == 1223:
                return 1223
            raise c.WinError(error)
        if not info.process:
            raise OSError("Processus de réparation introuvable.")
        try:
            code = w.DWORD()
            if (kernel.WaitForSingleObject(info.process, 0xFFFFFFFF) != 0
                    or not kernel.GetExitCodeProcess(info.process, c.byref(code))):
                raise c.WinError(c.get_last_error())
            return code.value
        finally:
            kernel.CloseHandle(info.process)
    finally:
        ole.CoUninitialize()


def repair_ftdi():
    """Re-read HKLM and keep path and bytes stable until the elevated helper exits."""
    assistant = installed_assistant()
    if assistant is None:
        return "Le paquet FTDI local est indisponible.", False
    path, digest = assistant
    try:
        with ExitStack() as locks:
            for directory in reversed(path.parents):
                if directory != Path(path.anchor):
                    locks.enter_context(_pin(directory, directory=True))
            stream = locks.enter_context(_pin(path))
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                return "L'intégrité de l'assistant FTDI ne peut pas être confirmée.", False
            code = _run_elevated(path)
    except OSError:
        return "Windows n'a pas pu ouvrir l'assistant FTDI de façon sûre.", False
    if code in (2, 5, 20, 1223):
        return "Installation du pilote FTDI annulée.", False
    if code == 3010:
        return "Windows signale qu'un redémarrage peut être nécessaire pour le pilote FTDI.", True
    if code == 0:
        return "La configuration USB est terminée. Les ports sont actualisés.", True
    if code == 16:
        return "Windows n’a pas pu configurer le spectrophotomètre connecté.", True
    if code == 14:
        return "Préparation FTDI incomplète. Consultez le journal de l'assistant.", True
    return "La préparation du pilote FTDI a échoué. Consultez le journal de l'assistant.", False
