import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _inventory_module():
    path = ROOT / "scripts" / "pycord_route_inventory.py"
    spec = importlib.util.spec_from_file_location("pycord_route_inventory", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_documented_pycord_route_inventory_matches_live_scan():
    inventory = _inventory_module()
    total, missing = inventory.collect_inventory()
    text = inventory.DOCUMENT.read_text(encoding="utf-8")
    assert inventory.check_snapshot_text(text, total=total, missing=missing) == []


def test_pycord_route_inventory_drift_check_detects_count_and_route_changes():
    inventory = _inventory_module()
    total, missing = inventory.collect_inventory()
    text = inventory.DOCUMENT.read_text(encoding="utf-8")
    assert missing

    changed_count = text.replace(
        f"**{len(missing)} unmatched literal route entries**",
        f"**{len(missing) + 1} unmatched literal route entries**",
        1,
    )
    assert inventory.check_snapshot_text(changed_count, total=total, missing=missing)

    stale_route = text.replace(
        "| --- | --- | --- |\n",
        "| --- | --- | --- |\n| `GET /not-a-real-route` | Stale | stale |\n",
        1,
    )
    problems = inventory.check_snapshot_text(stale_route, total=total, missing=missing)
    assert any("no longer unmatched" in problem for problem in problems)


def test_pycord_route_inventory_drift_check_rejects_missing_snapshot_metadata():
    inventory = _inventory_module()
    total, missing = inventory.collect_inventory()
    problems = inventory.check_snapshot_text("no counts or table here", total=total, missing=missing)
    assert problems == ["inventory document does not state unmatched and scanned counts"]
