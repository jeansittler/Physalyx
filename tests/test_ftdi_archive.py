import hashlib
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts.verify_ftdi_archive import verify_archive


class FtdiArchiveTests(unittest.TestCase):
    def test_local_archive_and_fail_closed_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ftdi.zip"
            reference = {
                "archive_sha256": None,
                "original_licence_files": ["pkg/licence.txt"],
                "expected_infs": ["ftdibus.inf", "ftdiport.inf"],
            }
            with self.assertRaisesRegex(ValueError, "introuvable"):
                verify_archive(path, reference)
            with zipfile.ZipFile(path, "w") as archive:
                for name in ("licence.txt", "ftdibus.inf", "ftdiport.inf"):
                    archive.writestr(f"pkg/{name}", "fixture synthétique")
            with self.assertRaisesRegex(ValueError, "non renseignée"):
                verify_archive(path, reference)
            reference["archive_sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "incorrecte"):
                verify_archive(path, reference)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            reference["archive_sha256"] = digest
            self.assertEqual(verify_archive(path, reference), digest)
            reference["original_licence_files"] = []
            with self.assertRaisesRegex(ValueError, "Notices"):
                verify_archive(path, reference)
