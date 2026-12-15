"""Verify r2 source and bundle evidence without rebuilding or rerunning the application."""

import hashlib
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
PACKAGING_CHANGES = {
    "scripts/build_release.ps1", "scripts/package_ftdi.ps1", "scripts/verify_ftdi_resume.py",
    "packaging/installer/ftdi-repair.iss", "packaging/installer/FTDI.md",
    "packaging/installer/Physalix.iss", "packaging/installer/ftdi-setup.iss",
    "packaging/installer/stage_ftdi.ps1", "scripts/prepare_release.py",
    ".github/workflows/build-windows.yml", "tests/test_updates.py",
    "tests/test_ftdi_packaging.py", "tests/ftdi_stage_simulation.ps1",
    "PROJECT_CONTEXT.md",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(root):
    artifacts = root / "artifacts"
    snapshot = json.loads((root / "validation-snapshot.json").read_text(encoding="utf-8"))
    for name, expected in snapshot["files"].items():
        if name not in PACKAGING_CHANGES and digest(root / name) != expected:
            raise ValueError(f"Validated source changed: {name}")
    expected_sources = {name.casefold() for name in snapshot["files"]}
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if relative.parts[0] in {"artifacts", "build", "dist"} or "__pycache__" in relative.parts:
            continue
        if path.is_file() and relative.as_posix().casefold() not in expected_sources:
            if relative.as_posix() not in PACKAGING_CHANGES | {"validation-snapshot.json"}:
                raise ValueError(f"Unexpected source: {relative}")
    log = (artifacts / "release-tests.log").read_bytes()
    if not re.search(rb"(?m)^Ran 741 tests in [^\r\n]+\r?\n\s*OK\s*\Z", log):
        raise ValueError("The completed, successful r2 test report is required.")
    bundle = root / "dist/Physalyx"
    for report in ("distribution-check.json", "normal-launch-check.json"):
        result = json.loads((artifacts / report).read_text(encoding="utf-8-sig"))
        if result.get("ok") is not True or Path(result["executable"]) != bundle / "Physalyx.exe":
            raise ValueError(f"Invalid previous check: {report}")
    manifest = json.loads((artifacts / "bundle-manifest.json").read_text(encoding="utf-8"))
    expected = {Path(item["path"]): item for item in manifest["files"]}
    actual = {file.relative_to(bundle) for file in bundle.rglob("*") if file.is_file()}
    if len(expected) != 722 or expected.keys() != actual:
        raise ValueError("The bundle file inventory differs from the r2 report.")
    for name, item in expected.items():
        path = bundle / name
        if path.resolve() != path or path.stat().st_size != item["size"] or digest(path) != item["sha256"]:
            raise ValueError(f"Validated bundle file changed: {name}")
    print("r2 evidence verified: 741 tests, source snapshot, 722 bundle files and smoke test.")


if __name__ == "__main__":
    try:
        verify(ROOT)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(str(error))
