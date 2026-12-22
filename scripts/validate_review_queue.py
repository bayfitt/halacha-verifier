#!/usr/bin/env python3
"""Check internal consistency of the versioned publication review queue."""

import json
import re
import stat
import sys
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parents[1]
QUEUE_DIR = ROOT / "queue"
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
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
UNIT_ID_PATTERN = ID_PATTERN
INVENTORY_FIELDS = {
    "schema_version", "id", "publication", "queue_notice", "units", "scan_false_positives",
}
PUBLICATION_FIELDS = {
    "title", "publisher", "issue_date_label", "gregorian_publication_date",
    "contents_url", "inventory_basis", "inventory_complete",
}
UNIT_FIELDS = {
    "id", "source_id", "parent_id", "kind", "title", "contributors", "boundary",
    "source_url", "status", "reason", "audit_id",
}
CONTRIBUTOR_FIELDS = {
    "name", "role", "entity_kind", "evidence_url", "byline_evidence", "state",
}
BOUNDARY_FIELDS = {"kind", "description", "evidence_url", "state"}
FALSE_POSITIVE_FIELDS = {"id", "title", "url", "reason"}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def localized(value: object) -> bool:
    return isinstance(value, dict) and set(value) == {"en", "he"} and all(
        isinstance(value.get(lang), str) and value[lang].strip() for lang in ("en", "he")
    )


def iso_date(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def allowed_keys(value: dict, fields: set[str], filename: str, label: str) -> None:
    extra = sorted(set(value) - fields)
    require(not extra, f"{filename}: {label} has unsupported field(s): {', '.join(extra)}")


def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


def https_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = urlsplit(value)
        # Reading ``port`` also rejects malformed non-numeric ports. Public
        # source links must have a host and must not embed credentials.
        _ = parsed.port
        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
        )
    except ValueError:
        return False


def queue_file(
    path: Path,
    *,
    queue_dir: Path | None = None,
    root: Path | None = None,
) -> Path:
    """Resolve one regular manifest below queue_dir and root.

    The repository paths remain the defaults for the command-line validator.
    Explicit paths let tests validate isolated temporary queues without
    weakening the default boundary or patching module globals.
    """
    root_path = Path(ROOT if root is None else root).resolve(strict=True)
    configured_queue_dir = Path(QUEUE_DIR if queue_dir is None else queue_dir)
    if configured_queue_dir.is_symlink():
        raise ValueError("queue directory must not be a symlink")
    resolved_queue_dir = configured_queue_dir.resolve(strict=True)
    if not resolved_queue_dir.is_relative_to(root_path):
        raise ValueError("queue directory escapes the repository")
    if path.is_symlink():
        raise ValueError(f"{path.name}: manifest must not be a symlink")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(resolved_queue_dir):
        raise ValueError(f"{path.name}: manifest path escapes the queue directory")
    if not stat.S_ISREG(resolved.stat().st_mode):
        raise ValueError(f"{path.name}: manifest is not a regular file")
    return resolved


