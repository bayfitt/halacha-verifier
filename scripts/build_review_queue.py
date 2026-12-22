#!/usr/bin/env python3
"""Build the Site's bilingual, metadata-only review queue from checked inventories."""

import argparse
from datetime import date
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parents[1]
QUEUE_DIR = ROOT / "queue"
OUTPUT = ROOT / "sites" / "human-slop-audit" / "dist" / "review-queue.json"

ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
SOURCE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
STATUSES = {"queued", "in_review", "audited", "excluded"}
UNIT_KINDS = {
    "biographical_essay", "complete_siman", "complete_teshuvah", "correction", "editorial",
    "editorial_notices", "eulogy", "historical_essay", "research_essay", "response",
    "self_contained_chapter", "standalone_essay", "textual_study", "whole_work",
}
COMPLETE_WORK_KINDS = {
    "complete_siman", "complete_teshuvah", "self_contained_chapter", "standalone_essay", "whole_work",
}
CONTRIBUTOR_ROLES = {
    "author", "publisher", "editor", "translator", "commentator",
    "source_text_author", "source_text_provider", "unknown",
}
ENTITY_KINDS = {"human", "institution", "system", "unknown"}
EVIDENCE_STATES = {"publisher_page_checked", "feed_observed", "unverified"}
BOUNDARY_KINDS = {
    "publisher_contents_entry", "page_range", "section_heading", "reply_letter",
    "whole_document", "editorial_boundary", "other",
}
PUBLICATION_FIELDS = (
    "title", "publisher", "issue_date_label", "gregorian_publication_date",
    "contents_url", "inventory_basis", "inventory_complete",
)
UNIT_FIELDS = (
    "id", "source_id", "parent_id", "kind", "title", "contributors",
    "boundary", "source_url", "status", "reason", "audit_id",
)
INVENTORY_FIELD_SET = {
    "schema_version", "id", "publication", "queue_notice", "units", "scan_false_positives",
}
PUBLICATION_FIELD_SET = set(PUBLICATION_FIELDS)
UNIT_FIELD_SET = set(UNIT_FIELDS)
CONTRIBUTOR_FIELD_SET = {
    "name", "role", "entity_kind", "evidence_url", "byline_evidence", "state",
}
BOUNDARY_FIELD_SET = {"kind", "description", "evidence_url", "state"}
FALSE_POSITIVE_FIELD_SET = {"id", "title", "url", "reason"}


def require(condition: bool, path: Path, message: str) -> None:
    if not condition:
        raise ValueError(f"{path.name}: {message}")


def is_localized(value: object) -> bool:
    return isinstance(value, dict) and set(value) == {"en", "he"} and all(
        isinstance(value.get(language), str) and value[language].strip()
        for language in ("en", "he")
    )


def is_https_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = urlsplit(value)
        _ = parsed.port
        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False


def is_iso_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def require_allowed_keys(value: dict, allowed: set[str], path: Path, label: str) -> None:
    extra = sorted(set(value) - allowed)
    require(not extra, path, f"{label} has unsupported field(s): {', '.join(extra)}")


def localized_value(value: dict) -> dict:
    """Return localized fields in a stable public EN/HE order."""
    return {"en": value["en"], "he": value["he"]}


def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


