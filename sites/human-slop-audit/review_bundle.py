"""Validation for coordinator-assigned, authenticated human review bundles.

The reviewer registry is caller-supplied and trusted only when its canonical
SHA-256 matches an externally pinned digest. This module embeds no reviewer
identity or signing-key material.
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
import hashlib
import hmac
import json
from pathlib import Path
import re
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator, FormatChecker


STAGES = ("source_review", "adversarial_review", "adjudication")
COORDINATOR_ROLE = "coordinator"
_TERMINAL_ISSUE_STATUSES = {"accepted", "rejected", "partially_accepted"}
_BLOCKING_ADJUDICATION_STATUSES = {"not_confirmed", "unresolved", "escalated"}
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
_PRINCIPAL_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?"
    r"(?:Z|[+-]\d{2}:\d{2})$"
)
_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "claim-review-bundle-v1.schema.json"
_SCHEMA = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
Draft202012Validator.check_schema(_SCHEMA)
_SCHEMA_VALIDATOR = Draft202012Validator(_SCHEMA, format_checker=FormatChecker())


def canonical_json_bytes(document: Any) -> bytes:
    """Return the protocol's canonical UTF-8 JSON representation."""

    try:
        return json.dumps(
            document,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError, RecursionError) as exc:
        raise ValueError("document is not representable as canonical JSON") from exc


def _digest(document: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(document)).hexdigest()


def _fail(message: str) -> None:
    raise ValueError(message)


