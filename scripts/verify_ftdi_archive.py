"""Vérifier l'archive FTDI locale contre une empreinte de référence approuvée."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile


REFERENCE = Path(__file__).resolve().parents[1] / "packaging/installer/ftdi-driver-reference.json"


def verify_archive(path, reference):
    if not path.is_file():
        raise ValueError("Archive FTDI locale introuvable.")
    expected_hash = reference.get("archive_sha256")
    if not isinstance(expected_hash, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash):
        raise ValueError("Empreinte SHA-256 de référence FTDI non renseignée.")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != expected_hash.lower():
            raise ValueError("Empreinte SHA-256 incorrecte pour l'archive locale FTDI.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            names = [name.casefold() for name in archive.namelist()]
    for inf in reference["expected_infs"]:
        if sum(name.rsplit("/", 1)[-1] == inf.casefold() for name in names) != 1:
            raise ValueError(f"Fichier {inf} manquant ou ambigu dans l'archive FTDI.")
    licence_files = reference["original_licence_files"]
    if not licence_files or any(names.count(name.casefold()) != 1 for name in licence_files):
        raise ValueError("Notices de licence FTDI non renseignées ou introuvables dans l'archive.")
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
        digest = verify_archive(args.archive, reference)
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        parser.exit(1, f"{error}\n")
    print(f"Archive FTDI conforme au manifeste local (SHA-256 {digest}).")


if __name__ == "__main__":
    main()
