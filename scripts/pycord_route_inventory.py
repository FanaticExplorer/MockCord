"""Best-effort inventory of literal Pycord Route calls.

Run with a Python environment containing Pycord, for example
``.venv-pycord312/Scripts/python.exe scripts/pycord_route_inventory.py``. This AST scan
reports only calls whose verb and path are literal strings; delegated methods,
dynamic paths, and code outside the scanned modules are not counted.

``--check`` compares the live scan with the classified snapshot in
``docs/guides/pycord-route-inventory.md`` and exits nonzero on drift.
"""

from __future__ import annotations

import argparse
import ast
import re
from pathlib import Path

import discord

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = ROOT / "docs" / "guides" / "pycord-route-inventory.md"
SCANNED_SOURCES = (Path("http.py"), Path("webhook") / "async_.py")
_ROUTE_PATTERN = re.compile(r"`((?:GET|POST|PUT|PATCH|DELETE) /[^`]+)`")


def norm(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path if path.startswith("/") else "/" + path)


def literal_routes(path: Path) -> list[tuple[str, str, int]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    rows = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != "Route":
            continue
        if len(node.args) < 2 or not all(
            isinstance(arg, ast.Constant) and isinstance(arg.value, str) for arg in node.args[:2]
        ):
            continue
        rows.append((node.args[0].value, norm(node.args[1].value), node.lineno))
    return sorted(set(rows))


def collect_inventory(package: Path | None = None) -> tuple[int, list[tuple[str, str]]]:
    """Return the literal route count and unmatched ``(method, route)`` entries."""
    if package is None:
        if getattr(discord, "__title__", None) != "pycord":
            raise SystemExit("This inventory requires a Python environment with Pycord installed.")
        package = Path(discord.__file__).parent
    from mockcord.parity import implemented_routes

    implemented = {(verb, norm(route)) for verb, route in implemented_routes()}
    total = 0
    missing: list[tuple[str, str]] = []
    for relative in SCANNED_SOURCES:
        source = package / relative
        if not source.exists():
            continue
        rows = literal_routes(source)
        total += len(rows)
        missing.extend((verb, route) for verb, route, _line in rows if (verb, route) not in implemented)
    return total, missing


def documented_snapshot(text: str) -> tuple[int, int, set[tuple[str, str]]]:
    """Extract the recorded unmatched/scanned counts and classified route table."""
    match = re.search(
        r"\*\*(\d+) unmatched literal route entries\*\*.*?\((\d+) entries scanned\)",
        text,
        re.DOTALL,
    )
    if match is None:
        raise ValueError("inventory document does not state unmatched and scanned counts")
    unmatched, scanned = int(match.group(1)), int(match.group(2))
    table_routes: set[tuple[str, str]] = set()
    for line in text.splitlines():
        if not line.startswith("| `"):
            continue
        first_cell = line.split("|", 2)[1]
        for entry in _ROUTE_PATTERN.findall(first_cell):
            method, route = entry.split(" ", 1)
            table_routes.add((method, norm(route)))
    return unmatched, scanned, table_routes


def check_snapshot_text(text: str, *, total: int, missing: list[tuple[str, str]]) -> list[str]:
    """Report differences between the live scan and the documented snapshot."""
    try:
        documented_unmatched, documented_total, documented_routes = documented_snapshot(text)
    except ValueError as error:
        return [str(error)]
    live_routes = set(missing)
    problems = []
    if documented_total != total:
        problems.append(f"documented scanned count {documented_total} != live {total}")
    if documented_unmatched != len(missing):
        problems.append(f"documented unmatched count {documented_unmatched} != live {len(missing)}")
    undocumented = sorted(live_routes - documented_routes)
    stale = sorted(documented_routes - live_routes)
    if undocumented:
        problems.append(f"unmatched routes missing from the documented table: {undocumented}")
    if stale:
        problems.append(f"documented routes no longer unmatched: {stale}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the documented snapshot drifts")
    args = parser.parse_args()
    if getattr(discord, "__title__", None) != "pycord":
        raise SystemExit("This inventory requires a Python environment with Pycord installed.")
    package = Path(discord.__file__).parent
    from mockcord.parity import implemented_routes

    implemented = {(verb, norm(route)) for verb, route in implemented_routes()}
    print(f"Pycord {discord.__version__}; source {package}")
    print("Best-effort literal Route calls; dynamic/delegated routes and other modules may be absent.\n")
    total = missing_count = 0
    missing_routes: list[tuple[str, str]] = []
    for relative in SCANNED_SOURCES:
        source = package / relative
        if not source.exists():
            continue
        rows = literal_routes(source)
        print(f"{relative.as_posix()}: {len(rows)} literal routes")
        for verb, route, line in rows:
            status = "covered" if (verb, route) in implemented else "GAP"
            if status == "GAP":
                missing_count += 1
                missing_routes.append((verb, route))
            total += 1
            print(f"  {status:7} {verb:6} {route} (line {line})")
    print(f"\n{missing_count}/{total} scanned literal routes do not match MockCord's route table.")
    if args.check:
        problems = check_snapshot_text(
            DOCUMENT.read_text(encoding="utf-8"), total=total, missing=missing_routes
        )
        if problems:
            for problem in problems:
                print(f"DRIFT: {problem}")
            return 1
        print(f"Inventory snapshot matches {DOCUMENT.relative_to(ROOT).as_posix()}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