def _validate_schema(document: Any, context: str) -> None:
    errors = sorted(
        _SCHEMA_VALIDATOR.iter_errors(document),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    if errors:
        error = errors[0]
        if error.validator == "oneOf" and error.context:
            leaves: list[Any] = []

            def collect(current: Any) -> None:
                if current.context:
                    for child in current.context:
                        collect(child)
                else:
                    leaves.append(current)

            collect(error)
            if leaves:
                error = max(
                    leaves,
                    key=lambda item: (
                        len(item.absolute_path),
                        tuple(str(part) for part in item.absolute_path),
                    ),
                )
        path = "/".join(str(part) for part in error.absolute_path) or "$"
        _fail(f"{context} does not match review schema at {path}: {error.message}")


def _require_text(value: Any, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{context} must be a non-empty string")
    return value


def _require_id(value: Any, context: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        _fail(f"{context} must be a lowercase protocol id")
    return value


def _require_principal_id(value: Any, context: str) -> str:
    if not isinstance(value, str) or not _PRINCIPAL_RE.fullmatch(value):
        _fail(f"{context} must be a lowercase principal id")
    return value


def _require_sha256(value: Any, context: str) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        _fail(f"{context} must be a lowercase SHA-256 digest")
    return value


def _parse_timestamp(value: Any, context: str) -> datetime:
    if not isinstance(value, str) or not _TIMESTAMP_RE.fullmatch(value):
        _fail(f"{context} must be an RFC 3339 timestamp with an explicit timezone")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"{context} is not a valid timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        _fail(f"{context} must include an explicit timezone")
    return parsed


def _decode_signature(value: Any, context: str) -> bytes:
    if not isinstance(value, str):
        _fail(f"{context} must be base64 text")
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"{context} must be valid base64") from exc
    if len(raw) != 64 or base64.b64encode(raw).decode("ascii") != value:
        _fail(f"{context} must be a canonical 64-byte Ed25519 signature")
    return raw


def _validate_registry(registry: Any, expected_registry_sha256: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(expected_registry_sha256, str) or not _SHA256_RE.fullmatch(
        expected_registry_sha256
    ):
        _fail("expected registry SHA-256 digest is required")
    actual = _digest(registry)
    if not hmac.compare_digest(actual, expected_registry_sha256):
        _fail("trusted registry digest does not match the caller-supplied digest")
    _validate_schema(registry, "trusted registry")

    principals = registry["principals"]
    public_key_owners: dict[str, str] = {}
    for principal, entry in principals.items():
        _require_principal_id(principal, "registry principal")
        public_key = entry["public_key"]
        owner = public_key_owners.get(public_key)
        if owner is not None:
            _fail(
                f"registry public key is assigned to multiple principals ({owner!r}, {principal!r})"
            )
        public_key_owners[public_key] = principal
    return principals


def _registered_key(
    principals: dict[str, dict[str, Any]], principal: Any, role: str, context: str
) -> Ed25519PublicKey:
    _require_principal_id(principal, f"{context} principal")
    entry = principals.get(principal)
    if entry is None:
        _fail(f"{context} principal is not in the trusted registry")
    if not entry["active"]:
        _fail(f"{context} principal is inactive")
    if role not in entry["roles"]:
        _fail(f"{context} principal is not authorized for role {role!r}")
    try:
        return Ed25519PublicKey.from_public_bytes(bytes.fromhex(entry["public_key"]))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{context} principal has an invalid Ed25519 public key") from exc


def _verify_signature(
    principals: dict[str, dict[str, Any]],
    principal: Any,
    role: str,
    payload: dict[str, Any],
    signature: Any,
    context: str,
) -> None:
    key = _registered_key(principals, principal, role, context)
    raw_signature = _decode_signature(signature, f"{context} signature")
    try:
        key.verify(raw_signature, canonical_json_bytes(payload))
    except InvalidSignature as exc:
        raise ValueError(f"{context} signature is invalid") from exc


def _require_signed_envelope(value: Any, context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(f"{context} must be an object")
    if set(value) != {"payload", "signature"}:
        _fail(f"{context} must contain exactly payload and signature")
    return value


def _validate_assignment(
    assignment: Any,
    principals: dict[str, dict[str, Any]],
    expected_finding_ids: set[str],
) -> tuple[str, str, str, str]:
    finding_id = _require_id(assignment["finding_id"], "assignment finding_id")
    stage = assignment["stage"]
    role = assignment["role"]
    if finding_id not in expected_finding_ids:
        _fail(f"assignment references unexpected finding {finding_id!r}")
    if stage not in STAGES:
        _fail(f"assignment has unknown stage {stage!r}")
    if role != stage:
        _fail("assignment role must exactly match its review stage")
    principal = assignment["principal"]
    _registered_key(principals, principal, role, "assignment")
    return finding_id, stage, principal, assignment["assignment_id"]


def validate_review_bundle(
    bundle: dict,
    registry: dict,
    *,
    expected_registry_sha256: str | None = None,
    audit_id: str,
    package_sha256: str,
    finding_ids: list[str],
    issue_ids_by_finding: dict[str, list[str]] | None = None,
) -> None:
    """Validate signatures, assignments, issue coverage, and release decisions.

    ``expected_registry_sha256`` must come from a protected caller-side trust
    root. Ed25519 signatures cover each payload only. Assignment and submission
    reference digests cover the canonical full signed envelope.
    """

    principals = _validate_registry(registry, expected_registry_sha256)
    _validate_schema(bundle, "review bundle")
    audit_id = _require_id(audit_id, "audit_id")
    package_sha256 = _require_sha256(package_sha256, "package_sha256")
    if not isinstance(finding_ids, list) or not finding_ids:
        _fail("finding_ids must be a non-empty list")
    normalized_finding_ids = [_require_id(value, "finding id") for value in finding_ids]
    if len(set(normalized_finding_ids)) != len(normalized_finding_ids):
        _fail("finding_ids must not contain duplicates")
    expected_findings = set(normalized_finding_ids)

    if not isinstance(issue_ids_by_finding, dict) or set(issue_ids_by_finding) != expected_findings:
        _fail("issue_ids_by_finding must map every requested finding id exactly once")
    package_issues: dict[str, set[str]] = {}
    for finding_id in normalized_finding_ids:
        issue_ids = issue_ids_by_finding[finding_id]
        if not isinstance(issue_ids, list):
            _fail(f"package issue ids for finding {finding_id!r} must be a list")
        checked = [_require_id(value, "package issue id") for value in issue_ids]
        if len(set(checked)) != len(checked):
            _fail(f"package issue ids for finding {finding_id!r} must not contain duplicates")
        package_issues[finding_id] = set(checked)

    if bundle["reviewer_registry_sha256"] != expected_registry_sha256:
        _fail("review bundle registry digest does not match the caller-supplied digest")
    manifest_envelope = bundle["assignment_manifest"]
    manifest = manifest_envelope["payload"]
    if manifest["audit_id"] != audit_id:
        _fail("assignment manifest audit_id does not match the requested audit")
    if manifest["package_sha256"] != package_sha256:
        _fail("assignment manifest package digest does not match the requested package")
    if manifest["reviewer_registry_sha256"] != expected_registry_sha256:
        _fail("assignment manifest registry digest does not match the caller-supplied digest")
    issued_at = _parse_timestamp(manifest["issued_at"], "assignment manifest issued_at")
    coordinator = manifest["coordinator"]
    _registered_key(principals, coordinator, COORDINATOR_ROLE, "assignment manifest")
    _verify_signature(
        principals,
        coordinator,
        COORDINATOR_ROLE,
        manifest,
        manifest_envelope["signature"],
        "assignment manifest",
    )

    assignment_map: dict[tuple[str, str], dict[str, Any]] = {}
    assignment_ids: set[str] = set()
    reviewers_by_finding: dict[str, set[str]] = {
        finding_id: set() for finding_id in normalized_finding_ids
    }
    for assignment in manifest["assignments"]:
        finding_id, stage, principal, assignment_id = _validate_assignment(
            assignment, principals, expected_findings
        )
        slot = (finding_id, stage)
        if slot in assignment_map:
            _fail("assignment manifest has more than one assignment for a finding stage")
        if assignment_id in assignment_ids:
            _fail("assignment_id values must be unique")
        assignment_ids.add(assignment_id)
        assignment_map[slot] = assignment
        reviewers_by_finding[finding_id].add(principal)
    expected_slots = {
        (finding_id, stage) for finding_id in normalized_finding_ids for stage in STAGES
    }
    if set(assignment_map) != expected_slots:
        _fail("assignment manifest must assign exactly one reviewer to every finding stage")
    if any(len(reviewers) != len(STAGES) for reviewers in reviewers_by_finding.values()):
        _fail("each finding requires three distinct reviewer principals")
    if any(assignment["principal"] == coordinator for assignment in assignment_map.values()):
        _fail("coordinator principal must be independent from every assigned reviewer")

    assignment_manifest_sha256 = _digest(manifest_envelope)
    seen_slots: set[tuple[str, str]] = set()
    submission_ids: set[str] = set()
    submission_digests: dict[tuple[str, str], str] = {}
    raised_by_finding: dict[str, set[str]] = {
        finding_id: set() for finding_id in normalized_finding_ids
    }
    raised_by_stage: dict[str, dict[str, set[str]]] = {
        finding_id: {"source_review": set(), "adversarial_review": set()}
        for finding_id in normalized_finding_ids
    }
    adjudication_resolutions: dict[str, dict[str, dict[str, str]]] = {}
    for submission_envelope in bundle["submissions"]:
        payload = submission_envelope["payload"]
        finding_id = payload["finding_id"]
        stage = payload["stage"]
        if finding_id not in expected_findings:
            _fail(f"submission references unexpected finding {finding_id!r}")
        slot = (finding_id, stage)
        assignment = assignment_map.get(slot)
        if assignment is None:
            _fail("submission has no matching signed assignment")
        if slot in seen_slots:
            _fail("review bundle has more than one submission for a finding stage")
        seen_slots.add(slot)
        submission_id = payload["submission_id"]
        if submission_id in submission_ids:
            _fail("submission_id values must be unique")
        submission_ids.add(submission_id)
        if payload["audit_id"] != audit_id:
            _fail("submission audit_id does not match the requested audit")
        if payload["package_sha256"] != package_sha256:
            _fail("submission package digest does not match the requested package")
        if payload["reviewer_registry_sha256"] != expected_registry_sha256:
            _fail("submission is not bound to the trusted registry digest")
        if payload["assignment_manifest_sha256"] != assignment_manifest_sha256:
            _fail("submission is not bound to the signed assignment manifest digest")
        if (
            payload["assignment_id"] != assignment["assignment_id"]
            or payload["role"] != assignment["role"]
            or payload["principal"] != assignment["principal"]
        ):
            _fail("submission reviewer and role do not match the signed assignment")
        if payload["role"] != stage:
            _fail("submission role must exactly match its review stage")
        submitted_at = _parse_timestamp(payload["submitted_at"], "submission submitted_at")
        if submitted_at < issued_at:
            _fail("submission timestamp predates the signed assignment manifest")
        _verify_signature(
            principals,
            payload["principal"],
            payload["role"],
            payload,
            submission_envelope["signature"],
            f"{stage} submission for {finding_id!r}",
        )
        submission_digests[slot] = _digest(submission_envelope)
        if stage in {"source_review", "adversarial_review"}:
            raised = set(payload["raised_issue_ids"])
            raised_by_stage[finding_id][stage] = raised
            raised_by_finding[finding_id].update(raised)
        else:
            if payload["decision"] in _BLOCKING_ADJUDICATION_STATUSES:
                _fail(f"adjudication decision {payload['decision']!r} blocks release")
            resolution_ids = [resolution["issue_id"] for resolution in payload["issue_resolutions"]]
            if len(set(resolution_ids)) != len(resolution_ids):
                _fail("adjudication issue_resolutions contain duplicate issue ids")
            adjudication_resolutions[finding_id] = {
                resolution["issue_id"]: resolution
                for resolution in payload["issue_resolutions"]
            }

    if seen_slots != expected_slots:
        _fail("review bundle must contain exactly one signed submission for every assigned stage")
    for finding_id in normalized_finding_ids:
        overlap = (
            raised_by_stage[finding_id]["source_review"]
            & raised_by_stage[finding_id]["adversarial_review"]
        )
        if overlap:
            _fail(
                f"finding {finding_id!r} has issue ids raised by both source and adversarial reviewers"
            )
        required_issues = package_issues[finding_id] | raised_by_finding[finding_id]
        resolutions = adjudication_resolutions.get(finding_id)
        if resolutions is None:
            _fail(f"finding {finding_id!r} has no signed adjudication")
        if set(resolutions) != required_issues:
            _fail(
                f"adjudication for finding {finding_id!r} must explicitly resolve every package or raised issue"
            )
        source_digest = submission_digests[(finding_id, "source_review")]
        adversarial_digest = submission_digests[(finding_id, "adversarial_review")]
        for issue_id, resolution in resolutions.items():
            if resolution["status"] not in _TERMINAL_ISSUE_STATUSES:
                _fail(f"adjudication for finding {finding_id!r} has a non-terminal issue disposition")
            if resolution["source_submission_sha256"] != source_digest:
                _fail(f"issue {issue_id!r} does not reference the exact source review submission")
            if resolution["adversarial_submission_sha256"] != adversarial_digest:
                _fail(f"issue {issue_id!r} does not reference the exact adversarial review submission")
