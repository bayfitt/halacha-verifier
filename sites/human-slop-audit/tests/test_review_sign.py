from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO_ROOT = Path(__file__).resolve().parents[3]
SIGNER_PATH = REPO_ROOT / "scripts" / "hsa_review_sign.py"
SIGNER_SPEC = importlib.util.spec_from_file_location("hsa_review_sign", SIGNER_PATH)
if SIGNER_SPEC is None or SIGNER_SPEC.loader is None:
    raise RuntimeError("could not load the HSA review signing helper")
hsa_review_sign = importlib.util.module_from_spec(SIGNER_SPEC)
SIGNER_SPEC.loader.exec_module(hsa_review_sign)
review_bundle = hsa_review_sign.review_bundle


def _public_key_hex(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    ).hex()


def _fixture() -> tuple[Ed25519PrivateKey, dict, str, dict]:
    coordinator_key = Ed25519PrivateKey.generate()
    reviewer_key = Ed25519PrivateKey.generate()
    registry = {
        "schema_version": 1,
        "record_type": "reviewer_key_registry",
        "principals": {
            "coordinator-test": {
                "public_key": _public_key_hex(coordinator_key),
                "roles": ["coordinator"],
                "active": True,
            },
            "reviewer-test": {
                "public_key": _public_key_hex(reviewer_key),
                "roles": ["source_review"],
                "active": True,
            },
        },
    }
    registry_sha256 = hashlib.sha256(
        review_bundle.canonical_json_bytes(registry)
    ).hexdigest()
    payload = {
        "schema_version": 1,
        "record_type": "assignment_manifest",
        "audit_id": "audit-test",
        "package_sha256": "a" * 64,
        "reviewer_registry_sha256": registry_sha256,
        "issued_at": "2026-01-01T00:00:00Z",
        "coordinator": "coordinator-test",
        "assignments": [
            {
                "assignment_id": "assignment-test",
                "finding_id": "finding-test",
                "stage": "source_review",
                "role": "source_review",
                "principal": "reviewer-test",
            }
        ],
    }
    return coordinator_key, registry, registry_sha256, payload


class HsaReviewSignTests(unittest.TestCase):
    def test_signs_valid_payload_with_the_pinned_registered_key(self) -> None:
        private_key, registry, registry_sha256, payload = _fixture()
        envelope = hsa_review_sign.sign_payload(
            payload,
            private_key,
            registry,
            registry_sha256,
        )
        self.assertEqual(envelope["payload"], payload)
        raw_signature = base64.b64decode(envelope["signature"], validate=True)
        private_key.public_key().verify(
            raw_signature,
            review_bundle.canonical_json_bytes(payload),
        )

    def test_rejects_registry_digest_mismatch(self) -> None:
        private_key, registry, _, payload = _fixture()
        with self.assertRaisesRegex(ValueError, "digest"):
            hsa_review_sign.sign_payload(payload, private_key, registry, "0" * 64)

    def test_rejects_payload_bound_to_a_different_registry(self) -> None:
        private_key, registry, registry_sha256, payload = _fixture()
        payload["reviewer_registry_sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "payload registry digest"):
            hsa_review_sign.sign_payload(payload, private_key, registry, registry_sha256)

    def test_signs_review_submission_with_assigned_stage_role(self) -> None:
        reviewer_key = Ed25519PrivateKey.generate()
        registry = {
            "schema_version": 1,
            "record_type": "reviewer_key_registry",
            "principals": {
                "reviewer-test": {
                    "public_key": _public_key_hex(reviewer_key),
                    "roles": ["source_review"],
                    "active": True,
                }
            },
        }
        registry_sha256 = hashlib.sha256(
            review_bundle.canonical_json_bytes(registry)
        ).hexdigest()
        payload = {
            "schema_version": 1,
            "record_type": "review_submission",
            "submission_id": "submission-test",
            "audit_id": "audit-test",
            "finding_id": "finding-test",
            "assignment_id": "assignment-test",
            "stage": "source_review",
            "role": "source_review",
            "principal": "reviewer-test",
            "package_sha256": "a" * 64,
            "reviewer_registry_sha256": registry_sha256,
            "assignment_manifest_sha256": "b" * 64,
            "submitted_at": "2026-01-01T00:01:00Z",
            "decision": "supported",
            "summary": "The source mapping is supported.",
            "raised_issue_ids": [],
            "issue_resolutions": [],
        }
        envelope = hsa_review_sign.sign_payload(
            payload, reviewer_key, registry, registry_sha256
        )
        reviewer_key.public_key().verify(
            base64.b64decode(envelope["signature"], validate=True),
            review_bundle.canonical_json_bytes(payload),
        )

    def test_rejects_private_key_that_is_not_registered_for_signer(self) -> None:
        _, registry, registry_sha256, payload = _fixture()
        wrong_key = Ed25519PrivateKey.generate()
        with self.assertRaisesRegex(ValueError, "does not match the trusted registry key"):
            hsa_review_sign.sign_payload(payload, wrong_key, registry, registry_sha256)

    def test_rejects_duplicate_json_object_keys(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "payload.json"
            path.write_text(
                '{"record_type":"assignment_manifest","record_type":"review_submission"}',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "duplicate JSON object key"):
                hsa_review_sign.read_json(path)

    def test_rejects_group_or_world_readable_private_key(self) -> None:
        if os.name != "posix":
            self.skipTest("POSIX file mode check")
        private_key, _, _, _ = _fixture()
        with tempfile.TemporaryDirectory() as directory:
            key_path = Path(directory) / "too-open.key"
            key_path.write_bytes(
                private_key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            key_path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "group or others"):
                hsa_review_sign.load_private_key(key_path)

    def test_sign_files_creates_envelope_and_refuses_to_overwrite(self) -> None:
        private_key, registry, registry_sha256, payload = _fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload_path = root / "payload.json"
            registry_path = root / "registry.json"
            key_path = root / "coordinator.key"
            output_path = root / "signed.json"
            payload_path.write_text(
                json.dumps(payload, sort_keys=True, separators=(",", ":")),
                encoding="utf-8",
            )
            registry_path.write_text(
                json.dumps(registry, sort_keys=True, separators=(",", ":")),
                encoding="utf-8",
            )
            key_path.write_bytes(
                private_key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            if os.name == "posix":
                key_path.chmod(0o600)

            envelope = hsa_review_sign.sign_files(
                payload_path,
                key_path,
                registry_path,
                registry_sha256,
                output_path,
            )
            self.assertEqual(
                json.loads(output_path.read_text(encoding="utf-8")),
                envelope,
            )
            with self.assertRaises(FileExistsError):
                hsa_review_sign.sign_files(
                    payload_path,
                    key_path,
                    registry_path,
                    registry_sha256,
                    output_path,
                )


if __name__ == "__main__":
    unittest.main()
