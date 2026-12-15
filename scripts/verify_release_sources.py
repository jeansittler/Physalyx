"""Fail closed unless a release's source dossier covers its audited runtime."""

import argparse
import hashlib
import json
from pathlib import Path
import sys


EXTRA_COMPONENTS = {
    "CPython", "NumPy", "SciPy", "OpenBLAS (NumPy)", "OpenBLAS (SciPy)",
    "Microsoft runtime", "PyInstaller bootloader", "pyqtgraph", "winpthread",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(installer, audit_path, dossier):
    audit = json.loads(audit_path.read_text(encoding="utf-8-sig"))
    directory = dossier.parent.resolve()
    evidence = json.loads(dossier.read_text(encoding="utf-8-sig"))
    if (evidence["release"] != audit["physalix"]
            or evidence["installer_sha256"] != digest(installer)
            or evidence["runtime_audit_sha256"] != digest(audit_path)):
        raise ValueError("Le dossier doit correspondre au binaire et à son inventaire.")
    required = EXTRA_COMPONENTS | {entry["name"] for entry in audit["declared_components"]}
    missing = required - evidence["components"].keys()
    if missing:
        raise ValueError("Composants sans dossier : " + ", ".join(sorted(missing)))
    if evidence["unresolved"]:
        raise ValueError("Provenances ou obligations ouvertes : " + "; ".join(evidence["unresolved"]))
    for name in sorted(required):
        component = evidence["components"][name]
        if not component["provenance"].strip() or not component["obligations"].strip():
            raise ValueError(f"{name} : provenance et obligations requises.")
        files = component["files"]
        kinds = {item["kind"] for item in files}
        if "notice" not in kinds or ("source" not in kinds and not component.get("source_exemption")):
            raise ValueError(f"{name} : notices et sources ou justification requises.")
        for item in files:
            path = (directory / item["path"]).resolve(strict=True)
            if not path.is_relative_to(directory) or digest(path) != item["sha256"]:
                raise ValueError(f"{name} : fichier absent du dossier ou empreinte divergente.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", type=Path)
    parser.add_argument("audit", type=Path)
    parser.add_argument("dossier", type=Path)
    args = parser.parse_args()
    try:
        verify(args.installer, args.audit, args.dossier)
    except (OSError, KeyError, TypeError, ValueError) as error:
        sys.exit(f"Publication bloquée : {error}")
    print("Dossier de sources vérifié. Confirmer son accès public avec les binaires.")
