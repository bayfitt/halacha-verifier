#!/usr/bin/env python3
"""Sign one HSA human-evidence v3 record with an enrolled Ed25519 key.

This helper does not establish a person's identity, qualifications, or
independence. The caller must obtain the trust-bundle digest through a trusted
channel and keep the private key outside the repository.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import hmac
import json
import os
from pathlib import Path
import stat
import tempfile
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator, FormatChecker

try:
    from human_evidence_signatures import (
        _decode_canonical_base64,
        _STABLE_ID,
        _strict_json_object,
        _validate_identifier,
        _validate_trust_bundle,
        canonical_payload_bytes,
        load_trust_bundle,
        verify_signed_document,
    )
except ImportError:  # pragma: no cover - package-style import for callers
    from .human_evidence_signatures import (  # type: ignore[no-redef]
        _decode_canonical_base64,
        _STABLE_ID,
        _strict_json_object,
        _validate_identifier,
        _validate_trust_bundle,
        canonical_payload_bytes,
        load_trust_bundle,
        verify_signed_document,
    )


REPO_ROOT = Path(__file__).resolve().parents[1]
HUMAN_EVIDENCE_SCHEMA = REPO_ROOT / "schema" / "human-evidence-v3.schema.json"
IDENTITY_FIELDS = ("annotator_id", "adjudicator_id", "reviewer_id")


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON number is not allowed: {value}")


def read_json(path: str | Path) -> Any:
    """Read strict UTF-8 JSON, rejecting duplicate keys and non-finite numbers."""

    source = Path(path)
    try:
        return json.loads(
            source.read_bytes().decode("utf-8", errors="strict"),
            object_pairs_hook=_strict_json_object,
            parse_constant=_reject_json_constant,
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise ValueError(f"cannot read strict UTF-8 JSON from {source}: {exc}") from exc


def load_private_key(path: str | Path) -> Ed25519PrivateKey:
    """Load an Ed25519 SSH or PEM key without printing or returning key bytes."""

    key_path = Path(path)
    descriptor = -1
    try:
        flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
        )
        descriptor = os.open(key_path, flags)
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("private key path must refer to a regular file")
        if os.name == "posix" and stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("private key file must not be accessible by group or others")
        with os.fdopen(descriptor, "rb") as stream:
            descriptor = -1
            key_data = stream.read()
    except OSError as exc:
        raise ValueError(f"cannot read private key file {key_path}: {exc}") from exc
    finally:
        if descriptor >= 0:
            os.close(descriptor)

    last_error: Exception | None = None
    for loader in (serialization.load_ssh_private_key, serialization.load_pem_private_key):
        try:
            key = loader(key_data, password=None)
        except TypeError:
            password = getpass.getpass(f"Passphrase for {key_path}: ").encode("utf-8")
            try:
                key = loader(key_data, password=password)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "the key passphrase was rejected or the key format is unsupported"
                ) from exc
        except (ValueError, TypeError) as exc:
            last_error = exc
            continue
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("the private key must be Ed25519")
        return key

    raise ValueError("cannot parse an Ed25519 SSH or PEM private key") from last_error


def validate_human_evidence(
    document: Any,
    schema_path: str | Path = HUMAN_EVIDENCE_SCHEMA,
) -> dict[str, Any]:
    """Require an exact human-evidence v3 annotation, adjudication, or review record."""

    if not isinstance(document, dict):
        raise ValueError("human-evidence record must be a JSON object")
    # JSON Schema treats mathematically integral JSON numbers such as 3.0 as
    # equal to the integer constant 3. The downstream evaluation verifier
    # requires the parsed value to be an actual integer, so enforce that here
    # before signing and avoid producing evidence it will reject.
    if type(document.get("schema_version")) is not int:
        raise ValueError("human-evidence schema_version must be an integer")
    try:
        schema = read_json(schema_path)
        Draft202012Validator.check_schema(schema)
        definitions = schema.get("$defs")
        branches = schema.get("oneOf")
        if not isinstance(definitions, dict) or not isinstance(branches, list):
            raise ValueError("human-evidence schema has no supported record variants")
        for branch in branches:
            reference = branch.get("$ref") if isinstance(branch, dict) else None
            prefix = "#/$defs/"
            if (
                not isinstance(reference, str)
                or not reference.startswith(prefix)
                or "/" in reference[len(prefix) :]
            ):
                raise ValueError("human-evidence schema has an unsupported record reference")
            definition = definitions.get(reference[len(prefix) :])
            if not isinstance(definition, dict) or not isinstance(definition.get("required"), list):
                raise ValueError("human-evidence schema has an invalid record variant")
            required = definition["required"]
            if "signature" not in required:
                raise ValueError("signed human-evidence schema does not require a signature")
            # The repository schema describes completed signed records. This
            # signer accepts their exact unsigned form, so retain all shape,
            # field, and additional-property checks while making the signature
            # field optional here; the explicit rejection below still prevents
            # callers from asking the signer to re-sign an existing record.
            definition["required"] = [field for field in required if field != "signature"]
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        errors = sorted(
            validator.iter_errors(document),
            key=lambda error: (tuple(map(str, error.absolute_path)), error.message),
        )
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(f"cannot load the human-evidence schema: {exc}") from exc
    if errors:
        first = errors[0]
        location = "/".join(str(part) for part in first.absolute_path) or "record"
        raise ValueError(f"human-evidence schema rejected {location}: {first.message}")
    if "signature" in document:
        raise ValueError("input record already contains a signature")
    return document


def _principal_and_role(document: dict[str, Any]) -> tuple[str, str]:
    principals = [document[field] for field in IDENTITY_FIELDS if field in document]
    if len(principals) != 1:
        raise ValueError("v3 record must identify exactly one annotator, adjudicator, or reviewer")
    principal_id = principals[0]
    role = document.get("role")
    if not isinstance(principal_id, str) or not isinstance(role, str):
        raise ValueError("v3 record principal and role must be strings")
    return principal_id, role


def sign_document(
    document: Any,
    private_key: Ed25519PrivateKey,
    trust_bundle: Any,
    *,
    key_id: str,
    schema_path: str | Path = HUMAN_EVIDENCE_SCHEMA,
) -> dict[str, Any]:
    """Sign a parsed v3 record against an already trusted bundle object.

    This lower-level helper cannot verify the bundle's external digest because
    it receives parsed data. Production callers should use ``sign_files()``,
    which pins the exact bundle bytes before calling this function, or establish
    that trust boundary themselves before passing the bundle here.
    """

    record = validate_human_evidence(document, schema_path)
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("private_key must be an Ed25519 private key")
    principal_id, role = _principal_and_role(record)
    key_id = _validate_identifier(key_id, _STABLE_ID, "key_id")

    # sign_files loads the bundle from exact bytes and checks its externally
    # supplied digest before it reaches this parsed-record helper.
    validated_bundle = _validate_trust_bundle(trust_bundle)
    entry = next((item for item in validated_bundle["keys"] if item["key_id"] == key_id), None)
    if entry is None:
        raise ValueError(f"key_id is not present in the trust bundle: {key_id!r}")
    if entry["status"] != "active":
        raise ValueError(f"trust-bundle key {key_id!r} is not active")
    if entry["principal_id"] != principal_id:
        raise ValueError("trust-bundle key is registered to a different principal")
    if role not in entry["roles"]:
        raise ValueError(f"trust-bundle key is not authorized for role {role!r}")

    registered_public = _decode_canonical_base64(
        entry["public_key_base64"],
        label=f"trust bundle key {key_id!r} public_key_base64",
        expected_length=32,
    )
    supplied_public = private_key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    if not hmac.compare_digest(registered_public, supplied_public):
        raise ValueError("private key does not match the selected active trust-bundle key")

    signed = dict(record)
    signed["signature"] = {
        "algorithm": "Ed25519",
        "key_id": key_id,
        "value_base64": base64.b64encode(
            private_key.sign(canonical_payload_bytes(record))
        ).decode("ascii"),
    }
    verify_signed_document(
        signed,
        validated_bundle,
        expected_principal_id=principal_id,
        expected_role=role,
    )
    return signed


def sign_files(
    record_path: str | Path,
    private_key_path: str | Path,
    trust_bundle_path: str | Path,
    trust_bundle_sha256: str,
    key_id: str,
    output_path: str | Path,
) -> dict[str, Any]:
    """Sign one record and create a new private output file without overwrite."""

    record = read_json(record_path)
    trust_bundle = load_trust_bundle(trust_bundle_path, trust_bundle_sha256)
    key = load_private_key(private_key_path)
    signed = sign_document(
        record,
        key,
        trust_bundle,
        key_id=key_id,
    )
    encoded = json.dumps(
        signed,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8", errors="strict") + b"\n"

    destination = Path(output_path)
    temporary_descriptor, temporary_path = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
    )
    try:
        stream = os.fdopen(temporary_descriptor, "wb")
        temporary_descriptor = -1
        with stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        # A hard link publishes the fully written file atomically and fails if
        # the requested destination already exists.
        os.link(temporary_path, destination)
    finally:
        if temporary_descriptor >= 0:
            os.close(temporary_descriptor)
        try:
            os.unlink(temporary_path)
        except OSError:
            pass
    return signed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sign one annotation, adjudication, or final review v3 record offline."
    )
    parser.add_argument("--record", required=True, help="unsigned human-evidence JSON record")
    parser.add_argument("--private-key", required=True, help="Ed25519 SSH or PEM key path")
    parser.add_argument("--trust-bundle", required=True, help="externally trusted v1 bundle path")
    parser.add_argument(
        "--trust-bundle-sha256",
        required=True,
        help="exact trust-bundle SHA-256 obtained through a trusted channel",
    )
    parser.add_argument("--key-id", required=True, help="active key ID in the trusted bundle")
    parser.add_argument("--output", required=True, help="new output path; existing files are refused")
    args = parser.parse_args(argv)
    try:
        signed = sign_files(
            args.record,
            args.private_key,
            args.trust_bundle,
            args.trust_bundle_sha256,
            args.key_id,
            args.output,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    principal_id, role = _principal_and_role(signed)
    print(f"Signed v3 human evidence for {principal_id} ({role}); wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
