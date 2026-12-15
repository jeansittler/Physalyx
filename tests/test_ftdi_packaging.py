import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock
import zipfile

from scripts.prepare_ftdi_payload import prepare_payload, require_redistribution
from scripts.verify_ftdi_archive import REFERENCE


ROOT = REFERENCE.parents[2]


class FtdiPackagingTests(unittest.TestCase):
    def test_standard_configuration_and_release_gate(self):
        source = (REFERENCE.parent / "Physalix.iss").read_text(encoding="utf-8")
        self.assertIn("#else\nOutputBaseFilename=Physalyx-Setup-{#AppVersion}", source)
        self.assertIn('#ifdef FtdiRepairFile\nSource: "{#FtdiRepairFile}', source)
        self.assertIn('Root: HKLM64; Subkey: "Software\\Physalyx\\FtdiRepair"', source)
        repair = (REFERENCE.parent / "ftdi-repair.iss").read_text(encoding="utf-8")
        self.assertIn('PrivilegesRequired=admin', repair)
        self.assertIn('Uninstallable=no', repair)
        build = (ROOT / "scripts/build_release.ps1").read_text(encoding="utf-8")
        self.assertIn("[string]$FtdiArchive = ''", build)
        self.assertLess(build.index("--check-redistribution"), build.index("'--clean'"))
        with self.assertRaisesRegex(ValueError, "accord écrit"):
            require_redistribution({"redistribution_confirmed": False})
        reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
        require_redistribution(reference)
        with self.assertRaisesRegex(ValueError, "accord écrit"):
            require_redistribution(dict(reference, archive_sha256="0" * 64))

    def test_main_setup_uses_shared_consent_and_no_second_wizard(self):
        main = (REFERENCE.parent / "Physalix.iss").read_text(encoding="utf-8")
        repair = (REFERENCE.parent / "ftdi-repair.iss").read_text(encoding="utf-8")
        shared = (REFERENCE.parent / "ftdi-setup.iss").read_text(encoding="utf-8")
        package = (ROOT / "scripts/package_ftdi.ps1").read_text(encoding="utf-8")
        for setup in (main, repair):
            self.assertIn('#include "ftdi-setup.iss"', setup)
            self.assertIn("Check: ShouldStageFtdi", setup)
        self.assertNotIn("Physalyx-Ftdi-Repair.exe", main.split("[Run]", 1)[1])
        self.assertIn('#define FtdiStandalone', repair)
        self.assertIn("AcceptFtdi.Checked := True", shared)
        self.assertIn("FtdiAccepted := False", shared)
        self.assertIn("WizardForm.NextButton.Caption", shared)
        self.assertIn("FtdiAccepted := AcceptFtdi.Checked and not RefuseFtdi.Checked", shared)
        self.assertIn("Result := FtdiAccepted", shared)
        self.assertIn("UsePreviousTasks=no", main)
        desktop = next(line for line in main.splitlines() if line.startswith('Name: "desktopicon"'))
        self.assertNotIn("unchecked", desktop)
        self.assertIn("Tasks: desktopicon", main)
        launch = next(line for line in main.splitlines() if 'Description: "Lancer Physalyx"' in line)
        self.assertIn("postinstall", launch)
        self.assertNotIn("unchecked", launch)
        self.assertIn("if WizardSilent or not IsX64OS or not IsAdminInstallMode", shared)
        self.assertIn("Continuer sans installer le pilote USB", shared)
        self.assertEqual(shared.count("CreateCustomPage("), 1)
        self.assertIn("if not ShouldStageFtdi then", shared)
        self.assertIn('"/DFtdiRepairHash=$repairHash", "/DFtdiStage=$stage"', package)
        self.assertIn("if not VerifyFtdiPayload(Directory)", shared)

    def test_public_manifest_command_is_blocked(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/prepare_release.py")],
            cwd=ROOT, timeout=10, capture_output=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"FTDI", result.stderr)

    def test_explicit_payload_preparation(self):
        reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cdm.zip"
            out = Path(directory) / "stage"
            signature = Mock()
            with self.assertRaisesRegex(ValueError, "introuvable"):
                prepare_payload(path, reference, out, signature)

            with zipfile.ZipFile(path, "w") as archive:
                for catalog, members in reference["verified_catalog_members"].items():
                    archive.writestr(catalog, b"catalogue factice")
                    for member in members:
                        archive.writestr(member, b"; Licence FTDI\r\n[Version]\r\n")
                archive.writestr("ftd2xx.h", b"notice")
            with self.assertRaisesRegex(ValueError, "SHA-256 incorrecte"):
                prepare_payload(path, reference, out, signature)
            self.assertFalse(out.exists())
            signature.assert_not_called()

            reference["archive_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            prepare_payload(path, reference, out, signature)
            self.assertEqual(signature.call_count, 6)
            self.assertEqual((out / "payload/ftdibus.inf").read_bytes(),
                             b"; Licence FTDI\r\n[Version]\r\n")
            check = (out / "ftdi-verify.iss").read_text(encoding="ascii")
            self.assertIn("stage_ftdi.ps1", check)
            self.assertIn("amd64\\ftser2k.sys", check)
            self.assertIn("Licence FTDI", (out / "ftdi-licence.txt").read_text(encoding="utf-8-sig"))

    @unittest.skipUnless(shutil.which("powershell.exe"), "Windows PowerShell required")
    def test_runtime_decisions_with_mocked_driver_store_and_pnputil(self):
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned", "-Command",
             "& '.\\tests\\ftdi_stage_simulation.ps1'"],
            cwd=ROOT, timeout=30, check=True,
        )
