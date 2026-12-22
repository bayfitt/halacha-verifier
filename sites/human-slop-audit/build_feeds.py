#!/usr/bin/env python3
"""Validate the bilingual public-audit contract and render two RSS 2.0 feeds."""
from __future__ import annotations
import argparse
import email.utils
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET

DIST = Path(__file__).resolve().parent / "dist"
REPO_ROOT = Path(__file__).resolve().parents[2]
ANALYZER_REGISTRY = REPO_ROOT / "config" / "approved-analyzers.json"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from scripts.semantic_analyzer_registry import load_approved_analyzers, require_approved_analyzer

STATUSES = {"supported", "conditional", "logical_gap", "contradiction", "internal_inconsistency"}
ISSUE_STATUSES = {"logical_gap", "contradiction", "internal_inconsistency"}
ISSUE_LABELS = {
    "logical_gap": {"en": "First logical gap", "he": "הפער הלוגי הראשון"},
    "contradiction": {"en": "First contradiction", "he": "הסתירה הראשונה"},
    "internal_inconsistency": {"en": "First internal inconsistency", "he": "חוסר העקביות הפנימי הראשון"},
}
CLAIM_TYPES = {"descriptive", "interpretive", "deontic"}
PREMISE_ROLES = {"explicit_source_statement", "reported_opinion", "interpretation", "case_classification", "added_premise", "inference", "conclusion"}
SOURCE_LAYERS = {"chazal", "geonim", "rishonim", "acharonim", "contemporary", "auditor_assumption"}
MODALITIES = {"factual", "obligation", "prohibition", "permission", "exempted", "exception", "uncertain", "other"}
MODALITY_ORDER = {name: index for index, name in enumerate(("factual", "obligation", "prohibition", "permission", "exempted", "exception", "uncertain", "other"))}
UNIT_KINDS = {"whole_work", "complete_siman", "complete_teshuvah", "self_contained_chapter", "standalone_essay"}
UNIT_STATUSES = {"queued", "in_review", "audited", "excluded"}
QUEUE_UNIT_KINDS = {
    "biographical_essay", "complete_siman", "complete_teshuvah", "correction", "editorial",
    "editorial_notices", "eulogy", "historical_essay", "research_essay", "response",
    "self_contained_chapter", "standalone_essay", "textual_study", "whole_work",
}
COMPLETE_QUEUE_WORK_KINDS = {
    "complete_siman", "complete_teshuvah", "self_contained_chapter", "standalone_essay", "whole_work",
}
CONTRIBUTOR_ROLES = {
    "author", "publisher", "editor", "translator", "commentator", "source_text_author", "source_text_provider", "unknown",
}
CONTRIBUTOR_ENTITY_KINDS = {"human", "institution", "system", "unknown"}
CONTRIBUTOR_STATES = {"publisher_page_checked", "feed_observed", "unverified"}
BOUNDARY_KINDS = {
    "publisher_contents_entry", "page_range", "section_heading", "reply_letter",
    "whole_document", "editorial_boundary", "other",
}
UNIT_KIND_LABELS = {
    "whole_work": {"en": "Whole work", "he": "החיבור כולו"},
    "complete_siman": {"en": "Complete siman", "he": "סימן שלם"},
    "complete_teshuvah": {"en": "Complete teshuvah", "he": "תשובה שלמה"},
    "self_contained_chapter": {"en": "Self-contained chapter", "he": "פרק עצמאי"},
    "standalone_essay": {"en": "Standalone essay", "he": "מאמר עצמאי"},
}
CONTRIBUTOR_ROLE_LABELS = {
    "author": {"en": "author", "he": "מחבר"},
    "publisher": {"en": "publisher", "he": "מוציא לאור"},
    "editor": {"en": "editor", "he": "עורך"},
    "translator": {"en": "translator", "he": "מתרגם"},
    "commentator": {"en": "commentator", "he": "פרשן"},
    "source_text_author": {"en": "source-text author", "he": "מחבר הטקסט המקורי"},
    "source_text_provider": {"en": "source-text provider", "he": "ספק הטקסט המקורי"},
    "unknown": {"en": "unknown role", "he": "תפקיד לא ידוע"},
}
CONTRIBUTOR_ENTITY_LABELS = {
    "human": {"en": "person", "he": "אדם"},
    "institution": {"en": "institution", "he": "מוסד"},
    "system": {"en": "system", "he": "מערכת"},
    "unknown": {"en": "unknown entity", "he": "ישות לא ידועה"},
}
CONTRIBUTOR_STATE_LABELS = {
    "publisher_page_checked": {"en": "publisher page checked", "he": "נבדק בדף המוציא לאור"},
    "feed_observed": {"en": "feed observed", "he": "נראה בהזנת הפרסום"},
    "unverified": {"en": "unverified", "he": "לא אומת"},
}
CLAIM_TYPE_LABELS = {
    "descriptive": {"en": "Descriptive", "he": "תיאורי"},
    "interpretive": {"en": "Interpretive", "he": "פרשני"},
    "deontic": {"en": "Deontic", "he": "נורמטיבי"},
}
AUDIT_ID = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
CLAIM_ID = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
LINK_ID = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
SHA256 = re.compile(r"^[a-f0-9]{64}$")
CVC5_BINARY_SHA256 = "f8ddc08a292b0d21ff0ec68371c742c14abe09df3a118ba913ec7e47459b602c"
VERIFIER_RELATIVE_PATH = Path("target") / "debug" / "halacha-verifier"
VERIFIER_DIGEST_RELATIVE_PATH = Path("target") / "debug" / "halacha-verifier.sha256"
SOURCE_NOTICE = {
    "en": "Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.",
    "he": "הציטוטים לקוחים ממסד הנתונים האישי שלי. קישורים לספריא מובאים לעיון. איני יכול להבטיח התאמה של כל אות ואות.",
}
ATOM = "http://www.w3.org/2005/Atom"
DC = "http://purl.org/dc/elements/1.1/"
ET.register_namespace("atom", ATOM)
ET.register_namespace("dc", DC)
AUDIT_SCHEMA_VERSION = 6
CLAIM_SCHEMA_VERSION = 6
INTEGRITY_SCHEMA_VERSION = 2
FORMAL_REPORT_SCHEMA_VERSION = 6


def check_url(value: object, base: str, *, local_ok: bool = True) -> str:
    if not isinstance(value, str) or not value or len(value) > 2048 or "\\" in value or any(ord(ch) < 32 for ch in value):
        raise ValueError("invalid URL")
    parsed_input = urlsplit(value)
    if parsed_input.scheme or parsed_input.netloc:
        if parsed_input.scheme != "https" or not parsed_input.netloc or parsed_input.username is not None or parsed_input.password is not None:
            raise ValueError("only public HTTPS links are accepted")
    elif not local_ok or value.startswith("//"):
        raise ValueError("relative URL is not allowed")
    resolved = urljoin(base, value)
    resolved_parts = urlsplit(resolved)
    if resolved_parts.scheme != "https" or not resolved_parts.netloc or resolved_parts.username is not None or resolved_parts.password is not None:
        raise ValueError("link could not be resolved to HTTPS")
    return resolved


