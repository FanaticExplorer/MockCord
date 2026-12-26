"""Check that built distributions contain the release package and metadata."""

from __future__ import annotations

import sys
import tarfile
import tomllib
import zipfile
from email.parser import Parser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WHEEL_REQUIRED = {
    "mockcord/__init__.py",
    "mockcord/py.typed",
    "mockcord/pytest_plugin.py",
    "mockcord/_sdk_internals.py",
    "mockcord/env.py",
    "mockcord/builders.py",
    "mockcord/actors.py",
    "mockcord/backend/__init__.py",
    "mockcord/http/__init__.py",
}
SDIST_REQUIRED = {
    "pyproject.toml",
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "src/mockcord/__init__.py",
    "src/mockcord/py.typed",
    "src/mockcord/pytest_plugin.py",
    "src/mockcord/_sdk_internals.py",
}


def members(path: Path) -> set[str]:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            return {name for name in archive.namelist() if not name.endswith("/")}
    if path.name.endswith((".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst")):
        with tarfile.open(path, "r:*") as archive:
            return {name.split("/", 1)[1] for name in archive.getnames() if "/" in name}
    raise SystemExit(f"unsupported distribution: {path}")


def metadata(path: Path) -> dict[str, str]:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
            if len(names) != 1:
                raise SystemExit(f"{path}: expected one wheel METADATA file, found {names}")
            raw = archive.read(names[0]).decode("utf-8")
    else:
        with tarfile.open(path, "r:*") as archive:
            names = [member for member in archive.getmembers() if member.name.endswith("/PKG-INFO")]
            if len(names) != 1:
                raise SystemExit(f"{path}: expected one sdist PKG-INFO file, found {len(names)}")
            extracted = archive.extractfile(names[0])
            if extracted is None:
                raise SystemExit(f"{path}: PKG-INFO could not be read")
            raw = extracted.read().decode("utf-8")
    return Parser().parsestr(raw)


def check(path: Path, expected_version: str) -> None:
    wheel = path.suffix == ".whl"
    names = members(path)
    internal = {
        name
        for name in names
        if name.startswith(("docs/plans/", "docs/reviews/", ".cache/", ".benchmarks/"))
        or name == "scripts/discord-calibration-handoff.md"
    }
    if internal:
        raise SystemExit(f"{path}: non-release material packaged: {sorted(internal)}")
    required = WHEEL_REQUIRED if wheel else SDIST_REQUIRED
    missing = {
        name
        for name in required
        if not any(member == name or member.endswith(f"/{name}") for member in names)
    }
    if wheel:
        if not any(name.endswith(".dist-info/licenses/LICENSE") for name in names):
            missing.add("project LICENSE")
        if not any(name.endswith(".dist-info/licenses/THIRD_PARTY_NOTICES.md") for name in names):
            missing.add("third-party notices")
    elif "LICENSE" not in names:
        missing.add("project LICENSE")
    if missing:
        description = "wheel files" if wheel else "sdist files"
        raise SystemExit(f"{path}: missing packaged {description}: {sorted(missing)}")
    parsed = metadata(path)
    if parsed.get("Name") != "mockcord-pycord":
        raise SystemExit(f"{path}: metadata name {parsed.get('Name')!r} != 'mockcord-pycord'")
    if parsed.get("Version") != expected_version:
        raise SystemExit(f"{path}: metadata version {parsed.get('Version')!r} != {expected_version!r}")
    print(f"{path}: release files and metadata present")


def main() -> int:
    directory = Path(sys.argv[1] if len(sys.argv) > 1 else "dist")
    expected_version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    wheels = sorted(directory.glob("*.whl"))
    sdists = sorted(directory.glob("*.tar.*"))
    if not wheels or not sdists:
        raise SystemExit(f"expected at least one wheel and one sdist under {directory}")
    for artifact in (*wheels, *sdists):
        check(artifact, expected_version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
