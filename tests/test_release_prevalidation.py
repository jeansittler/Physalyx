import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.watch_release_tests import run_tests


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "win32", "Windows release prevalidation")
class ReleasePrevalidationTests(unittest.TestCase):
    def test_gate_requires_summary(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "tests.log"
            command = [sys.executable, "-c"]
            self.assertEqual(run_tests([*command, "print('Ran 1 test in 0.1s\\n\\nOK')"], log), 0)
            self.assertEqual(run_tests([*command, "print('incomplete')"], log), 125)
            self.assertEqual(run_tests([*command, "raise SystemExit(7)"], log), 7)

    def test_timeout_intercepts_descendants_and_keeps_log(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "tests.log"
            code = (
                "import subprocess,sys,time;"
                "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);"
                "print(os.getpid(),p.pid,flush=True);time.sleep(30)"
            )
            result = run_tests([sys.executable, "-c", "import os;" + code], log, timeout=1.5, stall=10)
            self.assertEqual(result, 124)
            lines = log.read_text().splitlines()
            pids = map(int, lines[0].split())
            self.assertIn("deadline exceeded", "\n".join(lines))
            import ctypes
            from ctypes import wintypes

            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
            for pid in pids:
                handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
                if handle:
                    try:
                        self.assertEqual(kernel.WaitForSingleObject(handle, 0), 0)
                    finally:
                        kernel.CloseHandle(handle)
                else:
                    self.assertEqual(ctypes.get_last_error(), 87)  # PID no longer exists
            log.unlink()  # No retry or grace period after the supervisor returns.

    def test_stalled_suite_is_distinct_from_deadline(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "tests.log"
            result = run_tests([sys.executable, "-c", "import time;time.sleep(30)"],
                               log, timeout=10, stall=0.6)
            self.assertEqual(result, 124)
            self.assertIn("no completed test", log.read_text())

    def test_ftdi_host_ignores_poisoned_environment(self):
        stage = ROOT / "packaging/installer/stage_ftdi.ps1"
        inno = (stage.parent / "ftdi-setup.iss").read_text(encoding="utf-8")
        self.assertIn("-NoProfile -NonInteractive", inno)
        self.assertIn("CREATE_UNICODE_ENVIRONMENT", inno)
        self.assertIn("VerifyFtdiPayload(Directory)", inno)
        system = Path(r"C:\Windows\System32")
        powershell = system / "WindowsPowerShell/v1.0/powershell.exe"
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            modules = temp / "Dism"
            modules.mkdir()
            (modules / "Dism.psm1").write_text("throw 'User Dism was loaded'\n", encoding="ascii")
            profile = temp / "Documents/WindowsPowerShell/Microsoft.PowerShell_profile.ps1"
            profile.parent.mkdir(parents=True)
            profile.write_text("throw 'User profile was loaded'\n", encoding="ascii")
            shutil.copyfile(system / "whoami.exe", temp / "pnputil.exe")
            probe = (
                f". '{stage}'; "
                "$system = Initialize-FtdiHost; "
                "if ($PSModuleAutoLoadingPreference -ne 'None') { throw 'autoload' }; "
                "if ($env:PSModulePath -ne [IO.Path]::Combine($system, 'WindowsPowerShell\\v1.0\\Modules')) "
                "{ throw 'module path' }; "
                "if ((Get-Command pnputil.exe).Source -ne [IO.Path]::Combine($system,'pnputil.exe')) "
                "{ throw 'path shadow' }; "
                "Import-FtdiSystemModule Microsoft.PowerShell.Utility; "
                "Import-FtdiSystemModule Dism; Import-FtdiSystemModule CimCmdlets; Import-FtdiSystemModule PnpDevice; "
                "if ((Get-Module Dism).ModuleBase -ne [IO.Path]::Combine($env:PSModulePath,'Dism')) "
                "{ throw 'module shadow' }; "
                f"try {{ Assert-ProtectedFtdiPath ([IO.DirectoryInfo]::new('{temp}')); "
                "$badAclAccepted=$true } catch { $badAclAccepted=$false }; "
                "if ($badAclAccepted) { throw 'unsafe ACL accepted' }"
            )
            poisoned = dict(os.environ, PSModulePath=directory, PATH=directory, USERPROFILE=directory)
            subprocess.run(
                [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
                 "-Command", probe],
                cwd=temp, env=poisoned, timeout=30, check=True,
            )