def parse_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("timestamp must be ISO 8601") from error
    if parsed.tzinfo is None:
        raise ValueError("timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def check_status(value: object) -> str:
    if not isinstance(value, str) or value not in STATUSES:
        raise ValueError("unpublished or unsupported finding status")
    return value


def validate_first_issue(finding: dict, audit_id: str) -> None:
    status = finding["status"]
    if status in ISSUE_STATUSES:
        link_id = finding.get("first_issue_link_id")
        summary = finding.get("first_issue_summary")
        if not isinstance(link_id, str) or not LINK_ID.fullmatch(link_id):
            raise ValueError(f"{audit_id}: issue finding needs a valid first_issue_link_id")
        if not isinstance(summary, dict) or any(not isinstance(summary.get(lang), str) or not summary[lang].strip() for lang in ("en", "he")):
            raise ValueError(f"{audit_id}: issue finding needs a bilingual first_issue_summary")
    elif "first_issue_link_id" in finding or "first_issue_summary" in finding:
        raise ValueError(f"{audit_id}: supported or conditional finding must not name a first issue")


def validate_coverage(coverage: object, audit_id: str, source_ids: set[str]) -> None:
    if not isinstance(coverage, dict) or not AUDIT_ID.fullmatch(str(coverage.get("work_id", ""))):
        raise ValueError(f"{audit_id}: invalid coverage work ID")
    work_title = coverage.get("work_title")
    if not isinstance(work_title, dict) or any(not isinstance(work_title.get(lang), str) or not work_title[lang].strip() for lang in ("en", "he")):
        raise ValueError(f"{audit_id}: coverage needs a bilingual work title")
    if coverage.get("inventory_complete") is not True:
        raise ValueError(f"{audit_id}: work inventory must be complete before publication")
    inventory_source_ids = coverage.get("inventory_source_ids")
    if not isinstance(inventory_source_ids, list) or not inventory_source_ids or not all(isinstance(source_id, str) and AUDIT_ID.fullmatch(source_id) and source_id in source_ids for source_id in inventory_source_ids) or len(set(inventory_source_ids)) != len(inventory_source_ids):
        raise ValueError(f"{audit_id}: inventory source IDs must uniquely reference listed sources")
    current_id = coverage.get("current_unit_id")
    if not isinstance(current_id, str) or not AUDIT_ID.fullmatch(current_id):
        raise ValueError(f"{audit_id}: invalid current coverage unit ID")
    queue_ref = coverage.get("queue_ref")
    if not isinstance(queue_ref, dict) or set(queue_ref) != {"inventory_id", "unit_id"}:
        raise ValueError(f"{audit_id}: public audit needs a queue inventory reference")
    if not all(isinstance(queue_ref.get(field), str) and AUDIT_ID.fullmatch(queue_ref[field]) for field in ("inventory_id", "unit_id")) or queue_ref["unit_id"] != current_id:
        raise ValueError(f"{audit_id}: queue reference must identify the current coverage unit")
    units = coverage.get("units")
    if not isinstance(units, list) or not units or len(units) > 10000:
        raise ValueError(f"{audit_id}: coverage must list 1 to 10000 work units")
    seen: set[str] = set()
    current_count = 0
    for unit in units:
        if not isinstance(unit, dict) or not isinstance(unit.get("id"), str) or not AUDIT_ID.fullmatch(unit["id"]) or unit["id"] in seen:
            raise ValueError(f"{audit_id}: invalid or duplicate coverage unit ID")
        seen.add(unit["id"])
        if not isinstance(unit.get("kind"), str) or unit["kind"] not in UNIT_KINDS or not isinstance(unit.get("status"), str) or unit["status"] not in UNIT_STATUSES:
            raise ValueError(f"{audit_id}: unsupported coverage kind or status")
        source_id = unit.get("source_id")
        if source_id is not None and (
            not isinstance(source_id, str)
            or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", source_id)
        ):
            raise ValueError(f"{audit_id}: invalid coverage source ID")
        if unit["kind"] in COMPLETE_QUEUE_WORK_KINDS and source_id is None:
            raise ValueError(f"{audit_id}: complete coverage unit needs an explicit source ID")
        boundary = unit.get("boundary")
        if unit["kind"] in COMPLETE_QUEUE_WORK_KINDS and not isinstance(boundary, dict):
            raise ValueError(f"{audit_id}: complete coverage unit needs a checked boundary record")
        if boundary is not None:
            if not isinstance(boundary, dict) or not isinstance(boundary.get("kind"), str) or boundary["kind"] not in BOUNDARY_KINDS:
                raise ValueError(f"{audit_id}: invalid coverage unit boundary kind")
            description = boundary.get("description")
            if not isinstance(description, dict) or any(
                not isinstance(description.get(lang), str) or not description[lang].strip()
                for lang in ("en", "he")
            ):
                raise ValueError(f"{audit_id}: coverage unit boundary description must be bilingual")
            if not isinstance(boundary.get("state"), str) or boundary["state"] not in CONTRIBUTOR_STATES:
                raise ValueError(f"{audit_id}: invalid coverage unit boundary evidence state")
            if unit["kind"] in COMPLETE_QUEUE_WORK_KINDS and boundary["state"] != "publisher_page_checked":
                raise ValueError(f"{audit_id}: complete coverage boundary must be publisher-page-checked")
            check_url(boundary.get("evidence_url"), "https://human-slop-audit.invalid", local_ok=False)
        parent_id = unit.get("parent_id")
        if parent_id is not None and (not isinstance(parent_id, str) or not AUDIT_ID.fullmatch(parent_id)):
            raise ValueError(f"{audit_id}: invalid coverage parent ID")
        title = unit.get("title")
        if not isinstance(title, dict) or any(not isinstance(title.get(lang), str) or not title[lang].strip() for lang in ("en", "he")):
            raise ValueError(f"{audit_id}: every coverage unit needs a bilingual title")
        if unit["id"] == current_id:
            current_count += 1
            if unit["status"] != "audited":
                raise ValueError(f"{audit_id}: the current coverage unit must have audited status")
    if current_count != 1:
        raise ValueError(f"{audit_id}: current_unit_id must identify exactly one listed coverage unit")
    units_by_id = {unit["id"]: unit for unit in units}
    complete: set[str] = set()
    for unit in units:
        parent_id = unit.get("parent_id")
        if parent_id is None:
            continue
        parent = units_by_id.get(parent_id)
        if parent is None or parent_id == unit["id"]:
            raise ValueError(f"{audit_id}: coverage parent is missing or self-referential")
        if unit.get("source_id") is None or parent.get("source_id") is None or unit["source_id"] != parent["source_id"]:
            raise ValueError(f"{audit_id}: coverage child and parent must share explicit source IDs")
    for unit in units:
        chain: set[str] = set()
        current: dict | None = unit
        while current is not None and current["id"] not in complete:
            current_id = current["id"]
            if current_id in chain:
                raise ValueError(f"{audit_id}: coverage parent links contain a cycle")
            chain.add(current_id)
            parent_id = current.get("parent_id")
            current = units_by_id.get(parent_id) if parent_id else None
        complete.update(chain)


def canonical_digest(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def repo_regular_file(relative_path: Path, label: str) -> Path:
    """Resolve one fixed repository artifact without following symlinks."""

    if relative_path.is_absolute() or not relative_path.parts or any(
        part in {"", ".", ".."} for part in relative_path.parts
    ):
        raise ValueError(f"{label} path must be a safe repository-relative path")
    root = REPO_ROOT.resolve()
    candidate = root.joinpath(*relative_path.parts)
    current = root
    for part in relative_path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"{label} must not traverse a symbolic link")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as error:
        raise ValueError(f"{label} is missing or escapes the repository") from error
    if not resolved.is_file():
        raise ValueError(f"{label} is not a regular file")
    return resolved


def verifier_snapshot(*, require_provenance: bool) -> tuple[int, str]:
    """Open the fixed local checker as a sealed byte snapshot.

    Publication mode requires a build-produced sibling SHA-256 receipt. This
    receipt binds the checker output to these exact bytes, but is not a signed
    build attestation: the build host and receipt-generation step remain trusted.
    """

    executable = repo_regular_file(VERIFIER_RELATIVE_PATH, "formal verifier")
    mode = executable.stat().st_mode
    if not (mode & 0o111):
        raise ValueError("formal verifier is not executable")
    try:
        binary = executable.read_bytes()
    except OSError as error:
        raise ValueError(f"could not read formal verifier: {error}") from error
    if not binary or len(binary) > 512 * 1024 * 1024:
        raise ValueError("formal verifier has an invalid or excessive size")
    binary_sha256 = hashlib.sha256(binary).hexdigest()

    if require_provenance:
        receipt = repo_regular_file(VERIFIER_DIGEST_RELATIVE_PATH, "formal verifier digest receipt")
        try:
            receipt_text = receipt.read_text(encoding="ascii")
        except (OSError, UnicodeError) as error:
            raise ValueError("formal verifier digest receipt is unavailable or not ASCII") from error
        if not re.fullmatch(r"[0-9a-f]{64}\n?", receipt_text):
            raise ValueError("formal verifier digest receipt must contain one lowercase SHA-256 value")
        if receipt_text.rstrip("\n") != binary_sha256:
            raise ValueError("formal verifier bytes do not match the build digest receipt")

    required_seals = ("F_ADD_SEALS", "F_SEAL_SEAL", "F_SEAL_SHRINK", "F_SEAL_GROW", "F_SEAL_WRITE")
    if not hasattr(os, "memfd_create") or not hasattr(os, "MFD_ALLOW_SEALING") or any(
        not hasattr(fcntl, name) for name in required_seals
    ):
        raise ValueError("formal verifier execution requires sealable Linux memfd support")
    fd = os.memfd_create("halacha-site-verifier", flags=os.MFD_ALLOW_SEALING)
    try:
        view = memoryview(binary)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
        os.fchmod(fd, mode & 0o777)
        seals = fcntl.F_SEAL_SEAL | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_WRITE
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, seals)
    except OSError as error:
        os.close(fd)
        raise ValueError(f"could not seal the exact formal verifier bytes: {error}") from error
    return fd, binary_sha256


def validate_source_analysis(
    run: object,
    audit_id: str,
    published_at: datetime,
    *,
    analyzer_registry_path: Path | str | None = None,
    analyzer_repo_root: Path | str | None = None,
    require_registry_approval: bool = True,
) -> None:
    if not isinstance(run, dict):
        raise ValueError(f"{audit_id}: missing automated source-analysis run")
    for field in ("approval_id", "engine_id", "engine_version", "model_id"):
        if not isinstance(run.get(field), str) or not run[field].strip():
            raise ValueError(f"{audit_id}: source analysis is missing {field}")
    for field in (
        "adapter_sha256",
        "model_sha256",
        "prompt_sha256",
        "input_sha256",
        "output_sha256",
        "runtime_toolchain_sha256",
        "evaluation_record_sha256",
    ):
        if not isinstance(run.get(field), str) or not SHA256.fullmatch(run[field]):
            raise ValueError(f"{audit_id}: invalid source-analysis {field}")
    if run.get("deterministic_decode") is not True or run.get("temperature_milli") != 0:
        raise ValueError(f"{audit_id}: source analysis must record deterministic decoding at zero temperature")
    seed = run.get("seed")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise ValueError(f"{audit_id}: source analysis needs a nonnegative seed")
    try:
        completed_at = parse_time(run.get("completed_at"))
    except (TypeError, ValueError) as error:
        raise ValueError(f"{audit_id}: source analysis needs a valid completion date") from error
    if completed_at > published_at:
        raise ValueError(f"{audit_id}: source analysis cannot complete after publication")
    if require_registry_approval:
        require_approved_analyzer(
            run,
            audit_id=audit_id,
            registry_path=ANALYZER_REGISTRY if analyzer_registry_path is None else analyzer_registry_path,
            repo_root=REPO_ROOT if analyzer_repo_root is None else analyzer_repo_root,
        )


def collect_formula_atoms(formula: object, label: str, depth: int = 0) -> set[tuple[int, str]]:
    if depth > 128 or not isinstance(formula, dict) or not isinstance(formula.get("op"), str):
        raise ValueError(f"{label} is not a bounded formula object")
    op = formula["op"]
    if op == "atom":
        atom_id = formula.get("id")
        modality = formula.get("modality")
        if type(atom_id) is not int or atom_id < 0 or atom_id > 1_000_000_000 or modality not in MODALITIES or set(formula) != {"op", "id", "modality"}:
            raise ValueError(f"{label} has an invalid atom")
        return {(atom_id, modality)}
    if op in {"truth", "falsity"}:
        if set(formula) != {"op"}:
            raise ValueError(f"{label} has unexpected formula fields")
        return set()
    if op == "not":
        if set(formula) != {"op", "value"}:
            raise ValueError(f"{label} has invalid negation fields")
        return collect_formula_atoms(formula["value"], label, depth + 1)
    if op in {"and", "or", "implies"}:
        if set(formula) != {"op", "left", "right"}:
            raise ValueError(f"{label} has invalid binary formula fields")
        return collect_formula_atoms(formula["left"], label, depth + 1) | collect_formula_atoms(formula["right"], label, depth + 1)
    raise ValueError(f"{label} uses an unsupported formula operator")


