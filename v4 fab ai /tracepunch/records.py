"""Purchase scans and the field check against them.

A scan writes an issue. A camera sighting is verified only when an
open issue exists for the same plot and the same activity.
"""

import csv
import json
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
FARM_PATH = HERE / "farm.json"
PRODUCTS = HERE / "products.csv"
ISSUES = EVIDENCE / "issues.csv"

ACTIVITIES = {
    "fertiliser": "fertiliser_bag",
    "fertilizer": "fertiliser_bag",
    "bag": "fertiliser_bag",
    "fertiliser_bag": "fertiliser_bag",
    "pesticide": "pesticide_container",
    "bottle": "pesticide_container",
    "pesticide_container": "pesticide_container",
    "sprayer": "sprayer",
    "spray": "sprayer",
    "cup": "sprayer",
}


def farm():
    return json.loads(FARM_PATH.read_text())


def activity_name(word):
    key = word.strip().lower()
    if key not in ACTIVITIES:
        known = "fertiliser_bag, pesticide_container, sprayer"
        raise SystemExit(f"unknown activity {word!r}. Use one of: {known}")
    return ACTIVITIES[key]


def _rows(path):
    if not path.exists():
        return []
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def _write(path, fieldnames, rows):
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def product_for(barcode):
    for row in _rows(PRODUCTS):
        if row["barcode"] == barcode:
            return row
    return None


def remember_product(barcode, activity):
    rows = _rows(PRODUCTS)
    for row in rows:
        if row["barcode"] == barcode:
            return row
    row = {"barcode": barcode, "product_name": barcode, "activity": activity}
    rows.append(row)
    _write(PRODUCTS, ["barcode", "product_name", "activity"], rows)
    return row


def issue_purchase(barcode, activity):
    """File one purchased product. A repeat scan keeps the open issue."""
    profile = farm()
    product = remember_product(barcode, activity)
    rows = _rows(ISSUES)
    for row in rows:
        if row["barcode"] == barcode and row["status"] == "issued" and row["plot_id"] == profile["plot_id"]:
            return row, False
    row = {
        "time": datetime.now().strftime("%Y%m%d_%H%M%S"),
        "farm_id": profile["farm_id"],
        "plot_id": profile["plot_id"],
        "barcode": barcode,
        "product_name": product["product_name"],
        "activity": product["activity"],
        "status": "issued",
        "sighted": "",
    }
    rows.append(row)
    _write(
        ISSUES,
        ["time", "farm_id", "plot_id", "barcode", "product_name", "activity", "status", "sighted"],
        rows,
    )
    return row, True


def has_open_issue(activity):
    profile = farm()
    for row in _rows(ISSUES):
        if row["status"] == "issued" and row["activity"] == activity and row["plot_id"] == profile["plot_id"]:
            return True
    return False


def consume_issue(activity):
    """Attach the oldest open purchase to a field sighting."""
    profile = farm()
    rows = _rows(ISSUES)
    chosen = None
    for row in rows:
        if row["status"] == "issued" and row["activity"] == activity and row["plot_id"] == profile["plot_id"]:
            chosen = row
            break
    if chosen is None:
        return None
    chosen["status"] = "sighted"
    chosen["sighted"] = datetime.now().strftime("%Y%m%d_%H%M%S")
    _write(
        ISSUES,
        ["time", "farm_id", "plot_id", "barcode", "product_name", "activity", "status", "sighted"],
        rows,
    )
    return chosen
