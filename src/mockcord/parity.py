"""Auto-generated route inventory for the parity matrix.

The route table is the source of truth for what is implemented; the docs page
embeds the generated section between markers so it cannot rot. The section lists
the **implemented** routes from mockcord's own route table
(``tests/unit/test_parity.py`` enforces sync).

Regenerate with ``python -m mockcord.parity docs/parity-matrix.md``.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from .http import routes as _routes  # noqa: F401  — importing registers every route handler
from .http.router import _ROUTES

BEGIN_MARKER = "<!-- routes:begin (generated — do not edit by hand) -->"
END_MARKER = "<!-- routes:end -->"

_R = TypeVar("_R", bound=tuple[str, ...])

_METHOD_ORDER = {"GET": 0, "POST": 1, "PUT": 2, "PATCH": 3, "DELETE": 4}


# Friendly titles for the top-level resource each route lives under (its first path
# segment). Used to group the long flat route lists into per-area sections in the
# docs; an unmapped segment falls back to its own name, so a new resource still
# groups sensibly without a code change.
_AREA_TITLES = {
    "applications": "Applications",
    "auth": "Authentication",
    "channels": "Channels",
    "guilds": "Guilds",
    "interactions": "Interactions",
    "invites": "Invites",
    "oauth2": "OAuth2",
    "skus": "Monetization",
    "soundboard-default-sounds": "Soundboard",
    "stage-instances": "Stage instances",
    "sticker-packs": "Sticker packs",
    "stickers": "Stickers",
    "users": "Users",
    "webhooks": "Webhooks",
}


def _area(path: str) -> str:
    """The top-level resource a route path belongs to (its first segment)."""
    return path.strip("/").split("/", 1)[0]


def _area_title(area: str) -> str:
    return _AREA_TITLES.get(area, area.replace("-", " ").capitalize())


def _grouped_tables(
    rows: list[_R],
    *,
    area_of: Callable[[_R], str],
    admonition: str,
    header: str,
    row: Callable[[_R], str],
) -> list[str]:
    """Render ``rows`` as one collapsible table per resource area.

    Each area becomes an expanded-by-default Material admonition (so the content
    stays searchable and Ctrl-F-able, but a reader can collapse areas they don't
    care about), titled with the friendly area name and its route count. ``rows``
    are pre-sorted, so each group preserves that order.
    """
    groups: dict[str, list[_R]] = {}
    for item in rows:
        groups.setdefault(area_of(item), []).append(item)
    lines: list[str] = []
    for area in sorted(groups):
        members = groups[area]
        lines.append(f'???+ {admonition} "{_area_title(area)} · {len(members)} route(s)"')
        lines += ["", f"    {header}", "    | --- | --- |"]
        lines += [f"    {row(item)}" for item in members]
        lines.append("")
    return lines


def implemented_routes() -> list[tuple[str, str]]:
    """Every implemented (method, path template), sorted by path then method."""
    out = []
    for method, handlers in _ROUTES.items():
        for segments, _handler in handlers:
            out.append((method, "/" + "/".join(segments)))
    return sorted(out, key=lambda r: (r[1], _METHOD_ORDER.get(r[0], 9)))


def routes_section() -> str:
    """The generated markdown section listing every implemented route, by area."""
    routes = implemented_routes()
    lines = [
        BEGIN_MARKER,
        "",
        f"**{len(routes)} routes implemented**, grouped by resource below. Anything else fails "
        "loudly with `RouteNotImplemented`.",
        "",
    ]
    lines += _grouped_tables(
        routes,
        area_of=lambda r: _area(r[1]),
        admonition="success",
        header="| Method | Route |",
        row=lambda r: f"| `{r[0]}` | `{r[1]}` |",
    )
    lines.append(END_MARKER)
    return "\n".join(lines)


def _replace_section(text: str, begin: str, end: str, section: str) -> str:
    start = text.index(begin)
    stop = text.index(end) + len(end)
    return text[:start] + section + text[stop:]


def update_matrix(path: Path) -> bool:
    """Rewrite the generated section in ``path``; returns True if it changed."""
    text = path.read_text(encoding="utf-8")
    updated = _replace_section(text, BEGIN_MARKER, END_MARKER, routes_section())
    if updated != text:
        path.write_text(updated, encoding="utf-8")
        return True
    return False


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint, run as a subprocess
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/parity-matrix.md")
    changed = update_matrix(target)
    print(f"{target}: {'updated' if changed else 'already in sync'}")