def validate_claim_document(raw: bytes, finding: dict, known_source_ids: set[str]) -> dict:
    try:
        claim = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError(f"claim {finding['id']} JSON is invalid") from error
    if not isinstance(claim, dict) or claim.get("schema_version") != CLAIM_SCHEMA_VERSION or not isinstance(claim.get("id"), str) or not LINK_ID.fullmatch(claim["id"]) or claim.get("finding_id") != finding["id"]:
        raise ValueError(f"claim {finding['id']} JSON has an incompatible identity or schema")
    if not isinstance(claim.get("proposition"), dict) or any(not isinstance(claim["proposition"].get(lang), str) or not claim["proposition"][lang].strip() for lang in ("en", "he")):
        raise ValueError(f"claim {finding['id']} needs a bilingual proposition")
    formalization = claim.get("proposition_formalization")
    if (not isinstance(formalization, dict)
            or formalization.get("assessment") != "supported"
            or formalization.get("uncertainty") != []
            or not isinstance(formalization.get("rationale"), dict)
            or any(not isinstance(formalization["rationale"].get(lang), str) or not formalization["rationale"][lang].strip() for lang in ("en", "he"))):
        raise ValueError(f"claim {finding['id']} needs a supported, explained proposition-to-formula mapping with no uncertainty")
    if not isinstance(claim.get("conclusion"), dict) or not isinstance(claim.get("premises"), list) or not claim["premises"]:
        raise ValueError(f"claim {finding['id']} is missing its formal formulas")
    used_atoms = collect_formula_atoms(claim["conclusion"], f"claim {finding['id']} conclusion")
    premise_ids: set[str] = set()
    for premise in claim["premises"]:
        if not isinstance(premise, dict) or not isinstance(premise.get("id"), str) or not LINK_ID.fullmatch(premise["id"]) or premise["id"] in premise_ids or not isinstance(premise.get("formula"), dict):
            raise ValueError(f"claim {finding['id']} has an invalid premise formula")
        premise_ids.add(premise["id"])
        used_atoms.update(collect_formula_atoms(premise["formula"], f"claim {finding['id']} premise {premise['id']}"))
        source_ids = premise.get("source_ids")
        if (not isinstance(source_ids, list) or not source_ids
                or not all(isinstance(source_id, str) and LINK_ID.fullmatch(source_id) and source_id in known_source_ids for source_id in source_ids)
                or len(set(source_ids)) != len(source_ids)):
            raise ValueError(f"claim {finding['id']} has a premise without valid listed source references")
        mappings = premise.get("source_mappings")
        if not isinstance(mappings, list) or not mappings:
            raise ValueError(f"claim {finding['id']} premise {premise['id']} has no automated source mappings")
        mapped_ids: set[str] = set()
        mapping_keys: set[tuple[str, str]] = set()
        for mapping in mappings:
            if not isinstance(mapping, dict):
                raise ValueError(f"claim {finding['id']} contains an invalid source mapping")
            source_id = mapping.get("source_id")
            locator = mapping.get("locator")
            language = mapping.get("language")
            quoted_text = mapping.get("quoted_text")
            excerpt_hash = mapping.get("quoted_text_sha256")
            if (not isinstance(source_id, str) or source_id not in known_source_ids or not isinstance(locator, str) or not locator.strip()
                    or language not in {"hebrew", "aramaic", "english", "other"}
                    or not isinstance(quoted_text, str) or not quoted_text.strip() or len(quoted_text.encode("utf-8")) > 16 * 1024
                    or not isinstance(excerpt_hash, str) or hashlib.sha256(quoted_text.encode("utf-8")).hexdigest() != excerpt_hash):
                raise ValueError(f"claim {finding['id']} contains an invalid or changed source passage mapping")
            if (source_id, locator) in mapping_keys:
                raise ValueError(f"claim {finding['id']} repeats a source passage mapping")
            mapping_keys.add((source_id, locator))
            mapped_ids.add(source_id)
            if mapping.get("assessment") != "supported":
                raise ValueError(f"claim {finding['id']} has an unsupported, ambiguous or conflicting source mapping")
            if mapping.get("uncertainty") != []:
                raise ValueError(f"claim {finding['id']} has unresolved source-mapping uncertainty")
            rationale = mapping.get("rationale")
            if not isinstance(rationale, dict) or any(not isinstance(rationale.get(lang), str) or not rationale[lang].strip() for lang in ("en", "he")):
                raise ValueError(f"claim {finding['id']} has a source mapping without a bilingual reason")
        if mapped_ids != set(source_ids):
            raise ValueError(f"claim {finding['id']} premise {premise['id']} source IDs differ from mapped passages")
        if premise.get("role") not in PREMISE_ROLES or premise.get("layer") not in SOURCE_LAYERS:
            raise ValueError(f"claim {finding['id']} has an unsupported premise role or source layer")
        statement = premise.get("statement")
        if not isinstance(statement, dict) or any(not isinstance(statement.get(lang), str) or not statement[lang].strip() for lang in ("en", "he")):
            raise ValueError(f"claim {finding['id']} has a premise without a bilingual statement")
    atom_definitions = claim.get("atom_formalizations")
    if not isinstance(atom_definitions, list):
        raise ValueError(f"claim {finding['id']} needs atom formalizations")
    declared_atoms: set[tuple[int, str]] = set()
    for atom in atom_definitions:
        if not isinstance(atom, dict):
            raise ValueError(f"claim {finding['id']} contains an invalid atom formalization")
        atom_id = atom.get("id")
        modality = atom.get("modality")
        key = (atom_id, modality) if type(atom_id) is int and isinstance(modality, str) else None
        meaning = atom.get("meaning")
        rationale = atom.get("rationale")
        if (key is None or key not in used_atoms or key in declared_atoms
                or atom.get("assessment") != "supported" or atom.get("uncertainty") != []
                or not isinstance(meaning, dict) or any(not isinstance(meaning.get(lang), str) or not meaning[lang].strip() for lang in ("en", "he"))
                or not isinstance(rationale, dict) or any(not isinstance(rationale.get(lang), str) or not rationale[lang].strip() for lang in ("en", "he"))):
            raise ValueError(f"claim {finding['id']} has an unsupported, uncertain or malformed atom formalization")
        declared_atoms.add(key)
    if declared_atoms != used_atoms:
        raise ValueError(f"claim {finding['id']} atom formalizations do not cover exactly the atoms used by its formulas")
    chain = claim.get("argument_chain")
    if not isinstance(chain, list) or not chain:
        raise ValueError(f"claim {finding['id']} has no ordered argument chain")
    seen_links: set[str] = set()
    for link in chain:
        if not isinstance(link, dict) or not isinstance(link.get("id"), str) or not LINK_ID.fullmatch(link["id"]) or link["id"] in seen_links:
            raise ValueError(f"claim {finding['id']} has an invalid or duplicate link ID")
        seen_links.add(link["id"])
        if not isinstance(link.get("from"), list) or not link["from"] or not all(isinstance(node, str) and LINK_ID.fullmatch(node) for node in link["from"]) or len(set(link["from"])) != len(link["from"]) or not isinstance(link.get("to"), str) or not LINK_ID.fullmatch(link["to"]):
            raise ValueError(f"claim {finding['id']} has a link with an invalid node ID")
        known_nodes = premise_ids | {claim["id"]}
        if link["to"] not in known_nodes or any(node not in known_nodes for node in link["from"]):
            raise ValueError(f"claim {finding['id']} has a link without a matching formula node")
        if link.get("kind") not in {"supports", "interprets", "adds_premise", "applies_exception", "outranks", "challenges"}:
            raise ValueError(f"claim {finding['id']} has an unsupported argument link kind")
        check_status(link.get("status"))
        reason = link.get("reason")
        if not isinstance(reason, dict) or any(not isinstance(reason.get(lang), str) or not reason[lang].strip() for lang in ("en", "he")):
            raise ValueError(f"claim {finding['id']} has a link without a bilingual reason")
    lean_check = claim.get("lean_check")
    if not isinstance(lean_check, dict) or lean_check.get("solution_source") != f"claims/{finding['id']}.lean":
        raise ValueError(f"claim {finding['id']} does not point to its matching Lean proof")
    first_issue = next((link for link in chain if link["status"] in ISSUE_STATUSES), None)
    if first_issue is None:
        expected_status = "conditional" if any(link["status"] == "conditional" for link in chain) else "supported"
        if finding["status"] != expected_status:
            raise ValueError(f"claim {finding['id']} status does not match its argument chain")
    else:
        if finding["status"] != first_issue["status"]:
            raise ValueError(f"claim {finding['id']} status does not match its earliest issue")
        if finding.get("first_issue_link_id") != first_issue["id"] or finding.get("first_issue_summary") != first_issue["reason"]:
            raise ValueError(f"claim {finding['id']} first issue does not match the earliest issue in its argument chain")
    return claim


def validate_audit_document(raw: bytes, item: dict, lang: str) -> dict:
    try:
        audit = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("audit.json is invalid") from error
    if not isinstance(audit, dict) or audit.get("schema_version") != AUDIT_SCHEMA_VERSION or audit.get("id") != item["id"]:
        raise ValueError("audit.json has an incompatible identity or schema")
    if audit.get("material_claim_inventory_complete") is not True:
        raise ValueError("audit.json does not contain an explicit complete material-claim inventory attestation")
    for field in ("published_at", "author", "work", "material_claim_inventory_complete", "topics", "coverage", "source_analysis", "source_notice"):
        if audit.get(field) != item.get(field):
            raise ValueError(f"audit.json {field} differs from the published record")
    for field in ("title", "summary"):
        localized = audit.get(field)
        if not isinstance(localized, dict) or localized.get(lang) != item[field]:
            raise ValueError(f"audit.json {field} differs from the {lang} publication")
    package_findings = audit.get("findings")
    if not isinstance(package_findings, list) or len(package_findings) != len(item["findings"]):
        raise ValueError("audit.json findings differ from the published record")
    for package_finding, published_finding in zip(package_findings, item["findings"], strict=True):
        if not isinstance(package_finding, dict):
            raise ValueError("audit.json contains an invalid finding")
        for field in ("id", "status", "claim_type", "first_issue_link_id", "first_issue_summary"):
            if package_finding.get(field) != published_finding.get(field):
                raise ValueError(f"audit.json finding {package_finding.get('id', 'unknown')} {field} differs")
        summary = package_finding.get("summary")
        if not isinstance(summary, dict) or summary.get(lang) != published_finding.get("summary", {}).get(lang):
            raise ValueError(f"audit.json finding {package_finding.get('id', 'unknown')} summary differs")
    package_sources = audit.get("sources")
    if not isinstance(package_sources, list) or len(package_sources) != len(item["sources"]):
        raise ValueError("audit.json sources differ from the published record")
    for package_source, published_source in zip(package_sources, item["sources"], strict=True):
        if not isinstance(package_source, dict):
            raise ValueError("audit.json contains an invalid source")
        for field in ("id", "title", "url", "reference", "queue_source_id", "contributors"):
            if package_source.get(field) != published_source.get(field):
                raise ValueError(f"audit.json source {package_source.get('id', 'unknown')} {field} differs")
    return audit


