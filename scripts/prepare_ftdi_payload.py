"""Prepare the optional Inno payload from a qualified local FTDI archive."""

import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import zipfile

from scripts.verify_ftdi_archive import REFERENCE, verify_archive


ROOT = REFERENCE.parent


def prepare_payload(archive, reference, output, verify_signature):
    digest = verify_archive(archive, reference)
    data = archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("L'archive FTDI a changé pendant le contrôle.")
    if not reference["catalog_signatures_verified"]:
        raise ValueError("Le paquet FTDI de référence n'est pas qualifié.")
    output.mkdir()
    payload = output / "payload"
    payload.mkdir()
    names = []
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        for entry in package.infolist():
            if entry.is_dir():
                continue
            name = PurePosixPath(entry.filename)
            if any(not re.fullmatch(r"[a-zA-Z0-9_.-]+", part) or part in (".", "..")
                   for part in name.parts):
                raise ValueError(f"Chemin inattendu dans l'archive FTDI : {name}")
            target = payload.joinpath(*name.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(package.read(entry))
            names.append(name.as_posix())

    for catalogue, members in reference["verified_catalog_members"].items():
        verify_signature(payload / catalogue)
        for member in members:
            verify_signature(payload / catalogue, payload / member)

    helper = "stage_ftdi.ps1"
    shutil.copyfile(ROOT / helper, payload / helper)
    names.append(helper)
    # Display copy only. The original signed INF is included byte for byte.
    inf = (payload / "ftdibus.inf").read_bytes().decode("cp1252")
    notice = inf.split("[Version]", 1)[0].splitlines()
    (output / "ftdi-licence.txt").write_text(
        "\n".join(line.removeprefix(";").strip() for line in notice), encoding="utf-8-sig"
    )
    checks = [
        "function VerifyFtdiPayload(const Directory: String): Boolean;",
        "begin",
        "  Result := True;",
    ]
    for name in sorted(names):
        digest = hashlib.sha256((payload / name).read_bytes()).hexdigest()
        relative = name.replace("/", "\\")
        checks.append(f"  if not CheckFtdiFile(Directory + '\\{relative}', '{digest}') then Result := False;")
    checks.append("end;")
    (output / "ftdi-verify.iss").write_text("\n".join(checks) + "\n", encoding="ascii")


def require_redistribution(reference):
    authorization = reference.get("redistribution_authorization", {})
    if (reference.get("redistribution_confirmed") is not True
            or not authorization.get("archive_sha256")
            or authorization["archive_sha256"] != reference.get("archive_sha256")):
        raise ValueError("Inclusion FTDI bloquée : accord écrit absent pour cette archive.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-redistribution", action="store_true")
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--sign-tool")
    args = parser.parse_args()
    try:
        reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
        require_redistribution(reference)
        if args.check_redistribution:
            return
        if not (args.archive and args.output and args.sign_tool):
            parser.error("--archive, --output et --sign-tool sont requis.")

        def verify_signature(catalogue, member=None):
            files = [str(catalogue)] if member is None else ["/c", str(catalogue), str(member)]
            subprocess.run([args.sign_tool, "verify", "/kp", *files], check=True, timeout=30)

        prepare_payload(args.archive, reference, args.output, verify_signature)
    except (OSError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
