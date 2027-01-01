#!/usr/bin/env python3
"""Sign HSA claim-review assignment and submission payloads offline."""

from __future__ import annotations

import argparse
import base64
import getpass
import hmac
import importlib.util
import json
import os
from pathlib import Path
import stat
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = Path(__file__).resolve().parents[1]
REVIEW_BUNDLE_PATH = REPO_ROOT / "sites" / "human-slop-audit" / "review_bundle.py"
SPEC = importlib.util.spec_from_file_location("hsa_review_bundle", REVIEW_BUNDLE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load the HSA review bundle validator")
review_bundle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review_bundle)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number is not allowed: {value}")


def read_json(path: str | Path) -> Any:
    """Read strict UTF-8 JSON and reject duplicate keys and non-finite numbers."""

    source = Path(path)
    try:
        raw = source.read_bytes()
        return json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"cannot read strict UTF-8 JSON from {source}: {exc}") from exc


def load_private_key(path: str | Path) -> Ed25519PrivateKey:
    """Load an Ed25519 SSH or PEM private key without exposing its passphrase."""

    key_path = Path(path)
    try:
        if os.name == "posix" and stat.S_IMODE(key_path.stat().st_mode) & 0o077:
            raise ValueError("private key file must not be accessible by group or others")
        key_data = key_path.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read private key file {key_path}: {exc}") from exc

    loaders = (
        serialization.load_ssh_private_key,
        serialization.load_pem_private_key,
    )
    last_error: Exception | None = None
    for loader in loaders:
        try:
            key = loader(key_data, password=None)
        except TypeError:
            passphrase = getpass.getpass(f"Passphrase for {key_path}: ").encode("utf-8")
            try:
                key = loader(key_data, password=passphrase)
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


def _record_signer(payload: dict[str, Any]) -> tuple[str, str, str]:
    record_type = payload.get("record_type")
    if record_type == "assignment_manifest":
        return (
            str(payload.get("coordinator", "")),
            review_bundle.COORDINATOR_ROLE,
            "assignment manifest",
        )
    if record_type == "review_submission":
        role = payload.get("role")
        stage = payload.get("stage")
        if role != stage:
            raise ValueError("review submission role must match its stage")
        if role not in review_bundle.STAGES:
            raise ValueError("review submission stage is unknown")
        return str(payload.get("principal", "")), role, "review submission"
    raise ValueError("payload record_type must be assignment_manifest or review_submission")


def sign_payload(
    payload: Any,
    private_key: Ed25519PrivateKey,
    registry: Any,
    expected_registry_sha256: str,
) -> dict[str, Any]:
    """Validate, authorize, and sign one protocol payload."""

    if not isinstance(payload, dict):
        raise ValueError("payload must be a JSON object")
    if "payload" in payload or "signature" in payload:
        raise ValueError("provide the unsigned payload object, not an existing envelope")

    principals = review_bundle._validate_registry(registry, expected_registry_sha256)
    if payload.get("reviewer_registry_sha256") != expected_registry_sha256:
        raise ValueError("payload registry digest does not match the trusted registry")
    principal, role, context = _record_signer(payload)
    registered_public = review_bundle._registered_key(principals, principal, role, context)
    registered_raw = registered_public.public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    supplied_raw = private_key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    if not hmac.compare_digest(registered_raw, supplied_raw):
        raise ValueError(
            f"private key does not match the trusted registry key for principal {principal!r}"
        )

    placeholder_signature = base64.b64encode(bytes(64)).decode("ascii")
    review_bundle._validate_schema(
        {"payload": payload, "signature": placeholder_signature},
        context,
    )
    signature = base64.b64encode(
        private_key.sign(review_bundle.canonical_json_bytes(payload))
    ).decode("ascii")
    envelope = {"payload": payload, "signature": signature}
    review_bundle._verify_signature(
        principals,
        principal,
        role,
        payload,
        signature,
        context,
    )
    return envelope


def sign_files(
    payload_path: str | Path,
    private_key_path: str | Path,
    registry_path: str | Path,
    expected_registry_sha256: str,
    output_path: str | Path,
) -> dict[str, Any]:
    """Sign one payload file and create a new envelope file without overwrite."""

    payload = read_json(payload_path)
    registry = read_json(registry_path)
    private_key = load_private_key(private_key_path)
    envelope = sign_payload(payload, private_key, registry, expected_registry_sha256)
    destination = Path(output_path)
    encoded = review_bundle.canonical_json_bytes(envelope) + b"\n"
    created = False
    try:
        with destination.open("xb") as stream:
            created = True
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        if created and destination.exists():
            try:
                destination.unlink()
            except OSError:
                pass
        raise
    return envelope


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sign one HSA assignment-manifest or review-submission payload."
    )
    parser.add_argument("--payload", required=True, help="path to the unsigned payload JSON")
    parser.add_argument(
        "--private-key", required=True, help="path to an Ed25519 SSH or PEM private key"
    )
    parser.add_argument(
        "--registry", required=True, help="path to the externally trusted reviewer registry"
    )
    parser.add_argument(
        "--registry-sha256",
        required=True,
        help="canonical registry digest obtained from trusted configuration",
    )
    parser.add_argument(
        "--output", required=True, help="new signed-envelope file; existing files are refused"
    )
    args = parser.parse_args(argv)

    try:
        envelope = sign_files(
            args.payload,
            args.private_key,
            args.registry,
            args.registry_sha256,
            args.output,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    payload = envelope["payload"]
    principal, _, context = _record_signer(payload)
    print(f"Signed {context} for {principal}; wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