def source_analysis_digests(audit: dict, claims: list[dict]) -> tuple[str, str]:
    sources = {source["id"]: source for source in audit["sources"]}
    input_rows = []
    output_rows = []
    formalization_inputs = []
    formalization_outputs = []
    atom_formalization_inputs = []
    atom_formalization_outputs = []
    for claim in sorted(claims, key=lambda row: row["id"]):
        formalization_inputs.append({
            "claim_id": claim["id"],
            "proposition": claim["proposition"],
            "conclusion": claim["conclusion"],
        })
        formalization_outputs.append({
            "claim_id": claim["id"],
            "assessment": claim["proposition_formalization"]["assessment"],
            "rationale": claim["proposition_formalization"]["rationale"],
            "uncertainty": claim["proposition_formalization"]["uncertainty"],
        })
        conclusion_atoms = collect_formula_atoms(claim["conclusion"], f"claim {claim['id']} conclusion")
        premise_atom_uses: dict[tuple[int, str], list[str]] = {}
        for premise in sorted(claim["premises"], key=lambda row: row["id"]):
            for key in collect_formula_atoms(premise["formula"], f"claim {claim['id']} premise {premise['id']}"):
                premise_atom_uses.setdefault(key, []).append(premise["id"])
        for atom in sorted(claim["atom_formalizations"], key=lambda row: (row["id"], MODALITY_ORDER[row["modality"]])):
            key = (atom["id"], atom["modality"])
            atom_formalization_inputs.append({
                "claim_id": claim["id"],
                "atom_id": atom["id"],
                "modality": atom["modality"],
                "meaning": atom["meaning"],
                "occurs_in_conclusion": key in conclusion_atoms,
                "premise_ids": premise_atom_uses.get(key, []),
            })
            atom_formalization_outputs.append({
                "claim_id": claim["id"],
                "atom_id": atom["id"],
                "modality": atom["modality"],
                "assessment": atom["assessment"],
                "rationale": atom["rationale"],
                "uncertainty": atom["uncertainty"],
            })
        for premise in sorted(claim["premises"], key=lambda row: row["id"]):
            for mapping in sorted(premise["source_mappings"], key=lambda row: (row["source_id"], row["locator"])):
                input_rows.append({
                    "claim_id": claim["id"], "premise_id": premise["id"],
                    "statement": premise["statement"], "formula": premise["formula"],
                    "role": premise["role"], "layer": premise["layer"],
                    "source": sources[mapping["source_id"]], "source_id": mapping["source_id"],
                    "locator": mapping["locator"], "language": mapping["language"],
                    "quoted_text": mapping["quoted_text"],
                    "quoted_text_sha256": mapping["quoted_text_sha256"],
                })
                output_rows.append({
                    "claim_id": claim["id"], "premise_id": premise["id"],
                    "source_id": mapping["source_id"], "locator": mapping["locator"],
                    "assessment": mapping["assessment"], "rationale": mapping["rationale"],
                    "uncertainty": mapping["uncertainty"],
                })
    return (
        canonical_digest({"schema_version": 4, "mappings": input_rows, "formalizations": formalization_inputs, "atom_formalizations": atom_formalization_inputs}),
        canonical_digest({"schema_version": 4, "mappings": output_rows, "formalizations": formalization_outputs, "atom_formalizations": atom_formalization_outputs}),
    )


def run_formal_verifier(
    archive_path: Path,
    expected_archive_sha256: str,
    item: dict,
    claims: list[dict],
    report_cache: dict[tuple[str, str], dict] | None = None,
    expected_mm0_checks: int = 0,
    expected_mm0_paths: set[str] | None = None,
    require_verifier_provenance: bool = True,
) -> dict:
    verifier_fd, verifier_sha256 = verifier_snapshot(
        require_provenance=require_verifier_provenance
    )
    verifier = f"/proc/self/fd/{verifier_fd}"
    cache_key = (verifier_sha256, expected_archive_sha256)
    report = report_cache.get(cache_key) if report_cache is not None else None
    try:
        if report is None:
            try:
                completed = subprocess.run(
                    [verifier, "verify", str(archive_path), "--json"],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=1800,
                    pass_fds=(verifier_fd,),
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                raise ValueError(f"could not run the fixed formal proof checker: {error}") from error
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout).strip().replace("\n", " ")[:500]
                raise ValueError(f"formal proof checker rejected the package: {detail or 'no diagnostic'}")
            try:
                report = json.loads(completed.stdout)
            except json.JSONDecodeError as error:
                raise ValueError("formal proof checker returned invalid JSON") from error
            if not isinstance(report, dict):
                raise ValueError("formal proof checker returned a non-object report")
        report = dict(report)
        report["_verified_checker_sha256"] = verifier_sha256
        if report_cache is not None:
            report_cache[cache_key] = report
    finally:
        os.close(verifier_fd)

    expected_links = sum(len(claim.get("argument_chain", [])) for claim in claims)
    expected_mappings = sum(
        len(premise.get("source_mappings", []))
        for claim in claims
        for premise in claim.get("premises", [])
    )
    expected_atom_formalizations = sum(
        len(claim.get("atom_formalizations", [])) for claim in claims
    )
    if (
        type(report.get("schema_version")) is not int
        or report["schema_version"] != FORMAL_REPORT_SCHEMA_VERSION
        or report.get("audit_sha256") != expected_archive_sha256
    ):
        raise ValueError("formal proof report does not identify this exact schema-6 archive")
    if report.get("material_claim_inventory_complete") is not True:
        raise ValueError("formal proof report does not confirm the editor's complete claim-inventory attestation")
    if (
        type(report.get("claims_checked")) is not int
        or report["claims_checked"] != len(item["findings"])
    ):
        raise ValueError("formal proof report does not cover every published claim")
    if (
        type(report.get("proposition_formalizations_checked")) is not int
        or report["proposition_formalizations_checked"] != len(claims)
    ):
        raise ValueError("formal proof report does not cover every proposition-to-formula mapping")
    if (
        type(report.get("atom_formalizations_checked")) is not int
        or report["atom_formalizations_checked"] != expected_atom_formalizations
    ):
        raise ValueError("formal proof report does not cover every formal atom meaning")
    if (
        type(report.get("source_mappings_checked")) is not int
        or report["source_mappings_checked"] != expected_mappings
    ):
        raise ValueError("formal proof report does not cover every packaged source mapping")
    if (
        type(report.get("lean_checks")) is not int
        or report["lean_checks"] != expected_links
        or type(report.get("solver_checks")) is not int
        or report["solver_checks"] < expected_links
    ):
        raise ValueError("formal proof report does not cover every argument-chain link")
    if type(report.get("mm0_checks")) is not int or report["mm0_checks"] != expected_mm0_checks:
        raise ValueError("formal proof report does not cover the exact MM0 attachment inventory")
    validate_mm0_check_results(
        report,
        archive_path,
        claims,
        expected_mm0_paths or set(),
        expected_mm0_checks,
    )
    if report.get("sandboxed") is not True:
        raise ValueError("formal proof checks did not all run in the required sandbox")
    versions = report.get("tool_versions")
    if not isinstance(versions, dict) or any(
        not isinstance(versions.get(name), str) or not versions[name].strip()
        for name in ("lean", "lake", "cvc5", "bubblewrap")
    ):
        raise ValueError("formal proof report is missing pinned checker versions")
    if versions.get("cvc5_binary_sha256") != CVC5_BINARY_SHA256:
        raise ValueError("formal proof report does not identify the pinned cvc5 binary")
    if expected_mm0_checks and (
        versions.get("mm0_upstream_commit") != "d2ba6e7d019bdd6134dd89b477becb7fc6e71e43"
        or any(
            not isinstance(versions.get(name), str)
            or not SHA256.fullmatch(versions[name])
            for name in (
                "mm0_rs_binary_sha256",
                "mm0_c_binary_sha256",
                "mm0_provenance_sha256",
                "mm0_cargo_lock_sha256",
            )
        )
    ):
        raise ValueError("formal proof report is missing pinned MM0 reference-checker provenance")
    expected_findings = {
        finding["id"]: finding["status"] for finding in item["findings"]
    }
    results = report.get("findings")
    actual_findings: dict[str, str] = {}
    if not isinstance(results, list):
        raise ValueError("formal proof report findings do not match the public audit record")
    for finding in results:
        if (
            not isinstance(finding, dict)
            or not isinstance(finding.get("id"), str)
            or not isinstance(finding.get("status"), str)
            or finding["id"] in actual_findings
        ):
            raise ValueError("formal proof report findings do not match the public audit record")
        actual_findings[finding["id"]] = finding["status"]
    if actual_findings != expected_findings:
        raise ValueError("formal proof report findings do not match the public audit record")
    return report


