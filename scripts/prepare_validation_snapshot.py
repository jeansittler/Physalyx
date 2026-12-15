"""Export an isolated, verified snapshot of main and the reviewed local changes."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path("tests/fixtures/graph_images/conductimetry_double_equivalence_photo.jpg")
PROJECT_TYPES = {
    "physalix": {".py", ".json", ".ui", ".qss", ".svg", ".png", ".ico"},
    "scripts": {".py", ".ps1"},
    "tests": {".py", ".ps1"},
    "docs": {".md", ".rst"},
    "packaging": {".md", ".json", ".iss", ".ps1", ".py", ".spec", ".ico", ".bmp"},
    ".github": {".yml", ".yaml"},
}
REQUIRED = {
    "scripts/build_release.ps1", "scripts/package_ftdi.ps1",
    "scripts/prepare_ftdi_payload.py", "scripts/verify_ftdi_archive.py",
    "scripts/verify_ftdi_resume.py", "scripts/watch_release_tests.py",
    "scripts/sign_release.ps1", "scripts/verify_distribution.py",
    "packaging/installer/Physalix.iss", "tests/test_ftdi_packaging.py",
}
MANIFEST = "validation-snapshot.json"


def git_paths(root, *args):
    return {Path(path.decode("utf-8")) for path in git(root, "ls-files", *args, "-z").split(b"\0") if path}


def inventory(root):
    tracked = git_paths(root, "--cached")
    untracked = git_paths(root, "--others", "--exclude-standard")
    excluded = {FIXTURE.as_posix(): "Version personnelle remplacée par le blob canonique HEAD."}
    pending = []
    for path in sorted(untracked):
        parts = [part.casefold() for part in path.parts]
        tokens = path.stem.casefold().replace("-", "_").replace(".", "_").split("_")
        if (set(parts) & {"personal", "private", "local", "secrets", "credentials", "fixtures",
                          "artifacts", "build", "dist", "venv", "__pycache__"}
                or any(part.startswith((".venv", ".env")) for part in parts)
                or set(tokens) & {"personal", "private", "local", "secret", "secrets",
                                  "credential", "credentials", "password", "token"}):
            excluded[path.as_posix()] = "Emplacement ou nom réservé aux données locales, sensibles ou générées."
        elif len(parts) < 2 or path.suffix.casefold() not in PROJECT_TYPES.get(parts[0], ()):
            pending.append(path.as_posix())
    if pending:
        raise ValueError("Fichiers non suivis à classer avant export : " + ", ".join(pending))
    included = tracked | {path for path in untracked if path.as_posix() not in excluded}
    for path in sorted(tracked):
        if not (root / path).exists() and not (root / path).is_symlink():
            excluded[path.as_posix()] = "Fichier suivi supprimé du répertoire de travail."
            included.remove(path)
    return included, excluded


def verify(destination, files):
    actual = {p.relative_to(destination).as_posix() for p in destination.rglob("*")
              if (p.is_file() or p.is_symlink()) and p != destination / MANIFEST}
    missing = (set(files) | REQUIRED) - actual
    extra = actual - set(files)
    if missing or extra:
        raise ValueError(f"Instantané incomplet ou inattendu. Absents : {sorted(missing)} ; en trop : {sorted(extra)}")
    if REQUIRED - set(files):
        raise ValueError(f"Scripts requis absents du manifeste : {sorted(REQUIRED - set(files))}")
    for name, digest in files.items():
        path = destination / name
        if path.resolve(strict=True) != path or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Copie modifiée ou non régulière : {name}")



def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def snapshot(root, destination):
    root = root.resolve(strict=True)
    destination = destination.resolve()
    if destination == root or destination.is_relative_to(root) or destination.exists():
        raise ValueError("Le dossier de validation doit être neuf et extérieur au dépôt.")
    if git(root, "branch", "--show-current").strip() != b"main":
        raise ValueError("L'export de validation doit partir de main.")
    head = git(root, "rev-parse", "HEAD").decode().strip()
    included, excluded = inventory(root)
    if FIXTURE not in included:
        raise ValueError("Fixture canonique absente de l'inventaire.")
    original = hashlib.sha256((root / FIXTURE).read_bytes()).hexdigest()
    canonical = git(root, "cat-file", "blob", f"{head}:{FIXTURE.as_posix()}")
    files = {}
    missing = REQUIRED - {path.as_posix() for path in included}
    if missing:
        raise ValueError(f"Fichiers requis absents du dépôt : {sorted(missing)}")
    destination.mkdir()
    for relative in sorted(included):
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Chemin d'export non autorisé : {relative}")
        source = root / relative
        if relative == FIXTURE:
            data = canonical
        else:
            if source.resolve(strict=True) != source or not source.is_file():
                raise ValueError(f"Source non régulière : {source}")
            data = source.read_bytes()
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        files[relative.as_posix()] = hashlib.sha256(data).hexdigest()
    # Check readback and detect changes to the development sources during export.
    for name, digest in files.items():
        reference = canonical if Path(name) == FIXTURE else (root / name).read_bytes()
        if hashlib.sha256(reference).hexdigest() != digest:
            raise ValueError(f"Source ou copie modifiée pendant l'export : {name}")
    verify(destination, files)
    if (inventory(root) != (included, excluded)
            or hashlib.sha256((root / FIXTURE).read_bytes()).hexdigest() != original
            or git(root, "rev-parse", "HEAD").decode().strip() != head):
        raise ValueError("Le dépôt de développement a changé pendant l'export.")
    report = {"head": head, "personal_fixture_sha256": original, "files": files,
              "excluded": excluded,
              "ignored_policy": "Règles Git : environnements, caches, artefacts et secrets locaux."}
    (destination / MANIFEST).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        destination = args.destination.resolve(strict=True)
        report = json.loads((destination / MANIFEST).read_text(encoding="utf-8"))
        verify(destination, report["files"])
    else:
        report = snapshot(ROOT, args.destination)
    for name, reason in report["excluded"].items():
        print(f"Exclu : {name} — {reason}")
    print(f"{len(report['files'])} fichiers vérifiés. Fixture personnelle SHA-256 : {report['personal_fixture_sha256']}")
    print(f"Fixture canonique SHA-256 : {report['files'][FIXTURE.as_posix()]}")