def read_inventory(path: Path) -> dict:
    try:
        inventory = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError(f"{path.name}: cannot read inventory: {error}") from error

    require(isinstance(inventory, dict), path, "inventory root must be an object")
    require_allowed_keys(inventory, INVENTORY_FIELD_SET, path, "inventory")
    require(type(inventory.get("schema_version")) is int and inventory["schema_version"] == 2,
            path, "unsupported inventory schema version")
    require(isinstance(inventory.get("id"), str) and ID_PATTERN.fullmatch(inventory["id"]),
            path, "invalid inventory id")
    publication = inventory.get("publication")
    require(isinstance(publication, dict), path, "publication must be an object")
    require_allowed_keys(publication, PUBLICATION_FIELD_SET, path, "publication")
    for field in ("title", "publisher", "issue_date_label", "inventory_basis"):
        require(is_localized(publication.get(field)), path,
                f"publication {field} needs English and Hebrew text")
    require("gregorian_publication_date" in publication
            and (publication.get("gregorian_publication_date") is None
                 or is_iso_date(publication.get("gregorian_publication_date"))),
            path, "Gregorian publication date must be an ISO date or null")
    require(is_https_url(publication.get("contents_url")),
            path, "contents URL must use HTTPS")
    require(publication.get("inventory_complete") is True, path,
            "publication inventory must be marked complete")
    require(is_localized(inventory.get("queue_notice")), path,
            "queue notice needs English and Hebrew text")

    units = inventory.get("units")
    require(isinstance(units, list) and bool(units), path,
            "units must be a non-empty list")
    unit_ids: set[str] = set()
    units_by_id: dict[str, dict] = {}
    for index, unit in enumerate(units):
        label = f"unit at index {index}"
        require(isinstance(unit, dict), path, f"{label} must be an object")
        require_allowed_keys(unit, UNIT_FIELD_SET, path, label)
        unit_id = unit.get("id")
        require(isinstance(unit_id, str) and ID_PATTERN.fullmatch(unit_id), path,
                f"{label} has an invalid id")
        require(unit_id not in unit_ids, path, f"duplicate unit id {unit_id!r}")
        unit_ids.add(unit_id)
        units_by_id[unit_id] = unit
        require(isinstance(unit.get("kind"), str) and unit["kind"] in UNIT_KINDS, path,
                f"unit {unit_id} has an unsupported work-unit kind")
        require(isinstance(unit.get("status"), str) and unit["status"] in STATUSES, path,
                f"unit {unit_id} has an unsupported status")
        require(is_localized(unit.get("title")), path,
                f"unit {unit_id} needs English and Hebrew titles")
        require(is_https_url(unit.get("source_url")),
                path, f"unit {unit_id} source URL must use HTTPS")
        source_id = unit.get("source_id")
        require("source_id" not in unit or (isinstance(source_id, str)
                                             and SOURCE_ID_PATTERN.fullmatch(source_id)),
                path, f"unit {unit_id} has an invalid source id")
        if unit["kind"] in COMPLETE_WORK_KINDS:
            require(isinstance(source_id, str), path,
                    f"complete work unit {unit_id} needs a stable source id")
        query_id = parse_qs(urlsplit(unit["source_url"]).query).get("id", [None])[0]
        if isinstance(source_id, str) and (query_id is not None or source_id.isdigit()):
            require(query_id == source_id, path,
                    f"unit {unit_id} does not match its publisher URL")
        parent_id = unit.get("parent_id")
        require("parent_id" not in unit or (isinstance(parent_id, str)
                                             and ID_PATTERN.fullmatch(parent_id)),
                path, f"unit {unit_id} has an invalid parent id")
        require(is_localized(unit.get("reason")), path,
                f"unit {unit_id} needs English and Hebrew scope reasons")
        require("author" not in unit and "authors" not in unit, path,
                f"unit {unit_id} must use typed contributors instead of untyped author fields")
        contributors = unit.get("contributors")
        require(isinstance(contributors, list), path,
                f"unit {unit_id} needs a typed contributors list")
        eligible_author = False
        for index, contributor in enumerate(contributors):
            require(isinstance(contributor, dict), path,
                    f"unit {unit_id} contributor at index {index} must be an object")
            require_allowed_keys(contributor, CONTRIBUTOR_FIELD_SET, path,
                                 f"unit {unit_id} contributor at index {index}")
            require(isinstance(contributor.get("name"), str) and contributor["name"].strip(), path,
                    f"unit {unit_id} contributor at index {index} has an invalid name")
            require(contributor.get("role") in CONTRIBUTOR_ROLES, path,
                    f"unit {unit_id} contributor at index {index} has an unsupported role")
            require(contributor.get("entity_kind") in ENTITY_KINDS, path,
                    f"unit {unit_id} contributor at index {index} has an unsupported entity kind")
            require(contributor.get("state") in EVIDENCE_STATES, path,
                    f"unit {unit_id} contributor at index {index} has an unsupported evidence state")
            require(is_https_url(contributor.get("evidence_url")), path,
                    f"unit {unit_id} contributor at index {index} needs an HTTPS evidence URL")
            require(isinstance(contributor.get("byline_evidence"), str)
                    and contributor["byline_evidence"].strip(), path,
                    f"unit {unit_id} contributor at index {index} needs byline evidence")
            if (
                contributor["role"] == "author"
                and contributor["entity_kind"] in {"human", "institution"}
                and contributor["state"] == "publisher_page_checked"
            ):
                eligible_author = True
            if contributor["state"] == "feed_observed":
                require(unit["status"] == "in_review", path,
                        f"feed-observed contributor on unit {unit_id} must remain in review")
        if unit["status"] in {"queued", "audited"}:
            require(eligible_author, path,
                    f"{unit['status']} unit {unit_id} needs a publisher-page-checked human or institutional author")

        boundary = unit.get("boundary")
        if "boundary" in unit:
            require(isinstance(boundary, dict), path,
                    f"unit {unit_id} boundary must be an object")
            require_allowed_keys(boundary, BOUNDARY_FIELD_SET, path, f"unit {unit_id} boundary")
            require(boundary.get("kind") in BOUNDARY_KINDS, path,
                    f"unit {unit_id} has an unsupported boundary kind")
            require(is_localized(boundary.get("description")), path,
                    f"unit {unit_id} boundary needs English and Hebrew descriptions")
            require(is_https_url(boundary.get("evidence_url")), path,
                    f"unit {unit_id} boundary needs an HTTPS evidence URL")
            require(boundary.get("state") in EVIDENCE_STATES, path,
                    f"unit {unit_id} has an unsupported boundary evidence state")
        if unit["kind"] in COMPLETE_WORK_KINDS:
            require(isinstance(boundary, dict), path,
                    f"complete work unit {unit_id} needs a source boundary record")
            require(boundary.get("state") == "publisher_page_checked", path,
                    f"complete work unit {unit_id} needs a checked source boundary")
        if unit.get("status") == "audited":
            require(isinstance(unit.get("audit_id"), str)
                    and ID_PATTERN.fullmatch(unit["audit_id"]), path,
                    f"audited unit {unit_id} needs a valid audit id")
        else:
            require("audit_id" not in unit, path,
                    f"non-audited unit {unit_id} must not claim an audit id")

    for unit in units:
        parent_id = unit.get("parent_id")
        if parent_id is None:
            continue
        unit_id = unit["id"]
        require(parent_id in units_by_id, path,
                f"unit {unit_id} references a missing parent")
        require(parent_id != unit_id, path,
                f"unit {unit_id} cannot parent itself")
        parent = units_by_id[parent_id]
        # Parent links group separate coverage units from one publication.
        # Their shared identity must be explicit; falling back to either unit
        # ID would let a single missing source_id appear to match by accident.
        source_id = unit.get("source_id")
        parent_source_id = parent.get("source_id")
        require(source_id is not None and parent_source_id is not None, path,
                f"split unit {unit_id} and its parent need explicit source ids")
        require(source_id == parent_source_id, path,
                f"split unit {unit_id} must share its parent source id")

    # Parent links describe split publication units and must form a forest.
    # Sorting keeps the first reported cycle stable across hash seeds.
    complete: set[str] = set()
    for start_id in sorted(units_by_id):
        path_ids: list[str] = []
        positions: dict[str, int] = {}
        current_id: str | None = start_id
        while current_id is not None and current_id not in complete:
            if current_id in positions:
                cycle = path_ids[positions[current_id]:] + [current_id]
                raise ValueError(f"{path.name}: parent cycle: {' -> '.join(cycle)}")
            positions[current_id] = len(path_ids)
            path_ids.append(current_id)
            current_id = units_by_id[current_id].get("parent_id")
        complete.update(path_ids)

    false_positives = inventory.get("scan_false_positives", [])
    require(isinstance(false_positives, list), path, "scan_false_positives must be a list")
    for item in false_positives:
        require(isinstance(item, dict), path, "every scan false positive must be an object")
        require_allowed_keys(item, FALSE_POSITIVE_FIELD_SET, path, "scan false positive")
        source_id = item.get("id")
        source_url = item.get("url")
        require(isinstance(source_id, str) and bool(source_id.strip()), path,
                "scan false positive needs a stable id")
        require(is_https_url(source_url), path,
                "scan false-positive URL must be an HTTPS URL with a host")
        require(source_id == parse_qs(urlsplit(source_url).query).get("id", [None])[0], path,
                "scan false-positive id does not match its publisher URL")
        require("title" not in item or (isinstance(item["title"], str) and bool(item["title"].strip())),
                path, "scan false-positive title is invalid")
        require(isinstance(item.get("reason"), str) and bool(item["reason"].strip()), path,
                "scan false-positive reason is missing")

    return inventory