def validate_mm0_check_results(
    report: dict,
    archive_path: Path,
    claims: list[dict],
    expected_paths: set[str],
    expected_count: int,
) -> None:
    mm0_paths = {name for name in expected_paths if name.endswith(".mm0")}
    if len(mm0_paths) != expected_count or expected_paths != mm0_paths | {name[:-4] + ".mm1" for name in mm0_paths}:
        raise ValueError("proof archive contains an inconsistent MM0 attachment inventory")
    expected_pairs: dict[tuple[str, str], tuple[str, str, str]] = {}
    claims_by_id = {claim["id"]: claim for claim in claims}
    for mm0_path in mm0_paths:
        parts = mm0_path.split("/")
        if len(parts) != 3 or parts[0] != "mm0":
            raise ValueError("proof archive contains an invalid MM0 attachment path")
        claim_id = parts[1]
        link_id = parts[2][:-4]
        claim = claims_by_id.get(claim_id)
        if claim is None or link_id not in {link.get("id") for link in claim.get("argument_chain", [])}:
            raise ValueError("MM0 attachment path does not match a packaged claim link")
        pair = (claim_id, link_id)
        if pair in expected_pairs:
            raise ValueError("proof archive repeats an MM0 claim/link attachment")
        expected_pairs[pair] = (
            f"claims/{claim['finding_id']}.json",
            mm0_path,
            mm0_path[:-4] + ".mm1",
        )
    check_results = report.get("check_results", [])
    if not isinstance(check_results, list) or any(not isinstance(result, dict) for result in check_results):
        raise ValueError("formal proof report contains invalid check results")
    mm0_results = [
        result for result in check_results
        if result.get("checker") == "mm0-c-pinned-reference-checker-sandboxed"
    ]
    if len(mm0_results) != expected_count:
        raise ValueError("formal proof report has the wrong number of MM0 reference-checker result rows")
    if expected_count == 0:
        return
    observed_pairs: set[tuple[str, str]] = set()
    with zipfile.ZipFile(archive_path) as archive:
        for result in mm0_results:
            pair = (result.get("claim_id"), result.get("step_id"))
            if pair not in expected_pairs or pair in observed_pairs:
                raise ValueError("formal proof report MM0 rows do not match exact claim/link pairs")
            observed_pairs.add(pair)
            claim_path, mm0_path, mm1_path = expected_pairs[pair]
            inputs = result.get("inputs")
            required_inputs = {
                claim_path,
                mm0_path,
                mm1_path,
                "ordered_link_binding_sha256",
                "mm0_upstream_commit",
                "generated/mmb_sha256",
            }
            if not isinstance(inputs, dict) or set(inputs) != required_inputs:
                raise ValueError("formal proof report MM0 row is missing exact source bindings")
            if (
                inputs[claim_path] != hashlib.sha256(archive.read(claim_path)).hexdigest()
                or inputs[mm0_path] != hashlib.sha256(archive.read(mm0_path)).hexdigest()
                or inputs[mm1_path] != hashlib.sha256(archive.read(mm1_path)).hexdigest()
                or inputs["mm0_upstream_commit"] != "d2ba6e7d019bdd6134dd89b477becb7fc6e71e43"
                or not SHA256.fullmatch(str(inputs["ordered_link_binding_sha256"]))
                or not SHA256.fullmatch(str(inputs["generated/mmb_sha256"]))
                or not SHA256.fullmatch(str(result.get("output_sha256", "")))
                or result.get("result") != "accepted"
                or result.get("sandboxed") is not True
            ):
                raise ValueError("formal proof report MM0 row is not bound to the checked attachment pair")
    if observed_pairs != set(expected_pairs):
        raise ValueError("formal proof report is missing a checked MM0 claim/link pair")


def verify_package(
    package: dict,
    item: dict,
    lang: str,
    base: str,
    dist: Path,
    report_cache: dict[tuple[str, str], dict] | None = None,
    *,
    analyzer_registry_path: Path | str | None = None,
    analyzer_repo_root: Path | str | None = None,
    require_verifier_provenance: bool = True,
) -> tuple[str, dict]:
    if not isinstance(package.get("size_bytes"), int) or isinstance(package["size_bytes"], bool) or package["size_bytes"] <= 0:
        raise ValueError("invalid archive size")
    href = check_url(package.get("url"), base)
    parsed = urlsplit(href)
    origin = urlsplit(base)
    if parsed.netloc != origin.netloc or not parsed.path.startswith("/packages/") or not parsed.path.lower().endswith(".zip") or parsed.query or parsed.fragment:
        raise ValueError("proof packages must be ZIP files hosted under this site's /packages/ path")
    site_root = dist.resolve()
    requested_archive_path = site_root / unquote(parsed.path).lstrip("/")
    if requested_archive_path.is_symlink():
        raise ValueError("proof package must not be a symbolic link")
    archive_path = requested_archive_path.resolve(strict=True)
    try:
        relative_path = archive_path.relative_to(site_root)
    except ValueError as error:
        raise ValueError("proof package path escapes the static site") from error
    if not relative_path.parts or relative_path.parts[0] != "packages":
        raise ValueError("proof package path must remain under /packages/")
    if not archive_path.is_file():
        raise ValueError("proof package is not a regular file")
    archive_bytes = archive_path.read_bytes()
    archive_digest = hashlib.sha256(archive_bytes).hexdigest()
    if len(archive_bytes) != package["size_bytes"] or archive_digest != package.get("sha256"):
        raise ValueError("proof package size or SHA-256 does not match the archive")
    snapshot_fd, snapshot_name = tempfile.mkstemp(
        prefix="hsa-verified-", suffix=".snapshot"
    )
    snapshot_path = Path(snapshot_name)
    with os.fdopen(snapshot_fd, "wb") as snapshot:
        snapshot.write(archive_bytes)
        snapshot.flush()
        os.fsync(snapshot.fileno())
    try:
        with zipfile.ZipFile(snapshot_path) as archive:
            if len(archive.infolist()) > 4096:
                raise ValueError("proof package has too many archive entries")
            names: set[str] = set()
            regular_names: set[str] = set()
            expanded_size = 0
            for member in archive.infolist():
                raw_name = member.filename
                parts = raw_name.rstrip("/").split("/")
                if (not raw_name or raw_name.startswith("/") or "\\" in raw_name or "\x00" in raw_name or ":" in raw_name
                        or any(part in {"", ".", ".."} for part in parts)):
                    raise ValueError("proof package contains an unsafe path")
                if raw_name in names:
                    raise ValueError("proof package contains duplicate paths")
                names.add(raw_name)
                if stat.S_ISLNK(member.external_attr >> 16):
                    raise ValueError("proof package contains a symbolic link")
                if member.is_dir():
                    allowed_claims = raw_name == "claims/"
                    allowed_mm0_root = raw_name == "mm0/"
                    allowed_mm0_claim = (
                        raw_name.startswith("mm0/")
                        and raw_name.endswith("/")
                        and len(raw_name.rstrip("/").split("/")) == 2
                        and AUDIT_ID.fullmatch(raw_name.rstrip("/").split("/")[1])
                    )
                    if not (allowed_claims or allowed_mm0_root or allowed_mm0_claim):
                        raise ValueError("proof package contains an unapproved directory")
                    continue
                regular_names.add(raw_name)
                expanded_size += member.file_size
                if member.file_size > 64 * 1024 * 1024 or expanded_size > 512 * 1024 * 1024:
                    raise ValueError("proof package exceeds its expanded-size limit")
            expected_claim_files = {
                path
                for finding in item["findings"]
                for path in (f"claims/{finding['id']}.json", f"claims/{finding['id']}.lean")
            }
            required_names = {"audit.json", "integrity.json"} | expected_claim_files
            mm0_names = {name for name in regular_names if name.startswith("mm0/")}
            for name in mm0_names:
                parts = name.split("/")
                if (
                    len(parts) != 3
                    or parts[0] != "mm0"
                    or not AUDIT_ID.fullmatch(parts[1])
                    or not (parts[2].endswith(".mm0") or parts[2].endswith(".mm1"))
                    or not AUDIT_ID.fullmatch(parts[2].rsplit(".", 1)[0])
                ):
                    raise ValueError("proof package contains an invalid MM0 attachment path")
            mm0_specs = {name for name in mm0_names if name.endswith(".mm0")}
            mm1_specs = {name[:-4] + ".mm1" for name in mm0_specs}
            if mm0_names != mm0_specs | mm1_specs:
                raise ValueError("proof package MM0 attachment pairs are incomplete")
            allowed_names = required_names | {"README.md"} | mm0_names
            missing_names = sorted(required_names - regular_names)
            if missing_names:
                raise ValueError(f"proof package is missing {', '.join(missing_names)}")
            if not regular_names.issubset(allowed_names):
                raise ValueError("proof package does not contain exactly the approved audit and claim files")
            if archive.getinfo("audit.json").file_size > 10 * 1024 * 1024:
                raise ValueError("proof package audit.json is too large to validate")
            if archive.getinfo("integrity.json").file_size > 1024 * 1024:
                raise ValueError("proof package integrity manifest is too large to validate")
            try:
                integrity = json.loads(archive.read("integrity.json"))
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                raise ValueError("proof package integrity.json is invalid") from error
            if not isinstance(integrity, dict) or integrity.get("schema_version") != INTEGRITY_SCHEMA_VERSION or integrity.get("algorithm") != "sha256" or not isinstance(integrity.get("files"), dict):
                raise ValueError("proof package integrity manifest has an incompatible schema")
            integrity_files = integrity["files"]
            if set(integrity_files) != regular_names - {"integrity.json"}:
                raise ValueError("proof package integrity inventory does not match its files")
            for name, expected_digest in integrity_files.items():
                if not isinstance(expected_digest, str) or not SHA256.fullmatch(expected_digest):
                    raise ValueError(f"proof package has an invalid integrity digest for {name}")
                if hashlib.sha256(archive.read(name)).hexdigest() != expected_digest:
                    raise ValueError(f"proof package integrity digest does not match {name}")
            package_audit = validate_audit_document(archive.read("audit.json"), item, lang)
            # Bind the published record to audit.json before consulting the
            # public analyzer allowlist. This keeps the reported error about
            # the actual broken binding when a record is tampered, while still
            # rejecting an unapproved analyzer before any formal checker runs.
            validate_source_analysis(
                package_audit.get("source_analysis"),
                item["id"],
                parse_time(item.get("published_at")),
                analyzer_registry_path=analyzer_registry_path,
                analyzer_repo_root=analyzer_repo_root,
            )
            package_claims = []
            for finding in item["findings"]:
                claim_json_path = f"claims/{finding['id']}.json"
                claim_lean_path = f"claims/{finding['id']}.lean"
                for claim_path in (claim_json_path, claim_lean_path):
                    if claim_path not in names:
                        raise ValueError(f"proof package is missing {claim_path}")
                    if archive.getinfo(claim_path).file_size <= 0:
                        raise ValueError(f"proof package contains an empty {claim_path}")
                if archive.getinfo(claim_json_path).file_size > 10 * 1024 * 1024:
                    raise ValueError(f"claim {finding['id']} JSON is too large to validate")
                package_claims.append(validate_claim_document(archive.read(claim_json_path), finding, {source["id"] for source in item["sources"]}))
            input_digest, output_digest = source_analysis_digests(package_audit, package_claims)
            analysis = package_audit.get("source_analysis", {})
            if input_digest != analysis.get("input_sha256"):
                raise ValueError("source-analysis input digest does not match packaged passages and premises")
            if output_digest != analysis.get("output_sha256"):
                raise ValueError("source-analysis output digest does not match packaged assessments and reasons")
            report = run_formal_verifier(
                snapshot_path,
                package["sha256"],
                item,
                package_claims,
                report_cache=report_cache,
                expected_mm0_checks=len(mm0_specs),
                expected_mm0_paths=mm0_names,
                require_verifier_provenance=require_verifier_provenance,
            )
        if requested_archive_path.is_symlink():
            raise ValueError("proof package path changed during verification")
        try:
            current_archive_path = requested_archive_path.resolve(strict=True)
            current_archive_bytes = current_archive_path.read_bytes()
        except OSError as error:
            raise ValueError("proof package became unavailable during verification") from error
        if (
            current_archive_path != archive_path
            or not current_archive_path.is_file()
            or len(current_archive_bytes) != package["size_bytes"]
            or hashlib.sha256(current_archive_bytes).hexdigest() != archive_digest
        ):
            raise ValueError("proof package changed during verification")
    except zipfile.BadZipFile as error:
        raise ValueError("proof package is not a valid ZIP archive") from error
    finally:
        try:
            snapshot_path.unlink()
        except FileNotFoundError:
            pass
    return href, report


