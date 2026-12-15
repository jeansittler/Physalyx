"""Prepare local release assets from a verified FTDI candidate."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from physalix import __version__
from physalix.release_notes import load_release_notes
from physalix.updates import (
    Manifest, DISTRIBUTION_REPOSITORY_URL, sha256_file, version_tuple,
)
from scripts.verify_release_sources import verify as verify_release_sources


def cumulative_notes(changelog):
    return "\n\n".join(
        f"Version {entry['version']}\n\n"
        + "\n".join(f"• {note}" for note in entry["notes"])
        for entry in reversed(changelog)
    )


def prepare(directory):
    version_tuple(__version__)
    changelog = list(reversed(load_release_notes(
        require_current=True, current_version=__version__
    )))
    installer = directory / f"Physalyx-Setup-{__version__}.exe"
    if not installer.is_file() or not installer.stat().st_size:
        raise ValueError(f"Installer missing or empty: {installer.name}")
    # Reject an incorrectly renamed older installer, using the existing build dependency.
    import pefile
    with pefile.PE(str(installer), fast_load=False) as pe:
        major, minor, patch = version_tuple(__version__)
        fixed = pe.VS_FIXEDFILEINFO[0]
        if (fixed.FileVersionMS, fixed.FileVersionLS) != ((major << 16) | minor, patch << 16):
            raise ValueError("Installer PE version does not match project version")
    data = dict(version=__version__,
                installer_url=f"{DISTRIBUTION_REPOSITORY_URL}/releases/download/v{__version__}/{installer.name}",
                installer_filename=installer.name,
                size=installer.stat().st_size,
                sha256=sha256_file(installer),
                notes=cumulative_notes(changelog),
                changelog=changelog,
                mandatory=False)
    raw = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    Manifest.parse(raw)
    target = directory / "update.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(raw, encoding="utf-8")
    temporary.replace(target)
    return target


def promote_ftdi(build_root, directory, sign_tool, expected_sha256, source_dossier=None):
    """Require the output and evidence of the signed FTDI build before naming public assets."""
    build_root = build_root.resolve(strict=True)
    evidence = build_root / "artifacts"
    staging = evidence / "ftdi-validation"
    candidate = staging / f"Physalyx-Setup-FTDI-Validation-Auto-{__version__}.exe"
    app = build_root / "dist" / "Physalyx" / "Physalyx.exe"
    report = (evidence / "release-tests.log").read_bytes()
    if not re.search(rb"(?m)^Ran \d+ tests in [^\r\n]+\r?\n\s*OK\s*\Z", report):
        raise ValueError("Le rapport complet de tests réussi est requis.")
    for name in ("distribution-check.json", "normal-launch-check.json"):
        check = json.loads((evidence / name).read_text(encoding="utf-8-sig"))
        if check.get("ok") is not True or Path(check["executable"]) != app:
            raise ValueError(f"Contrôle de distribution invalide : {name}")
    manifest = json.loads((evidence / "bundle-manifest.json").read_text(encoding="utf-8"))
    if manifest["version"] != __version__:
        raise ValueError("Version du bundle différente du candidat.")
    app_records = [item for item in manifest["files"] if item["path"] == app.name]
    if (len(app_records) != 1 or app_records[0]["size"] != app.stat().st_size
            or app_records[0]["sha256"] != sha256_file(app)):
        raise ValueError("L'application signée diffère du bundle contrôlé.")
    if directory.exists():
        raise ValueError("Le dossier des assets locaux doit être neuf.")
    digest = sha256_file(candidate)
    if digest != expected_sha256.lower():
        raise ValueError("Le candidat ne correspond pas au SHA-256 autorisé pour la promotion.")
    if (candidate.with_suffix(".exe.sha256").read_text(encoding="ascii").split()
            != [digest, candidate.name]):
        raise ValueError("Empreinte de sortie FTDI incohérente.")
    if source_dossier is None:
        raise ValueError("Dossier de sources tierces requis avant préparation des assets publics.")
    verify_release_sources(candidate, evidence / "third-party-inventory.json", source_dossier)
    compile_logs = []
    for path in staging.glob("packaging-*/installer-compile.log"):
        raw = path.read_bytes()
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        log = raw.decode(encoding, errors="replace")
        if all(marker in log for marker in (
            "Successful compile", candidate.name, "Physalyx-Ftdi-Repair.exe",
            "ftdibus.cat", "ftdiport.cat", "stage_ftdi.ps1",
        )):
            compile_logs.append(path)
    if len(compile_logs) != 1:
        raise ValueError("La compilation FTDI doit être attestée par un journal unique.")
    work = compile_logs[0].parent
    runtimes = []
    for name in ("installer-runtime", "repair-runtime"):
        items = list((work / name).glob("uninst-*.e32"))
        if len(items) != 1:
            raise ValueError(f"Désinstalleur signé attendu : {name}")
        runtimes.extend(items)
    windows_powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0"
    environment = dict(os.environ, PSModulePath=str(windows_powershell / "Modules"))
    for binary in (candidate, app, work / "stage" / "Physalyx-Ftdi-Repair.exe", *runtimes):
        subprocess.run([
            str(windows_powershell / "powershell.exe"),
            "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
            "-File", str(ROOT / "scripts" / "sign_release.ps1"),
            "-FilePath", str(binary), "-VerifyOnly", "-SignTool", str(sign_tool),
            "-CertificateThumbprint", "2ab2e1ce2e420168237ed606cf324ad2da45f809",
            "-TimestampUrl", "http://time.certum.pl/",
        ], check=True, env=environment)
    with TemporaryDirectory(prefix="physalyx-release-", dir=directory.parent) as temp:
        local = Path(temp) / "assets"
        local.mkdir()
        installer = local / f"Physalyx-Setup-{__version__}.exe"
        with candidate.open("rb") as source, installer.open("xb") as target:
            shutil.copyfileobj(source, target)
        if sha256_file(installer) != digest:
            raise ValueError("La copie publique locale diffère du candidat vérifié.")
        target = prepare(local)
        installer.with_suffix(".exe.sha256").write_text(f"{digest}  {installer.name}\n", encoding="ascii")
        local.rename(directory)
    return directory / target.name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=ROOT / "artifacts")
    parser.add_argument("--promote-ftdi", type=Path, help="Instantané de compilation FTDI signé")
    parser.add_argument("--sign-tool", type=Path)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--source-dossier", type=Path)
    args = parser.parse_args()
    if (args.promote_ftdi is None or args.sign_tool is None
            or args.source_dossier is None
            or not re.fullmatch(r"[a-fA-F0-9]{64}", args.expected_sha256 or "")
            or args.artifacts.resolve() == ROOT / "artifacts"):
        parser.exit(1, "Publication bloquée : fournir le candidat FTDI, SignTool et un dossier local neuf.\n")
    print(promote_ftdi(
        args.promote_ftdi, args.artifacts.resolve(), args.sign_tool.resolve(strict=True),
        args.expected_sha256, args.source_dossier.resolve(strict=True),
    ))