def build_queue() -> dict:
    paths = sorted(QUEUE_DIR.glob("*.json"), key=lambda path: path.name)
    if not paths:
        raise ValueError(f"no review queue inventories found in {QUEUE_DIR}")

    issues = []
    inventory_ids: set[str] = set()
    for path in paths:
        inventory = read_inventory(path)
        inventory_id = inventory["id"]
        require(inventory_id not in inventory_ids, path,
                f"duplicate inventory id {inventory_id!r}")
        inventory_ids.add(inventory_id)
        publication = inventory["publication"]
        issues.append(
            {
                "id": inventory_id,
                "title": localized_value(publication["title"]),
                "publisher": localized_value(publication["publisher"]),
                "issue_date_label": localized_value(publication["issue_date_label"]),
                "gregorian_publication_date": publication["gregorian_publication_date"],
                "contents_url": publication["contents_url"],
                "inventory_basis": localized_value(publication["inventory_basis"]),
                "inventory_complete": publication["inventory_complete"],
                "queue_notice": localized_value(inventory["queue_notice"]),
                "units": [public_unit(unit) for unit in inventory["units"]],
            }
        )
    return {"schema_version": 2, "issues": issues}


def public_unit(unit: dict) -> dict:
    result = {}
    for key in UNIT_FIELDS:
        if key not in unit:
            continue
        value = unit[key]
        if key in {"title", "reason"}:
            result[key] = localized_value(value)
        elif key == "boundary":
            result[key] = {
                "kind": value["kind"],
                "description": localized_value(value["description"]),
                "evidence_url": value["evidence_url"],
                "state": value["state"],
            }
        elif key == "contributors":
            result[key] = [
                {
                    "name": contributor["name"],
                    "role": contributor["role"],
                    "entity_kind": contributor["entity_kind"],
                    "evidence_url": contributor["evidence_url"],
                    "byline_evidence": contributor["byline_evidence"],
                    "state": contributor["state"],
                }
                for contributor in value
            ]
        else:
            result[key] = value
    return result


def render() -> str:
    return json.dumps(build_queue(), ensure_ascii=False, indent=2) + "\n"


def write_atomic(path: Path, contents: str) -> None:
    """Replace a generated file atomically, retaining the old file on write failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(contents)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, path)
    except OSError:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed Site file is stale")
    args = parser.parse_args()
    try:
        expected = render()
        if args.check:
            if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != expected:
                parser.exit(1, f"{OUTPUT.relative_to(ROOT)} is stale; run python3 scripts/build_review_queue.py\n")
            print(f"review queue Site data is current: {OUTPUT.relative_to(ROOT)}")
            return 0
        write_atomic(OUTPUT, expected)
    except (OSError, UnicodeError, ValueError) as error:
        parser.exit(1, f"review queue build failed: {error}\n")
    print(f"wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
