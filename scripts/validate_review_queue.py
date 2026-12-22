#!/usr/bin/env python3
"""Check internal consistency of the versioned publication review queue."""

import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse


ROOT = Path(__file__).resolve().parents[1]
QUEUE_DIR = ROOT / "queue"
STATUSES = {"queued", "in_review", "audited", "excluded"}
UNIT_KINDS = {
    "biographical_essay", "complete_siman", "complete_teshuvah", "correction", "editorial",
    "editorial_notices", "eulogy", "historical_essay", "research_essay", "response",
    "self_contained_chapter", "standalone_essay", "textual_study", "whole_work",
}
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
UNIT_ID_PATTERN = ID_PATTERN


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def localized(value: object) -> bool:
    return isinstance(value, dict) and all(
        isinstance(value.get(lang), str) and value[lang].strip() for lang in ("en", "he")
    )


def check_file(path: Path) -> tuple[int, int]:
    data = json.loads(path.read_text(encoding="utf-8"))
    require(data.get("schema_version") == 1, f"{path.name}: unsupported schema version")
    require(bool(ID_PATTERN.fullmatch(data.get("id", ""))), f"{path.name}: invalid inventory id")

    publication = data.get("publication", {})
    contents_url = publication.get("contents_url", "")
    require(contents_url.startswith("https://"), f"{path.name}: contents URL must use HTTPS")
    require(publication.get("inventory_complete") is True, f"{path.name}: inventory is not marked complete")
    for field in ("publisher", "issue_date_label", "inventory_basis"):
        require(localized(publication.get(field)), f"{path.name}: {field} needs English and Hebrew text")
    require(localized(data.get("queue_notice")), f"{path.name}: queue notice needs English and Hebrew text")

    units = data.get("units")
    require(isinstance(units, list) and units, f"{path.name}: units must be a non-empty list")
    unit_ids: set[str] = set()
    units_by_id: dict[str, dict] = {}
    for unit in units:
        unit_id = str(unit.get("id", ""))
        require(UNIT_ID_PATTERN.fullmatch(unit_id) and unit_id not in unit_ids, f"{path.name}: duplicate or invalid unit id {unit_id!r}")
        unit_ids.add(unit_id)
        units_by_id[unit_id] = unit
        require(unit.get("status") in STATUSES, f"{path.name}: invalid status for unit {unit_id}")
        require(isinstance(unit.get("kind"), str) and unit["kind"] in UNIT_KINDS,
                f"{path.name}: invalid work-unit kind for unit {unit_id}")
        audit_id = unit.get("audit_id")
        if unit["status"] == "audited":
            require(bool(ID_PATTERN.fullmatch(str(audit_id or ""))), f"{path.name}: audited unit {unit_id} needs an audit id")
        else:
            require(audit_id is None, f"{path.name}: non-audited unit {unit_id} must not claim an audit id")
        title = unit.get("title", {})
        require(all(isinstance(title.get(lang), str) and title[lang].strip() for lang in ("en", "he")),
                f"{path.name}: unit {unit_id} needs English and Hebrew titles")
        source_url = unit.get("source_url", "")
        require(source_url.startswith("https://"), f"{path.name}: unit {unit_id} source URL must use HTTPS")
        query_id = parse_qs(urlparse(source_url).query).get("id", [None])[0]
        source_id = str(unit.get("source_id", unit_id))
        require(bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", source_id)),
                f"{path.name}: unit {unit_id} has an invalid stable source id")
        if query_id is not None or source_id.isdigit():
            require(query_id == source_id, f"{path.name}: unit {unit_id} does not match its publisher URL")
        parent_id = unit.get("parent_id")
        require(parent_id is None or (isinstance(parent_id, str) and UNIT_ID_PATTERN.fullmatch(parent_id)),
                f"{path.name}: unit {unit_id} has an invalid parent id")
        require(localized(unit.get("reason")), f"{path.name}: unit {unit_id} needs English and Hebrew scope reasons")
        if unit["status"] in {"queued", "audited"}:
            authors = unit.get("authors", [])
            require(bool(unit.get("author") or authors), f"{path.name}: {unit['status']} unit {unit_id} has no named author")

    for unit in units:
        parent_id = unit.get("parent_id")
        if parent_id is not None:
            require(parent_id in unit_ids, f"{path.name}: unit {unit['id']} references a missing parent")
            require(parent_id != str(unit["id"]), f"{path.name}: unit {unit['id']} cannot parent itself")
            parent = units_by_id[parent_id]
            child_source_id = str(unit.get("source_id", unit["id"]))
            parent_source_id = str(parent.get("source_id", parent["id"]))
            require(child_source_id == parent_source_id,
                    f"{path.name}: split unit {unit['id']} must share its parent publisher source ID")

    if len({unit.get("audit_id") for unit in units if unit.get("audit_id")}) != sum(
        unit.get("audit_id") is not None for unit in units
    ):
        raise ValueError(f"{path.name}: one audit id cannot publish multiple queue units")

    false_positives = data.get("scan_false_positives", [])
    for item in false_positives:
        require(item.get("url", "").startswith("https://"), f"{path.name}: false-positive URL must use HTTPS")
        require(item.get("id") == parse_qs(urlparse(item["url"]).query).get("id", [None])[0],
                f"{path.name}: false-positive id does not match its publisher URL")
        require(bool(item.get("reason", "").strip()), f"{path.name}: false-positive reason is missing")
    return len(units), len(false_positives)


def main() -> int:
    paths = sorted(QUEUE_DIR.glob("*.json"))
    if not paths:
        print("no review queue manifests found", file=sys.stderr)
        return 1
    try:
        totals = [check_file(path) for path in paths]
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as error:
        print(f"review queue validation failed: {error}", file=sys.stderr)
        return 1
    unit_count = sum(units for units, _ in totals)
    false_positive_count = sum(false_positives for _, false_positives in totals)
    print(f"validated {len(paths)} review queue(s), {unit_count} units, {false_positive_count} scan false positive(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
