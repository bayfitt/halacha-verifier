"""Canonical Ed25519 signatures and pinned reviewer-key trust bundles.

This module verifies that a registered pseudonymous principal signed a JSON
document and is authorized for the requested review role.  It does not prove
the real-world identity, qualifications, or independence of that principal.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


TRUST_BUNDLE_KEYS = frozenset({"schema_version", "keys"})
TRUST_KEY_KEYS = frozenset(
    {"key_id", "principal_id", "public_key_base64", "roles", "status"}
)
SIGNATURE_KEYS = frozenset({"algorithm", "key_id", "value_base64"})
KNOWN_ROLES = frozenset(
    {"source_language_reader", "formal_methods_reviewer"}
)
_STABLE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _strict_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON numeric constant is not allowed: {value}")


def _check_json_value(value: Any, where: str = "document") -> None:
    """Reject Python-only values before json.dumps can coerce them."""
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError(f"{where} contains a non-finite number")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _check_json_value(item, f"{where}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{where} contains a non-string object key")
            _check_json_value(item, f"{where}.{key}")
        return
    raise ValueError(f"{where} contains a value that is not JSON-compatible")


def canonical_payload_bytes(document: Any) -> bytes:
    """Return deterministic UTF-8 JSON bytes with its top-level signature removed.

    Object keys are sorted recursively, arrays keep their order, Unicode is
    emitted directly as UTF-8, and non-finite numbers are rejected.
    """
    if not isinstance(document, dict):
        raise ValueError("signed document must be a JSON object")
    payload = dict(document)
    payload.pop("signature", None)
    _check_json_value(payload)
    try:
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        return encoded.encode("utf-8", errors="strict")
    except (TypeError, ValueError, UnicodeEncodeError, OverflowError, RecursionError) as exc:
        raise ValueError(f"document cannot be canonicalized as JSON: {exc}") from exc


def _validate_identifier(value: Any, pattern: re.Pattern[str], label: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise ValueError(f"{label} must be a valid non-empty identifier")
    return value


def _decode_canonical_base64(value: Any, *, label: str, expected_length: int) -> bytes:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a base64 string")
    try:
        decoded = base64.b64decode(value.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
        raise ValueError(f"{label} is not valid RFC 4648 base64") from exc
    if base64.b64encode(decoded).decode("ascii") != value:
        raise ValueError(f"{label} is not canonical padded RFC 4648 base64")
    if len(decoded) != expected_length:
        raise ValueError(f"{label} must decode to exactly {expected_length} bytes")
    return decoded


def _validate_trust_bundle(bundle: Any) -> dict[str, Any]:
    if not isinstance(bundle, dict):
        raise ValueError("trust bundle must be a JSON object")
    if set(bundle) != TRUST_BUNDLE_KEYS:
        raise ValueError("trust bundle must contain exactly schema_version and keys")
    if type(bundle["schema_version"]) is not int or bundle["schema_version"] != 1:
        raise ValueError("trust bundle schema_version must be integer 1")
    entries = bundle["keys"]
    if not isinstance(entries, list):
        raise ValueError("trust bundle keys must be an array")

    validated_entries: list[dict[str, Any]] = []
    seen_key_ids: set[str] = set()
    public_key_principals: dict[bytes, str] = {}
    active_principals: set[str] = set()
    for index, entry in enumerate(entries):
        where = f"trust bundle keys[{index}]"
        if not isinstance(entry, dict) or set(entry) != TRUST_KEY_KEYS:
            raise ValueError(
                f"{where} must contain exactly key_id, principal_id, "
                "public_key_base64, roles, and status"
            )

        key_id = _validate_identifier(entry["key_id"], _STABLE_ID, f"{where}.key_id")
        principal_id = _validate_identifier(
            entry["principal_id"], _STABLE_ID, f"{where}.principal_id"
        )
        if key_id in seen_key_ids:
            raise ValueError(f"duplicate trust-bundle key_id: {key_id!r}")
        seen_key_ids.add(key_id)

        public_key = _decode_canonical_base64(
            entry["public_key_base64"],
            label=f"{where}.public_key_base64",
            expected_length=32,
        )
        previous_principal = public_key_principals.get(public_key)
        if previous_principal is not None and previous_principal != principal_id:
            raise ValueError(
                "the same Ed25519 public key cannot be assigned to different principals"
            )
        public_key_principals[public_key] = principal_id

        roles = entry["roles"]
        if not isinstance(roles, list) or not roles:
            raise ValueError(f"{where}.roles must be a non-empty array")
        if any(not isinstance(role, str) or role not in KNOWN_ROLES for role in roles):
            raise ValueError(f"{where}.roles contains an unknown role")
        if len(set(roles)) != len(roles):
            raise ValueError(f"{where}.roles contains duplicate roles")

        status = entry["status"]
        if not isinstance(status, str) or status not in {"active", "revoked"}:
            raise ValueError(f"{where}.status must be active or revoked")
        if status == "active":
            if principal_id in active_principals:
                raise ValueError(
                    "trust bundle must not contain multiple active keys for principal "
                    f"{principal_id!r}"
                )
            active_principals.add(principal_id)

        validated_entries.append(
            {
                "key_id": key_id,
                "principal_id": principal_id,
                "public_key_base64": entry["public_key_base64"],
                "roles": list(roles),
                "status": status,
            }
        )
    return {"schema_version": 1, "keys": validated_entries}


def load_trust_bundle(path: str | Path, expected_sha256: str) -> dict[str, Any]:
    """Load and validate a trust bundle whose exact file bytes are pinned."""
    if not isinstance(expected_sha256, str) or _SHA256.fullmatch(expected_sha256) is None:
        raise ValueError("expected_sha256 must be 64 lowercase hexadecimal characters")
    bundle_path = Path(path)
    try:
        raw = bundle_path.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read trust bundle {bundle_path}: {exc}") from exc
    actual_sha256 = hashlib.sha256(raw).hexdigest()
    if actual_sha256 != expected_sha256:
        raise ValueError(
            "trust bundle SHA-256 mismatch: "
            f"expected {expected_sha256}, got {actual_sha256}"
        )
    try:
        text = raw.decode("utf-8", errors="strict")
        parsed = json.loads(
            text,
            object_pairs_hook=_strict_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise ValueError(f"trust bundle is not strict UTF-8 JSON: {exc}") from exc
    return _validate_trust_bundle(parsed)


def verify_signed_document(
    document: Any,
    trust_bundle: Any,
    expected_principal_id: str,
    expected_role: str,
) -> bool:
    """Verify one Ed25519 document against the pinned bundle's parsed entries.

    The signed document must carry one of ``principal_id``, ``principal``,
    ``annotator_id``, ``adjudicator_id``, or ``reviewer_id``, plus a ``role``
    field. If multiple identity fields are present, all must identify the
    expected principal. Returns ``True`` only on success.
    """
    if not isinstance(document, dict):
        raise ValueError("signed document must be a JSON object")
    expected_principal_id = _validate_identifier(
        expected_principal_id, _STABLE_ID, "expected_principal_id"
    )
    if not isinstance(expected_role, str) or expected_role not in KNOWN_ROLES:
        raise ValueError("expected_role is not a known review role")

    identity_fields = (
        "principal_id",
        "principal",
        "annotator_id",
        "adjudicator_id",
        "reviewer_id",
    )
    declared_principals = [document[field] for field in identity_fields if field in document]
    if not declared_principals:
        raise ValueError("signed document must identify its principal")
    for principal in declared_principals:
        if principal != expected_principal_id:
            raise ValueError("signed document principal does not match expected principal")
    if document.get("role") != expected_role:
        raise ValueError("signed document role does not match expected role")

    signature = document.get("signature")
    if not isinstance(signature, dict) or set(signature) != SIGNATURE_KEYS:
        raise ValueError(
            "signature must contain exactly algorithm, key_id, and value_base64"
        )
    if signature["algorithm"] != "Ed25519":
        raise ValueError("signature algorithm must be Ed25519")
    key_id = _validate_identifier(signature["key_id"], _STABLE_ID, "signature.key_id")
    signature_bytes = _decode_canonical_base64(
        signature["value_base64"],
        label="signature.value_base64",
        expected_length=64,
    )

    validated_bundle = _validate_trust_bundle(trust_bundle)
    entry = next((item for item in validated_bundle["keys"] if item["key_id"] == key_id), None)
    if entry is None:
        raise ValueError(f"signature key_id is not present in the trust bundle: {key_id!r}")
    if entry["status"] != "active":
        raise ValueError(f"signature key {key_id!r} has been revoked")
    if entry["principal_id"] != expected_principal_id:
        raise ValueError("signature key is registered to a different principal")
    if expected_role not in entry["roles"]:
        raise ValueError(f"signature key is not authorized for role {expected_role!r}")

    public_key_bytes = _decode_canonical_base64(
        entry["public_key_base64"],
        label=f"trust bundle key {key_id!r} public_key_base64",
        expected_length=32,
    )
    try:
        public_key = Ed25519PublicKey.from_public_bytes(public_key_bytes)
        public_key.verify(signature_bytes, canonical_payload_bytes(document))
    except InvalidSignature as exc:
        raise ValueError("Ed25519 signature does not match the canonical document payload") from exc
    except (TypeError, ValueError) as exc:
        raise ValueError(f"cannot verify signed document: {exc}") from exc
    return True
