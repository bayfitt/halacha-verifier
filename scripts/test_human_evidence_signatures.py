from __future__ import annotations

import base64
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


MODULE_PATH = Path(__file__).resolve().with_name("human_evidence_signatures.py")
SPEC = importlib.util.spec_from_file_location("human_evidence_signatures", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load human_evidence_signatures.py")
signatures_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(signatures_module)

canonical_payload_bytes = signatures_module.canonical_payload_bytes
load_trust_bundle = signatures_module.load_trust_bundle
verify_signed_document = signatures_module.verify_signed_document


KEY_ID = "test-reviewer-key"
PRINCIPAL_ID = "test-reviewer"
ROLE = "source_language_reader"
ROLE_SWITCH = "formal_methods_reviewer"


def deterministic_private_key(seed: int) -> Ed25519PrivateKey:
    """Return a reproducible key used only by these unit tests."""
    raw_seed = bytes((seed + offset) % 256 for offset in range(32))
    return Ed25519PrivateKey.from_private_bytes(raw_seed)


def public_key_base64(private_key: Ed25519PrivateKey) -> str:
    raw_public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(raw_public_key).decode("ascii")


class HumanEvidenceSignatureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.private_key = deterministic_private_key(7)
        self.trust_bundle = {
            "schema_version": 1,
            "keys": [
                {
                    "key_id": KEY_ID,
                    "principal_id": PRINCIPAL_ID,
                    "public_key_base64": public_key_base64(self.private_key),
                    "roles": [ROLE],
                    "status": "active",
                }
            ],
        }

    def unsigned_document(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "evidence_id": "fixture-evidence-001",
            "principal_id": PRINCIPAL_ID,
            "role": ROLE,
            "decision": "approved",
            "artifact_sha256": "a" * 64,
        }

    def signed_document(self, unsigned: dict[str, object] | None = None) -> dict[str, object]:
        document = copy.deepcopy(unsigned if unsigned is not None else self.unsigned_document())
        payload = canonical_payload_bytes(document)
        signature = self.private_key.sign(payload)
        document["signature"] = {
            "algorithm": "Ed25519",
            "key_id": KEY_ID,
            "value_base64": base64.b64encode(signature).decode("ascii"),
        }
        return document

    def verify(self, document: dict[str, object], *, principal_id: str = PRINCIPAL_ID, role: str = ROLE):
        return verify_signed_document(
            document,
            self.trust_bundle,
            expected_principal_id=principal_id,
            expected_role=role,
        )

    def test_valid_signed_document_is_accepted(self) -> None:
        self.assertTrue(self.verify(self.signed_document()))

    def test_payload_tampering_is_rejected(self) -> None:
        document = self.signed_document()
        document["decision"] = "rejected"
        with self.assertRaises(ValueError):
            self.verify(document)

    def test_unknown_key_id_is_rejected(self) -> None:
        document = self.signed_document()
        document["signature"]["key_id"] = "unknown-test-key"  # type: ignore[index]
        with self.assertRaises(ValueError):
            self.verify(document)

    def test_revoked_key_is_rejected(self) -> None:
        document = self.signed_document()
        revoked_bundle = copy.deepcopy(self.trust_bundle)
        revoked_bundle["keys"][0]["status"] = "revoked"
        with self.assertRaises(ValueError):
            verify_signed_document(
                document,
                revoked_bundle,
                expected_principal_id=PRINCIPAL_ID,
                expected_role=ROLE,
            )

    def test_principal_mismatch_is_rejected(self) -> None:
        unsigned = self.unsigned_document()
        unsigned["principal_id"] = "different-principal"
        with self.assertRaises(ValueError):
            self.verify(self.signed_document(unsigned))

    def test_key_registered_to_another_principal_is_rejected(self) -> None:
        mismatched_bundle = copy.deepcopy(self.trust_bundle)
        mismatched_bundle["keys"][0]["principal_id"] = "different-principal"
        with self.assertRaises(ValueError):
            verify_signed_document(
                self.signed_document(),
                mismatched_bundle,
                expected_principal_id=PRINCIPAL_ID,
                expected_role=ROLE,
            )

    def test_unauthorized_role_is_rejected(self) -> None:
        unsigned = self.unsigned_document()
        unsigned["role"] = ROLE_SWITCH
        with self.assertRaises(ValueError):
            self.verify(self.signed_document(unsigned), role=ROLE_SWITCH)

    def test_authorized_role_switch_is_accepted(self) -> None:
        unsigned = self.unsigned_document()
        unsigned["role"] = ROLE_SWITCH
        bundle = copy.deepcopy(self.trust_bundle)
        bundle["keys"][0]["roles"].append(ROLE_SWITCH)
        self.assertTrue(
            verify_signed_document(
                self.signed_document(unsigned),
                bundle,
                expected_principal_id=PRINCIPAL_ID,
                expected_role=ROLE_SWITCH,
            )
        )

    def test_actor_specific_identity_aliases_are_accepted_when_sole(self) -> None:
        for identity_field in ("annotator_id", "adjudicator_id", "reviewer_id"):
            with self.subTest(identity_field=identity_field):
                unsigned = self.unsigned_document()
                unsigned.pop("principal_id")
                unsigned[identity_field] = PRINCIPAL_ID
                self.assertTrue(self.verify(self.signed_document(unsigned)))

    def test_generic_principal_alias_is_accepted_when_sole(self) -> None:
        unsigned = self.unsigned_document()
        unsigned.pop("principal_id")
        unsigned["principal"] = PRINCIPAL_ID
        self.assertTrue(self.verify(self.signed_document(unsigned)))

    def test_conflicting_principal_aliases_are_rejected(self) -> None:
        unsigned = self.unsigned_document()
        unsigned["reviewer_id"] = "different-principal"
        with self.assertRaises(ValueError):
            self.verify(self.signed_document(unsigned))

    def test_conflicting_generic_principal_aliases_are_rejected(self) -> None:
        unsigned = self.unsigned_document()
        unsigned["principal"] = "different-principal"
        with self.assertRaises(ValueError):
            self.verify(self.signed_document(unsigned))

    def test_malformed_signature_base64_is_rejected(self) -> None:
        document = self.signed_document()
        document["signature"]["value_base64"] = "not-base64!"  # type: ignore[index]
        with self.assertRaises(ValueError):
            self.verify(document)

    def test_wrong_length_signature_is_rejected(self) -> None:
        document = self.signed_document()
        document["signature"]["value_base64"] = base64.b64encode(b"too short").decode("ascii")  # type: ignore[index]
        with self.assertRaises(ValueError):
            self.verify(document)

    def test_duplicate_key_id_in_trust_bundle_is_rejected(self) -> None:
        second_key = deterministic_private_key(99)
        bundle = copy.deepcopy(self.trust_bundle)
        duplicate = {
            "key_id": KEY_ID,
            "principal_id": "another-reviewer",
            "public_key_base64": public_key_base64(second_key),
            "roles": [ROLE],
            "status": "active",
        }
        bundle["keys"].append(duplicate)
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "trust-bundle.json"
            path.write_text(json.dumps(bundle, sort_keys=True), encoding="utf-8")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                load_trust_bundle(path, expected_sha256=digest)

    def test_public_key_reused_across_principals_is_rejected(self) -> None:
        bundle = copy.deepcopy(self.trust_bundle)
        bundle["keys"].append(
            {
                "key_id": "second-test-key",
                "principal_id": "another-reviewer",
                "public_key_base64": public_key_base64(self.private_key),
                "roles": [ROLE],
                "status": "active",
            }
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "trust-bundle.json"
            path.write_text(json.dumps(bundle, sort_keys=True), encoding="utf-8")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                load_trust_bundle(path, expected_sha256=digest)

    def test_multiple_active_keys_for_one_principal_are_rejected(self) -> None:
        bundle = copy.deepcopy(self.trust_bundle)
        bundle["keys"].append(
            {
                "key_id": "second-reviewer-key",
                "principal_id": PRINCIPAL_ID,
                "public_key_base64": public_key_base64(deterministic_private_key(99)),
                "roles": [ROLE],
                "status": "active",
            }
        )
        with self.assertRaisesRegex(ValueError, "multiple active keys for principal"):
            self.load_raw_bundle(json.dumps(bundle, sort_keys=True).encode("utf-8"))

    def test_revoked_previous_key_can_remain_with_one_active_key(self) -> None:
        bundle = copy.deepcopy(self.trust_bundle)
        bundle["keys"].append(
            {
                "key_id": "revoked-previous-key",
                "principal_id": PRINCIPAL_ID,
                "public_key_base64": public_key_base64(deterministic_private_key(99)),
                "roles": [ROLE],
                "status": "revoked",
            }
        )
        validated = self.load_raw_bundle(json.dumps(bundle, sort_keys=True).encode("utf-8"))
        self.assertEqual(
            [entry["status"] for entry in validated["keys"]],
            ["active", "revoked"],
        )

    def test_external_trust_bundle_sha256_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "trust-bundle.json"
            path.write_text(json.dumps(self.trust_bundle, sort_keys=True), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_trust_bundle(path, expected_sha256="0" * 64)

    def load_raw_bundle(self, raw: bytes) -> dict[str, object]:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "trust-bundle.json"
            path.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            return load_trust_bundle(path, expected_sha256=digest)

    def test_duplicate_json_object_keys_are_rejected_at_all_depths(self) -> None:
        raw_cases = (
            b'{"schema_version":1,"schema_version":1,"keys":[]}',
            b'{"schema_version":1,"keys":[{"key_id":"one","key_id":"two"}]}',
        )
        for raw in raw_cases:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    self.load_raw_bundle(raw)

    def test_malformed_utf8_trust_bundle_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.load_raw_bundle(b'{"schema_version":1,"keys":[]}\xff')

    def test_nonstandard_json_constants_are_rejected(self) -> None:
        for value in (b"NaN", b"Infinity", b"-Infinity"):
            raw = b'{"schema_version":1,"keys":[],"extra":' + value + b"}"
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.load_raw_bundle(raw)

    def test_unknown_trust_bundle_fields_are_rejected(self) -> None:
        bundle = copy.deepcopy(self.trust_bundle)
        bundle["unexpected"] = True
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "trust-bundle.json"
            path.write_text(json.dumps(bundle), encoding="utf-8")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                load_trust_bundle(path, expected_sha256=digest)

    def test_unknown_trust_bundle_role_is_rejected(self) -> None:
        bundle = copy.deepcopy(self.trust_bundle)
        bundle["keys"][0]["roles"] = ["source_language_reader", "legal_authority"]
        with self.assertRaises(ValueError):
            verify_signed_document(
                self.signed_document(),
                bundle,
                expected_principal_id=PRINCIPAL_ID,
                expected_role=ROLE,
            )

    def test_unknown_key_status_is_rejected(self) -> None:
        bundle = copy.deepcopy(self.trust_bundle)
        bundle["keys"][0]["status"] = "suspended"
        with self.assertRaises(ValueError):
            verify_signed_document(
                self.signed_document(),
                bundle,
                expected_principal_id=PRINCIPAL_ID,
                expected_role=ROLE,
            )


if __name__ == "__main__":
    unittest.main()