def validate_work_coverage_consistency(items: list[dict], dataset_name: str) -> None:
    work_maps: dict[str, tuple] = {}
    for item in items:
        coverage = item["coverage"]
        snapshot = (
            coverage["work_title"],
            coverage["inventory_complete"],
            tuple(coverage["inventory_source_ids"]),
            coverage["units"],
        )
        previous = work_maps.setdefault(coverage["work_id"], snapshot)
        if previous != snapshot:
            raise ValueError(f"{dataset_name}: coverage map differs between audit entries for work {coverage['work_id']}")


def read_dataset(
    path: Path,
    base: str,
    report_cache: dict[tuple[str, str], dict] | None = None,
    *,
    analyzer_registry_path: Path | str | None = None,
    analyzer_repo_root: Path | str | None = None,
    require_verifier_provenance: bool = True,
) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 2 or not isinstance(data.get("items"), list):
        raise ValueError(f"{path.name}: unsupported schema")
    data["_generated"] = parse_time(data.get("generated_at"))
    seen: set[str] = set()
    for item in data["items"]:
        if not isinstance(item, dict) or not AUDIT_ID.fullmatch(str(item.get("id", ""))):
            raise ValueError(f"{path.name}: invalid audit ID")
        if item["id"] in seen:
            raise ValueError(f"{path.name}: duplicate audit ID")
        seen.add(item["id"])
        published_at = parse_time(item.get("published_at"))
        if published_at > data["_generated"]:
            raise ValueError(f"{item['id']}: publication time is later than the feed build time")
        for field in ("title", "author", "work", "summary"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"{item['id']}: missing {field}")
        if item.get("material_claim_inventory_complete") is not True:
            raise ValueError(f"{item['id']}: material-claim inventory needs an explicit editor attestation")
        if not isinstance(item.get("topics"), list) or not all(isinstance(t, str) and t.strip() for t in item["topics"]):
            raise ValueError(f"{item['id']}: invalid topics")
        notice = item.get("source_notice")
        if notice != SOURCE_NOTICE:
            raise ValueError(f"{item['id']}: source notice does not match required bilingual text")
        findings = item.get("findings")
        if not isinstance(findings, list) or not findings:
            raise ValueError(f"{item['id']}: no verified findings")
        finding_ids: set[str] = set()
        for finding in findings:
            if not isinstance(finding, dict) or not CLAIM_ID.fullmatch(str(finding.get("id", ""))):
                raise ValueError(f"{item['id']}: invalid claim ID")
            if finding["id"] in finding_ids:
                raise ValueError(f"{item['id']}: duplicate claim ID")
            finding_ids.add(finding["id"])
            check_status(finding.get("status"))
            validate_first_issue(finding, item["id"])
            if finding.get("claim_type") not in CLAIM_TYPES:
                raise ValueError(f"{item['id']}: missing or unsupported claim type")
            summary = finding.get("summary")
            if not isinstance(summary, dict) or any(not isinstance(summary.get(lang), str) or not summary[lang].strip() for lang in ("en", "he")):
                raise ValueError(f"{item['id']}: incomplete bilingual finding summary")
        sources = item.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ValueError(f"{item['id']}: no source links")
        source_ids: set[str] = set()
        sources_by_queue_source_id: dict[str, dict] = {}
        for source in sources:
            if not isinstance(source, dict) or set(source) - {"id", "title", "url", "reference", "queue_source_id", "contributors"}:
                raise ValueError(f"{item['id']}: invalid source fields")
            if not isinstance(source.get("id"), str) or not AUDIT_ID.fullmatch(source["id"]) or source["id"] in source_ids or not isinstance(source.get("title"), str) or not source["title"].strip():
                raise ValueError(f"{item['id']}: invalid source title")
            source_ids.add(source["id"])
            if "queue_source_id" in source:
                queue_source_id = source["queue_source_id"]
                if not isinstance(queue_source_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", queue_source_id) or queue_source_id in sources_by_queue_source_id:
                    raise ValueError(f"{item['id']}: invalid or duplicate citation queue source ID")
                sources_by_queue_source_id[queue_source_id] = source
            check_url(source.get("url"), base, local_ok=False)
            if "reference" in source and not isinstance(source["reference"], str):
                raise ValueError(f"{item['id']}: invalid source reference")
            contributors = source.get("contributors")
            if not isinstance(contributors, list) or not contributors:
                raise ValueError(f"{item['id']}: source needs typed contributor evidence")
            for contributor in contributors:
                if not isinstance(contributor, dict) or set(contributor) != {
                    "name", "role", "entity_kind", "evidence_url", "byline_evidence", "state"
                }:
                    raise ValueError(f"{item['id']}: source has an invalid typed contributor")
                if not isinstance(contributor.get("name"), str) or not contributor["name"].strip() or len(contributor["name"]) > 512:
                    raise ValueError(f"{item['id']}: invalid contributor name")
                role = contributor.get("role")
                entity_kind = contributor.get("entity_kind")
                state = contributor.get("state")
                if not isinstance(role, str) or role not in CONTRIBUTOR_ROLES or not isinstance(entity_kind, str) or entity_kind not in CONTRIBUTOR_ENTITY_KINDS or not isinstance(state, str) or state not in CONTRIBUTOR_STATES:
                    raise ValueError(f"{item['id']}: invalid contributor role, entity kind or evidence state")
                if not isinstance(contributor.get("byline_evidence"), str) or not contributor["byline_evidence"].strip():
                    raise ValueError(f"{item['id']}: contributor byline evidence must be non-empty text")
                check_url(contributor.get("evidence_url"), base, local_ok=False)
        validate_coverage(item.get("coverage"), item["id"], source_ids)
        for unit in item["coverage"]["units"]:
            if unit.get("source_id") is not None and unit["source_id"] not in sources_by_queue_source_id:
                raise ValueError(f"{item['id']}: coverage source ID does not resolve to a source citation queue_source_id")
        validate_source_analysis(
            item.get("source_analysis"),
            item["id"],
            published_at,
            analyzer_registry_path=analyzer_registry_path,
            analyzer_repo_root=analyzer_repo_root,
            require_registry_approval=False,
        )
        package = item.get("package")
        if not isinstance(package, dict) or not SHA256.fullmatch(str(package.get("sha256", ""))):
            raise ValueError(f"{item['id']}: invalid archive checksum")
        try:
            lang = "he" if path.name == "audits-he.json" else "en"
            package["_href"], item["_formal_verification"] = verify_package(
                package,
                item,
                lang,
                base,
                path.parent,
                report_cache,
                analyzer_registry_path=analyzer_registry_path,
                analyzer_repo_root=analyzer_repo_root,
                require_verifier_provenance=require_verifier_provenance,
            )
        except (OSError, ValueError) as error:
            raise ValueError(f"{item['id']}: {error}") from error
    validate_work_coverage_consistency(data["items"], path.name)
    return data


def parity(english: dict, hebrew: dict) -> None:
    if parse_time(english.get("generated_at")) != parse_time(hebrew.get("generated_at")):
        raise ValueError("English and Hebrew feeds have different build timestamps")
    en = {item["id"]: item for item in english["items"]}
    he = {item["id"]: item for item in hebrew["items"]}
    if en.keys() != he.keys():
        raise ValueError("English and Hebrew feeds contain different audits")
    for audit_id, item in en.items():
        other = he[audit_id]
        for field in ("published_at", "package", "source_notice", "coverage", "source_analysis", "material_claim_inventory_complete"):
            if item.get(field) != other.get(field):
                raise ValueError(f"{audit_id}: {field} differs across languages")
        en_findings = [(f["id"], f["status"], f["claim_type"], f.get("first_issue_link_id"), f.get("first_issue_summary")) for f in item["findings"]]
        he_findings = [(f["id"], f["status"], f["claim_type"], f.get("first_issue_link_id"), f.get("first_issue_summary")) for f in other["findings"]]
        if en_findings != he_findings:
            raise ValueError(f"{audit_id}: claim IDs, statuses or types differ across languages")
        en_sources = [(s["id"], s["title"], s["url"], s.get("reference"), s["contributors"]) for s in item["sources"]]
        he_sources = [(s["id"], s["title"], s["url"], s.get("reference"), s["contributors"]) for s in other["sources"]]
        if en_sources != he_sources:
            raise ValueError(f"{audit_id}: source links differ across languages")


def validate_queue_reconciliation(english: dict, queue_data: object) -> None:
    if not isinstance(queue_data, dict) or queue_data.get("schema_version") != 2 or not isinstance(queue_data.get("issues"), list):
        raise ValueError("review queue data has an incompatible schema")
    queue_units: dict[tuple[str, str], dict] = {}
    queue_inventories: dict[str, list[dict]] = {}
    issue_ids: set[str] = set()
    for issue in queue_data["issues"]:
        if (
            not isinstance(issue, dict)
            or not isinstance(issue.get("id"), str)
            or not AUDIT_ID.fullmatch(issue["id"])
            or issue["id"] in issue_ids
            or issue.get("inventory_complete") is not True
            or not isinstance(issue.get("units"), list)
            or not issue["units"]
        ):
            raise ValueError("review queue data contains an invalid or duplicate inventory")
        issue_ids.add(issue["id"])
        for field in ("title", "publisher", "issue_date_label", "inventory_basis", "queue_notice"):
            localized = issue.get(field)
            if not isinstance(localized, dict) or any(
                not isinstance(localized.get(language), str) or not localized[language].strip()
                for language in ("en", "he")
            ):
                raise ValueError(f"{issue['id']}: review queue {field} must be bilingual")
        check_url(issue.get("contents_url"), "https://human-slop-audit.invalid", local_ok=False)
        unit_ids: set[str] = set()
        inventory_units: list[dict] = []
        for unit in issue["units"]:
            if not isinstance(unit, dict) or not isinstance(unit.get("id"), str) or not AUDIT_ID.fullmatch(unit["id"]) or unit["id"] in unit_ids:
                raise ValueError(f"{issue['id']}: review queue contains an invalid or duplicate unit")
            unit_ids.add(unit["id"])
            unit_id = unit["id"]
            if not isinstance(unit.get("kind"), str) or unit["kind"] not in QUEUE_UNIT_KINDS:
                raise ValueError(f"{issue['id']}/{unit_id}: unsupported queue work-unit kind")
            title = unit.get("title")
            reason = unit.get("reason")
            if not isinstance(title, dict) or any(
                not isinstance(title.get(language), str) or not title[language].strip()
                for language in ("en", "he")
            ) or not isinstance(reason, dict) or any(
                not isinstance(reason.get(language), str) or not reason[language].strip()
                for language in ("en", "he")
            ):
                raise ValueError(f"{issue['id']}/{unit_id}: queue title and reason must be bilingual")
            check_url(unit.get("source_url"), "https://human-slop-audit.invalid", local_ok=False)
            if not isinstance(unit.get("status"), str) or unit["status"] not in UNIT_STATUSES:
                raise ValueError(f"{issue['id']}/{unit_id}: unsupported queue status")
            audit_id = unit.get("audit_id")
            if unit["status"] == "audited":
                if not isinstance(audit_id, str) or not AUDIT_ID.fullmatch(audit_id):
                    raise ValueError(f"{issue['id']}/{unit_id}: audited queue unit needs an audit ID")
            elif audit_id is not None:
                raise ValueError(f"{issue['id']}/{unit_id}: non-audited queue unit must not claim an audit ID")

            source_id = unit.get("source_id")
            if source_id is not None and (
                not isinstance(source_id, str)
                or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", source_id)
            ):
                raise ValueError(f"{issue['id']}/{unit_id}: invalid stable publisher source ID")
            if unit["kind"] in COMPLETE_QUEUE_WORK_KINDS and source_id is None:
                raise ValueError(f"{issue['id']}/{unit_id}: complete work unit needs an explicit source ID")
            source_url = urlsplit(unit["source_url"])
            query_id = parse_qs(source_url.query).get("id", [None])[0]
            if query_id is not None or (isinstance(source_id, str) and source_id.isdigit()):
                if query_id != source_id:
                    raise ValueError(f"{issue['id']}/{unit_id}: source ID does not match its publisher URL")

            contributors = unit.get("contributors")
            if not isinstance(contributors, list):
                raise ValueError(f"{issue['id']}/{unit_id}: typed contributors must be a list")
            eligible_author_names: set[str] = set()
            for contributor in contributors:
                if not isinstance(contributor, dict):
                    raise ValueError(f"{issue['id']}/{unit_id}: contributor must be an object")
                name = contributor.get("name")
                role = contributor.get("role")
                entity_kind = contributor.get("entity_kind")
                evidence_text = contributor.get("byline_evidence")
                state = contributor.get("state")
                if not isinstance(name, str) or not name.strip() or len(name) > 240:
                    raise ValueError(f"{issue['id']}/{unit_id}: invalid contributor name")
                if not isinstance(role, str) or role not in CONTRIBUTOR_ROLES or not isinstance(entity_kind, str) or entity_kind not in CONTRIBUTOR_ENTITY_KINDS or not isinstance(state, str) or state not in CONTRIBUTOR_STATES:
                    raise ValueError(f"{issue['id']}/{unit_id}: invalid contributor role, entity kind or evidence state")
                if not isinstance(evidence_text, str):
                    raise ValueError(f"{issue['id']}/{unit_id}: contributor byline evidence must be text")
                check_url(contributor.get("evidence_url"), "https://human-slop-audit.invalid", local_ok=False)
                if role == "author" and entity_kind in {"human", "institution"} and state == "publisher_page_checked" and evidence_text.strip():
                    eligible_author_names.add(name)
            if unit["status"] in {"queued", "audited"} and not eligible_author_names:
                raise ValueError(f"{issue['id']}/{unit_id}: queued or audited unit needs a publisher-checked human or institutional author")

            boundary = unit.get("boundary")
            if unit["kind"] in COMPLETE_QUEUE_WORK_KINDS and not isinstance(boundary, dict):
                raise ValueError(f"{issue['id']}/{unit_id}: complete work unit needs a checked boundary record")
            if boundary is not None:
                if not isinstance(boundary, dict) or not isinstance(boundary.get("kind"), str) or boundary["kind"] not in BOUNDARY_KINDS:
                    raise ValueError(f"{issue['id']}/{unit_id}: invalid unit boundary kind")
                description = boundary.get("description")
                if not isinstance(description, dict) or any(
                    not isinstance(description.get(language), str) or not description[language].strip()
                    for language in ("en", "he")
                ):
                    raise ValueError(f"{issue['id']}/{unit_id}: unit boundary description must be bilingual")
                boundary_state = boundary.get("state")
                if not isinstance(boundary_state, str) or boundary_state not in CONTRIBUTOR_STATES:
                    raise ValueError(f"{issue['id']}/{unit_id}: invalid unit boundary evidence state")
                if unit["kind"] in COMPLETE_QUEUE_WORK_KINDS and boundary_state != "publisher_page_checked":
                    raise ValueError(f"{issue['id']}/{unit_id}: complete unit boundary must be publisher-page-checked")
                check_url(boundary.get("evidence_url"), "https://human-slop-audit.invalid", local_ok=False)

            parent_id = unit.get("parent_id")
            if parent_id is not None and (not isinstance(parent_id, str) or not AUDIT_ID.fullmatch(parent_id)):
                raise ValueError(f"{issue['id']}/{unit_id}: invalid queue parent ID")
            queue_units[(issue["id"], unit["id"])] = unit
            inventory_units.append(unit)
        for unit in inventory_units:
            parent_id = unit.get("parent_id")
            if parent_id is None:
                continue
            parent = next((candidate for candidate in inventory_units if candidate["id"] == parent_id), None)
            if parent is None or parent is unit:
                raise ValueError(f"{issue['id']}/{unit['id']}: queue parent is missing or self-referential")
            if unit.get("source_id") is None or parent.get("source_id") is None or unit["source_id"] != parent["source_id"]:
                raise ValueError(f"{issue['id']}/{unit['id']}: split unit and parent must share explicit source IDs")
        completed: set[str] = set()
        for unit in inventory_units:
            chain: set[str] = set()
            current: dict | None = unit
            while current is not None and current["id"] not in completed:
                current_id = current["id"]
                if current_id in chain:
                    raise ValueError(f"{issue['id']}: queue parent links contain a cycle")
                chain.add(current_id)
                parent_id = current.get("parent_id")
                current = next((candidate for candidate in inventory_units if candidate["id"] == parent_id), None) if parent_id else None
            completed.update(chain)
        queue_inventories[issue["id"]] = inventory_units

    published = {item["id"]: item for item in english["items"]}
    referenced_units: set[tuple[str, str]] = set()
    for audit_id, item in published.items():
        reference = item["coverage"]["queue_ref"]
        inventory_id = reference["inventory_id"]
        key = (inventory_id, reference["unit_id"])
        unit = queue_units.get(key)
        if unit is None:
            raise ValueError(f"{audit_id}: queue reference does not resolve to a reviewed inventory unit")
        inventory_units = queue_inventories.get(inventory_id)
        coverage_units = item["coverage"]["units"]
        if inventory_units is None or [candidate["id"] for candidate in coverage_units] != [candidate["id"] for candidate in inventory_units]:
            raise ValueError(f"{audit_id}: coverage unit inventory does not match queue inventory {inventory_id}")
        for coverage_unit, queue_unit in zip(coverage_units, inventory_units, strict=True):
            for field in ("kind", "title", "status", "source_id", "parent_id", "boundary"):
                if coverage_unit.get(field) != queue_unit.get(field):
                    raise ValueError(
                        f"{audit_id}: coverage unit {coverage_unit['id']} {field} does not match queue inventory {inventory_id}"
                    )
        if unit["status"] != "audited" or unit.get("audit_id") != audit_id:
            raise ValueError(f"{audit_id}: the queue unit must be marked audited and name this audit")
        eligible_author_names = {
            contributor["name"]
            for contributor in unit["contributors"]
            if contributor["role"] == "author"
            and contributor["entity_kind"] in {"human", "institution"}
            and contributor["state"] == "publisher_page_checked"
        }
        if item.get("author") not in eligible_author_names:
            raise ValueError(f"{audit_id}: audit author does not match a checked queue contributor")
        citation_matches = [
            source for source in item["sources"]
            if source.get("queue_source_id") == unit.get("source_id")
        ]
        if len(citation_matches) != 1:
            raise ValueError(f"{audit_id}: queue source ID must resolve to exactly one audit citation")
        citation = citation_matches[0]
        if citation["contributors"] != unit["contributors"]:
            raise ValueError(f"{audit_id}: typed citation contributors do not match queue evidence")
        if key in referenced_units:
            raise ValueError(f"{audit_id}: more than one audit references the same queue unit")
        referenced_units.add(key)

    for key, unit in queue_units.items():
        if unit["status"] != "audited":
            continue
        item = published.get(unit["audit_id"])
        if item is None:
            raise ValueError(f"{key[0]}/{key[1]}: audited queue unit has no published audit record")
        reference = item["coverage"]["queue_ref"]
        if (reference["inventory_id"], reference["unit_id"]) != key:
            raise ValueError(f"{key[0]}/{key[1]}: queue unit points to an audit for another unit")


def item_link(base: str, audit_id: str, lang: str) -> str:
    return f"{base}/?lang={lang}#audit-{audit_id}"


def render(data: dict, lang: str, base: str) -> bytes:
    feed_path = "feed.xml" if lang == "en" else "feed-he.xml"
    channel = ET.Element("channel")
    ET.SubElement(channel, "title").text = "Human Slop Audit" if lang == "en" else "בדיקת הטיעון · Human Slop Audit"
    ET.SubElement(channel, "link").text = base
    ET.SubElement(channel, "description").text = (
        "The editorial target is a weekly digest. Published entries include a pinned automated source-analysis trace, checked formal results, cited links and downloadable proof packages. A metadata scan alone never creates an entry."
        if lang == "en" else "יעד העריכה הוא מהדורה שבועית. רשומות שפורסמו כוללות תיעוד של ניתוח מקורות אוטומטי ומוצמד, תוצאות פורמליות שנבדקו, קישורים מצוטטים וחבילות הוכחה להורדה. סריקת מטא־נתונים לבדה אינה יוצרת רשומה."
    )
    ET.SubElement(channel, "language").text = "en" if lang == "en" else "he"
    ET.SubElement(channel, "lastBuildDate").text = email.utils.format_datetime(data["_generated"], usegmt=True)
    self_link = ET.SubElement(channel, f"{{{ATOM}}}link")
    self_link.set("href", f"{base}/{feed_path}")
    self_link.set("rel", "self")
    self_link.set("type", "application/rss+xml")
    for item in sorted(data["items"], key=lambda x: (parse_time(x["published_at"]), x["id"]), reverse=True):
        entry = ET.SubElement(channel, "item")
        ET.SubElement(entry, "title").text = item["title"]
        ET.SubElement(entry, "link").text = item_link(base, item["id"], lang)
        identifier = ET.SubElement(entry, "guid")
        identifier.set("isPermaLink", "false")
        identifier.text = f"urn:halacha-audit:{item['id']}:{lang}"
        ET.SubElement(entry, "pubDate").text = email.utils.format_datetime(parse_time(item["published_at"]), usegmt=True)
        ET.SubElement(entry, f"{{{DC}}}creator").text = item["author"]
        coverage = item["coverage"]
        current_unit = next(unit for unit in coverage["units"] if unit["id"] == coverage["current_unit_id"])
        audited_count = sum(unit["status"] == "audited" for unit in coverage["units"])
        queued_count = sum(unit["status"] == "queued" for unit in coverage["units"])
        review_count = sum(unit["status"] == "in_review" for unit in coverage["units"])
        excluded_count = sum(unit["status"] == "excluded" for unit in coverage["units"])
        scope = f"{coverage['work_title'][lang]} · {UNIT_KIND_LABELS[current_unit['kind']][lang]}: {current_unit['title'][lang]}"
        queue = (
            f"Editor-supplied work map and unit statuses; inventory completeness is an editorial decision, and formal checks cover only claims submitted in this package: {audited_count}/{len(coverage['units'])} units marked audited; {queued_count} queued; {review_count} in review; {excluded_count} excluded."
            if lang == "en" else
            f"מפת החיבור ומצבי היחידות נמסרו בידי העורך; שלמות המלאי היא החלטה עריכתית, והבדיקה הפורמלית חלה רק על הטענות שנכללו בחבילה: {audited_count}/{len(coverage['units'])} יחידות סומנו כנבדקות; {queued_count} בתור; {review_count} בבדיקה; {excluded_count} הוחרגו."
        )
        source_analysis = item["source_analysis"]
        analysis_note = (
            f"Automated source analysis: {source_analysis['engine_id']} {source_analysis['engine_version']} · model {source_analysis['model_id']} · approved profile {source_analysis['approval_id']}. The package binds its inputs and reasons by SHA-256; this does not prove that a Hebrew or Aramaic reading is correct."
            if lang == "en" else
            f"ניתוח מקורות אוטומטי: {source_analysis['engine_id']} {source_analysis['engine_version']} · מודל {source_analysis['model_id']} · פרופיל מאושר {source_analysis['approval_id']}. החבילה קושרת את הקלט והנימוקים באמצעות SHA-256; אין בכך הוכחה שהקריאה בעברית או בארמית נכונה."
        )
        attachment_note = (
            f"Download verification: proof package SHA-256 {item['package']['sha256']}."
            if lang == "en" else
            f"אימות ההורדה: SHA-256 של חבילת ההוכחה {item['package']['sha256']}."
        )
        verification = item["_formal_verification"]
        versions = verification["tool_versions"]
        checker_digest = verification.get("_verified_checker_sha256", "not recorded")
        formal_note = (
            f"Formal replay passed for {verification['claims_checked']} claim(s): {verification['lean_checks']} Lean link checks, {verification['solver_checks']} cvc5 solver runs and {verification['mm0_checks']} MM0 reference-checker checks for the bounded conjunction fragment. Checker binary SHA-256: {checker_digest}. Toolchain: {versions['lean']}; {versions['lake']}; {versions['cvc5']}."
            if lang == "en" else
            f"הבדיקה הפורמלית החוזרת הצליחה עבור {verification['claims_checked']} טענות: {verification['lean_checks']} בדיקות חוליה ב-Lean, {verification['solver_checks']} הרצות cvc5 ו-{verification['mm0_checks']} בדיקות של ליבת MM0 עבור תחום מוגבל של צירופי AND. SHA-256 של קובץ המאמת: {checker_digest}. כלי הבדיקה: {versions['lean']}; {versions['lake']}; {versions['cvc5']}."
        )
        inventory_note = (
            "Material-claim inventory: editor attested complete. The verifier checks submitted claims only and cannot prove that none were omitted."
            if lang == "en" else
            "מלאי הטענות המהותיות: העורך הצהיר שהוא שלם. המאמת בודק רק את הטענות שהוגשו ואינו יכול להוכיח שלא הושמטה טענה."
        )
        attribution_notes = []
        for source in item["sources"]:
            contributors = "; ".join(
                f"{contributor['name']} ({CONTRIBUTOR_ROLE_LABELS[contributor['role']][lang]}, "
                f"{CONTRIBUTOR_ENTITY_LABELS[contributor['entity_kind']][lang]}, "
                f"{CONTRIBUTOR_STATE_LABELS[contributor['state']][lang]}): {contributor['evidence_url']}"
                for contributor in source["contributors"]
            )
            attribution_notes.append(
                f"Source attribution metadata for {source['title']}: {contributors}"
                if lang == "en" else
                f"מטא־נתוני ייחוס למקור {source['title']}: {contributors}"
            )
        description = [scope, queue, inventory_note, analysis_note, formal_note, attachment_note, *attribution_notes, item["summary"]]
        for finding in item["findings"]:
            description.append(f"[{CLAIM_TYPE_LABELS[finding['claim_type']][lang]} · {finding['id']}] {finding['summary'][lang]}")
            if finding["status"] in ISSUE_STATUSES:
                issue_label = ISSUE_LABELS[finding["status"]][lang]
                description.append(f"[{issue_label} · {finding['first_issue_link_id']}] {finding['first_issue_summary'][lang]}")
        description.append(item["source_notice"][lang])
        ET.SubElement(entry, "description").text = " ".join(description)
        categories = list(item["topics"]) + [current_unit["kind"].replace("_", " ")] + [finding["status"].replace("_", " ") for finding in item["findings"]] + [finding["claim_type"] for finding in item["findings"]]
        for category in dict.fromkeys(categories):
            ET.SubElement(entry, "category").text = category
        enclosure = ET.SubElement(entry, "enclosure")
        enclosure.set("url", item["package"]["_href"])
        enclosure.set("length", str(item["package"]["size_bytes"]))
        enclosure.set("type", "application/zip")
        for source in item["sources"]:
            element = ET.SubElement(entry, "source")
            element.set("url", check_url(source["url"], base, local_ok=False))
            element.text = source["title"]
    rss = ET.Element("rss", {"version": "2.0"})
    rss.append(channel)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def build(
    dist: Path,
    base_url: str,
    *,
    analyzer_registry_path: Path | str | None = None,
    analyzer_repo_root: Path | str | None = None,
    require_verifier_provenance: bool = True,
) -> tuple[bytes, bytes]:
    parsed = urlsplit(base_url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username is not None or parsed.password is not None or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("base URL must be a site-root HTTPS origin without credentials, query, or fragment")
    base = f"https://{parsed.netloc}"
    registry_path = ANALYZER_REGISTRY if analyzer_registry_path is None else analyzer_registry_path
    registry_root = REPO_ROOT if analyzer_repo_root is None else analyzer_repo_root
    load_approved_analyzers(registry_path, registry_root)
    report_cache: dict[tuple[str, str], dict] = {}
    english = read_dataset(
        dist / "audits-en.json",
        base,
        report_cache,
        analyzer_registry_path=registry_path,
        analyzer_repo_root=registry_root,
        require_verifier_provenance=require_verifier_provenance,
    )
    hebrew = read_dataset(
        dist / "audits-he.json",
        base,
        report_cache,
        analyzer_registry_path=registry_path,
        analyzer_repo_root=registry_root,
        require_verifier_provenance=require_verifier_provenance,
    )
    parity(english, hebrew)
    try:
        queue_data = json.loads((dist / "review-queue.json").read_text(encoding="utf-8"))
    except OSError as error:
        raise ValueError(f"review queue data is unavailable: {error}") from error
    validate_queue_reconciliation(english, queue_data)
    feeds = render(english, "en", base), render(hebrew, "he", base)
    try:
        for content in feeds:
            ET.fromstring(content)
    except ET.ParseError as error:
        raise ValueError(f"rendered RSS feed contains invalid XML: {error}") from error
    return feeds


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="Published Site root, for example https://human-slop-audit.example.site")
    parser.add_argument("--dist", type=Path, default=DIST, help="Site static output directory")
    parser.add_argument("--check", action="store_true", help="Validate JSON, feeds and cross-language package parity without writing")
    args = parser.parse_args()
    try:
        feeds = build(
            args.dist,
            args.base_url,
            require_verifier_provenance=True,
        )
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))
    if args.check:
        for name, content in zip(("feed.xml", "feed-he.xml"), feeds, strict=True):
            ET.fromstring(content)
            path = args.dist / name
            if not path.exists() or path.read_bytes() != content:
                parser.error(f"{name} differs from the deterministic feed generated from audit data")
            print(f"OK {name}: valid RSS 2.0, parity checked")
        return 0
    for name, content in zip(("feed.xml", "feed-he.xml"), feeds, strict=True):
        path = args.dist / name
        path.write_bytes(content)
        print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