def check_file(
    path: Path,
    *,
    queue_dir: Path | None = None,
    root: Path | None = None,
) -> tuple[int, int]:
    path = queue_file(path, queue_dir=queue_dir, root=root)
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys)
    require(isinstance(data, dict), f"{path.name}: inventory must be a JSON object")
    allowed_keys(data, INVENTORY_FIELDS, path.name, "inventory")
    require(type(data.get("schema_version")) is int and data["schema_version"] == 2,
            f"{path.name}: unsupported schema version")
    inventory_id = data.get("id")
    require(isinstance(inventory_id, str) and bool(ID_PATTERN.fullmatch(inventory_id)),
            f"{path.name}: invalid inventory id")

    publication = data.get("publication", {})
    require(isinstance(publication, dict), f"{path.name}: publication must be an object")
    allowed_keys(publication, PUBLICATION_FIELDS, path.name, "publication")
    require(localized(publication.get("title")), f"{path.name}: title needs English and Hebrew text")
    contents_url = publication.get("contents_url", "")
    require(https_url(contents_url), f"{path.name}: contents URL must be an HTTPS URL with a host")
    require(publication.get("inventory_complete") is True, f"{path.name}: inventory is not marked complete")
    published_date = publication.get("gregorian_publication_date")
    require("gregorian_publication_date" in publication
            and (published_date is None or iso_date(published_date)),
            f"{path.name}: Gregorian publication date must be an ISO date or null")
    for field in ("publisher", "issue_date_label", "inventory_basis"):
        require(localized(publication.get(field)), f"{path.name}: {field} needs English and Hebrew text")
    require(localized(data.get("queue_notice")), f"{path.name}: queue notice needs English and Hebrew text")

    units = data.get("units")
    require(isinstance(units, list) and units, f"{path.name}: units must be a non-empty list")
    unit_ids: set[str] = set()
    units_by_id: dict[str, dict] = {}
    for unit in units:
        require(isinstance(unit, dict), f"{path.name}: every unit must be an object")
        allowed_keys(unit, UNIT_FIELDS, path.name, "unit")
        raw_unit_id = unit.get("id")
        require(isinstance(raw_unit_id, str), f"{path.name}: every unit needs a string id")
        unit_id = raw_unit_id
        require(UNIT_ID_PATTERN.fullmatch(unit_id) and unit_id not in unit_ids, f"{path.name}: duplicate or invalid unit id {unit_id!r}")
        unit_ids.add(unit_id)
        units_by_id[unit_id] = unit
        status = unit.get("status")
        require(isinstance(status, str) and status in STATUSES,
                f"{path.name}: invalid status for unit {unit_id}")
        require(isinstance(unit.get("kind"), str) and unit["kind"] in UNIT_KINDS,
                f"{path.name}: invalid work-unit kind for unit {unit_id}")
        audit_id = unit.get("audit_id")
        if status == "audited":
            require(isinstance(audit_id, str) and bool(ID_PATTERN.fullmatch(audit_id)),
                    f"{path.name}: audited unit {unit_id} needs an audit id")
        else:
            require("audit_id" not in unit,
                    f"{path.name}: non-audited unit {unit_id} must not claim an audit id")
        require(localized(unit.get("title")),
                f"{path.name}: unit {unit_id} needs English and Hebrew titles")
        source_url = unit.get("source_url", "")
        require(https_url(source_url),
                f"{path.name}: unit {unit_id} source URL must be an HTTPS URL with a host")
        query_id = parse_qs(urlsplit(source_url).query).get("id", [None])[0]
        source_id = unit.get("source_id")
        require("source_id" not in unit or isinstance(source_id, str),
                f"{path.name}: unit {unit_id} has an invalid stable source id")
        if unit["kind"] in COMPLETE_WORK_KINDS:
            require(isinstance(source_id, str)
                    and bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", source_id)),
                    f"{path.name}: complete work unit {unit_id} needs an explicit stable source id")
        else:
            require("source_id" not in unit or (isinstance(source_id, str)
                    and bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", source_id))),
                    f"{path.name}: unit {unit_id} has an invalid stable source id")
        if isinstance(source_id, str) and (query_id is not None or source_id.isdigit()):
            require(query_id == source_id, f"{path.name}: unit {unit_id} does not match its publisher URL")
        parent_id = unit.get("parent_id")
        require("parent_id" not in unit or (isinstance(parent_id, str) and UNIT_ID_PATTERN.fullmatch(parent_id)),
                f"{path.name}: unit {unit_id} has an invalid parent id")
        require(localized(unit.get("reason")), f"{path.name}: unit {unit_id} needs English and Hebrew scope reasons")
        require("author" not in unit and "authors" not in unit,
                f"{path.name}: unit {unit_id} must use typed contributors instead of untyped author fields")
        contributors = unit.get("contributors")
        require(isinstance(contributors, list),
                f"{path.name}: unit {unit_id} needs a typed contributors list")
        eligible_author = False
        for index, contributor in enumerate(contributors):
            require(isinstance(contributor, dict),
                    f"{path.name}: unit {unit_id} contributor at index {index} must be an object")
            allowed_keys(contributor, CONTRIBUTOR_FIELDS, path.name,
                         f"unit {unit_id} contributor at index {index}")
            require(isinstance(contributor.get("name"), str) and bool(contributor["name"].strip()),
                    f"{path.name}: unit {unit_id} contributor at index {index} has an invalid name")
            require(contributor.get("role") in CONTRIBUTOR_ROLES,
                    f"{path.name}: unit {unit_id} contributor at index {index} has an unsupported role")
            require(contributor.get("entity_kind") in ENTITY_KINDS,
                    f"{path.name}: unit {unit_id} contributor at index {index} has an unsupported entity kind")
            require(contributor.get("state") in EVIDENCE_STATES,
                    f"{path.name}: unit {unit_id} contributor at index {index} has an unsupported evidence state")
            require(https_url(contributor.get("evidence_url")),
                    f"{path.name}: unit {unit_id} contributor at index {index} needs an HTTPS evidence URL")
            require(isinstance(contributor.get("byline_evidence"), str)
                    and bool(contributor["byline_evidence"].strip()),
                    f"{path.name}: unit {unit_id} contributor at index {index} needs byline evidence")
            if (
                contributor["role"] == "author"
                and contributor["entity_kind"] in {"human", "institution"}
                and contributor["state"] == "publisher_page_checked"
            ):
                eligible_author = True
            if contributor["state"] == "feed_observed":
                require(status == "in_review",
                        f"{path.name}: feed-observed contributor on unit {unit_id} must remain in review")
        if status in {"queued", "audited"}:
            require(eligible_author,
                    f"{path.name}: {status} unit {unit_id} needs a publisher-page-checked human or institutional author")

        boundary = unit.get("boundary")
        if "boundary" in unit:
            require(isinstance(boundary, dict),
                    f"{path.name}: unit {unit_id} boundary must be an object")
            allowed_keys(boundary, BOUNDARY_FIELDS, path.name, f"unit {unit_id} boundary")
            require(boundary.get("kind") in BOUNDARY_KINDS,
                    f"{path.name}: unit {unit_id} has an unsupported boundary kind")
            require(localized(boundary.get("description")),
                    f"{path.name}: unit {unit_id} boundary needs English and Hebrew descriptions")
            require(https_url(boundary.get("evidence_url")),
                    f"{path.name}: unit {unit_id} boundary needs an HTTPS evidence URL")
            require(boundary.get("state") in EVIDENCE_STATES,
                    f"{path.name}: unit {unit_id} has an unsupported boundary evidence state")
        if unit["kind"] in COMPLETE_WORK_KINDS:
            require(isinstance(boundary, dict),
                    f"{path.name}: complete work unit {unit_id} needs a source boundary record")
            require(boundary.get("state") == "publisher_page_checked",
                    f"{path.name}: complete work unit {unit_id} needs a checked source boundary")

    for unit in units:
        parent_id = unit.get("parent_id")
        if parent_id is not None:
            require(parent_id in unit_ids, f"{path.name}: unit {unit['id']} references a missing parent")
            require(parent_id != str(unit["id"]), f"{path.name}: unit {unit['id']} cannot parent itself")
            parent = units_by_id[parent_id]
            require(unit.get("source_id") is not None and parent.get("source_id") is not None,
                    f"{path.name}: split unit {unit['id']} and its parent need explicit source ids")
            child_source_id = unit["source_id"]
            parent_source_id = parent["source_id"]
            require(child_source_id == parent_source_id,
                    f"{path.name}: split unit {unit['id']} must share its parent publisher source ID")

    # Parent links describe split publication units and must form a forest.
    # Sorting makes the first reported cycle stable across Python/hash seeds.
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

    audit_ids = [unit["audit_id"] for unit in units if unit.get("audit_id") is not None]
    if len(set(audit_ids)) != len(audit_ids):
        raise ValueError(f"{path.name}: one audit id cannot publish multiple queue units")

    false_positives = data.get("scan_false_positives", [])
    require(isinstance(false_positives, list), f"{path.name}: scan_false_positives must be a list")
    for item in false_positives:
        require(isinstance(item, dict), f"{path.name}: every false positive must be an object")
        allowed_keys(item, FALSE_POSITIVE_FIELDS, path.name, "false positive")
        false_url = item.get("url", "")
        require(https_url(false_url), f"{path.name}: false-positive URL must be an HTTPS URL with a host")
        require(isinstance(item.get("id"), str) and bool(item["id"].strip()),
                f"{path.name}: false-positive id is missing")
        require(item.get("id") == parse_qs(urlsplit(false_url).query).get("id", [None])[0],
                f"{path.name}: false-positive id does not match its publisher URL")
        require("title" not in item or (isinstance(item["title"], str) and bool(item["title"].strip())),
                f"{path.name}: false-positive title is invalid")
        reason = item.get("reason", "")
        require(isinstance(reason, str) and bool(reason.strip()),
                f"{path.name}: false-positive reason is missing")
    return len(units), len(false_positives)


def main() -> int:
    paths = sorted(QUEUE_DIR.glob("*.json"))
    if not paths:
        print("no review queue manifests found", file=sys.stderr)
        return 1
    try:
        totals = [check_file(path) for path in paths]
    except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as error:
        print(f"review queue validation failed: {error}", file=sys.stderr)
        return 1
    unit_count = sum(units for units, _ in totals)
    false_positive_count = sum(false_positives for _, false_positives in totals)
    print(f"validated {len(paths)} review queue(s), {unit_count} units, {false_positive_count} scan false positive(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
