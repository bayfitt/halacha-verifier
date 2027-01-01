from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import human_evidence_sign as signer
from human_evidence_signatures import verify_signed_document


ROLE = "source_language_reader"
TASK_IDS = (
    "source_span_locator",
    "attribution_historical_layer",
    "premise_role",
    "proposition_formalization",
    "atom_meaning",
    "material_claim_coverage",
    "first_issue_classification",
)
PRINCIPALS = {
    "annotator": "test-annotator",
    "adjudicator": "test-adjudicator",
    "reviewer": "test-reviewer",
}
# Deterministic TEST-ONLY keys; these fixtures never enroll real reviewers.
PRIVATE_KEYS = {
    principal: Ed25519PrivateKey.from_private_bytes(
        bytes((seed + offset) % 256 for offset in range(32))
    )
    for principal, seed in zip(PRINCIPALS.values(), (17, 61, 109), strict=True)
}


def public_key_base64(private_key: Ed25519PrivateKey) -> str:
    raw = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(raw).decode("ascii")


def test_trust_bundle() -> dict:
    return {
        "schema_version": 1,
        "keys": [
            {
                "key_id": f"test-key-{principal}",
                "principal_id": principal,
                "public_key_base64": public_key_base64(private_key),
                "roles": [ROLE],
                "status": "active",
            }
            for principal, private_key in PRIVATE_KEYS.items()
        ],
    }


def task_labels() -> dict[str, list[str]]:
    return {task_id: ["label-a"] for task_id in TASK_IDS}


def unsigned_records() -> list[tuple[str, dict]]:
    return [
        (
            "test-annotator",
            {
                "schema_version": 3,
                "item_id": "item-1",
                "source_edition_id": "edition-1",
                "annotator_id": "test-annotator",
                "actor_type": "human",
                "role": ROLE,
                "qualification": "Fluent reader of the source edition",
                "qualification_attestation": "self_attested",
                "model_evidence_exposure": "none",
                "task_labels": task_labels(),
            },
        ),
        (
            "test-adjudicator",
            {
                "schema_version": 3,
                "item_id": "item-1",
                "source_edition_id": "edition-1",
                "adjudicator_id": "test-adjudicator",
                "actor_type": "human",
                "role": ROLE,
                "qualification": "Experienced independent source reviewer",
                "qualification_attestation": "self_attested",
                "independence_attestation": "self_attested",
                "independent_of": ["test-annotator"],
                "model_evidence_exposure": "none",
                "task_labels": task_labels(),
            },
        ),
        (
            "test-reviewer",
            {
                "schema_version": 3,
                "reviewer_id": "test-reviewer",
                "actor_type": "human",
                "role": ROLE,
                "qualification": "Qualified source-language reviewer",
                "qualification_attestation": "self_attested",
                "model_evidence_exposure": "none",
                "date": "2026-12-28",
                "decision": "approved",
                "evaluation_subject_sha256": "a" * 64,
                "rationale": "The synthetic evidence satisfies this test fixture.",
            },
        ),
    ]


def write_signing_inputs(
    root: Path,
    *,
    record: dict | None = None,
    trust_bundle: dict | None = None,
    encrypted_key: bool = False,
) -> tuple[Path, Path, Path, str, str]:
    principal, default_record = unsigned_records()[-1]
    key = PRIVATE_KEYS[principal]
    record_path = root / "record.json"
    trust_bundle_path = root / "trust-bundle.json"
    private_key_path = root / "reviewer-key.pem"
    record_path.write_text(
        json.dumps(record if record is not None else default_record, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    bundle = trust_bundle if trust_bundle is not None else test_trust_bundle()
    trust_bundle_path.write_text(json.dumps(bundle, sort_keys=True) + "\n", encoding="utf-8")
    encryption = (
        serialization.BestAvailableEncryption(b"test-passphrase")
        if encrypted_key
        else serialization.NoEncryption()
    )
    private_key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            encryption,
        )
    )
    private_key_path.chmod(0o600)
    digest = hashlib.sha256(trust_bundle_path.read_bytes()).hexdigest()
    return record_path, private_key_path, trust_bundle_path, digest, "test-key-test-reviewer"


class HumanEvidenceSignerTests(unittest.TestCase):
    def test_all_unsigned_v3_record_variants_can_be_signed_and_verified(self) -> None:
        bundle = test_trust_bundle()
        for principal, record in unsigned_records():
            with self.subTest(principal=principal):
                signed = signer.sign_document(
                    record,
                    PRIVATE_KEYS[principal],
                    bundle,
                    key_id=f"test-key-{principal}",
                )
                self.assertIn("signature", signed)
                self.assertTrue(
                    verify_signed_document(
                        signed,
                        bundle,
                        expected_principal_id=principal,
                        expected_role=ROLE,
                    )
                )

    def test_existing_signature_is_rejected_instead_of_resigned(self) -> None:
        principal, record = unsigned_records()[-1]
        signed = signer.sign_document(
            record,
            PRIVATE_KEYS[principal],
            test_trust_bundle(),
            key_id=f"test-key-{principal}",
        )
        with self.assertRaisesRegex(ValueError, "already contains a signature"):
            signer.sign_document(
                signed,
                PRIVATE_KEYS[principal],
                test_trust_bundle(),
                key_id=f"test-key-{principal}",
            )

    def test_trust_bundle_authorization_and_key_binding_are_enforced(self) -> None:
        principal, record = unsigned_records()[0]
        key = PRIVATE_KEYS[principal]
        baseline = test_trust_bundle()
        cases: list[tuple[str, dict, Ed25519PrivateKey, str, str]] = []

        revoked = copy.deepcopy(baseline)
        revoked["keys"][0]["status"] = "revoked"
        cases.append(("revoked", revoked, key, f"test-key-{principal}", "not active"))

        wrong_principal = copy.deepcopy(baseline)
        wrong_principal["keys"] = [wrong_principal["keys"][0]]
        wrong_principal["keys"][0]["principal_id"] = "test-adjudicator"
        cases.append(
            ("wrong principal", wrong_principal, key, f"test-key-{principal}", "different principal")
        )

        wrong_role = copy.deepcopy(baseline)
        wrong_role["keys"] = [wrong_role["keys"][0]]
        wrong_role["keys"][0]["roles"] = ["formal_methods_reviewer"]
        cases.append(
            ("wrong role", wrong_role, key, f"test-key-{principal}", "not authorized")
        )

        wrong_key = copy.deepcopy(baseline)
        unrelated_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        wrong_key["keys"][0]["public_key_base64"] = public_key_base64(unrelated_key)
        cases.append(
            ("wrong private key", wrong_key, key, f"test-key-{principal}", "does not match")
        )

        for label, bundle, supplied_key, key_id, message in cases:
            with self.subTest(case=label), self.assertRaisesRegex(ValueError, message):
                signer.sign_document(record, supplied_key, bundle, key_id=key_id)

    def test_signed_record_tampering_is_detected(self) -> None:
        principal, record = unsigned_records()[-1]
        signed = signer.sign_document(
            record,
            PRIVATE_KEYS[principal],
            test_trust_bundle(),
            key_id=f"test-key-{principal}",
        )
        tampered = copy.deepcopy(signed)
        tampered["rationale"] = "Changed after signing."
        with self.assertRaises(ValueError):
            verify_signed_document(
                tampered,
                test_trust_bundle(),
                expected_principal_id=principal,
                expected_role=ROLE,
            )

    def test_read_json_rejects_nested_duplicate_keys_non_finite_numbers_and_invalid_utf8(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-json-") as temporary:
            path = Path(temporary) / "malformed.json"
            contents = (
                b'{"field":1,"field":2}',
                b'{"outer":{"field":1,"field":2}}',
                b'{"field":NaN}',
                b'{"field":Infinity}',
                b'{"field":-Infinity}',
                b"\xff",
            )
            for content in contents:
                with self.subTest(content=content):
                    path.write_bytes(content)
                    with self.assertRaisesRegex(ValueError, "cannot read strict UTF-8 JSON"):
                        signer.read_json(path)

    def test_unknown_and_malformed_key_ids_are_rejected(self) -> None:
        principal, record = unsigned_records()[0]
        key = PRIVATE_KEYS[principal]
        bundle = test_trust_bundle()
        with self.assertRaisesRegex(ValueError, "not present in the trust bundle"):
            signer.sign_document(record, key, bundle, key_id="unknown-test-key")
        with self.assertRaisesRegex(ValueError, "valid non-empty identifier"):
            signer.sign_document(record, key, bundle, key_id="bad key id")

    def test_malformed_trust_bundle_is_rejected(self) -> None:
        principal, record = unsigned_records()[0]
        with self.assertRaisesRegex(ValueError, "trust bundle keys must be an array"):
            signer.sign_document(
                record,
                PRIVATE_KEYS[principal],
                {"schema_version": 1, "keys": "not-an-array"},
                key_id=f"test-key-{principal}",
            )

    def test_invalid_or_already_signed_records_are_rejected(self) -> None:
        principal, record = unsigned_records()[-1]
        invalid = copy.deepcopy(record)
        invalid["schema_version"] = 2
        with self.assertRaisesRegex(ValueError, "schema rejected"):
            signer.validate_human_evidence(invalid)

        signed_input = signer.sign_document(
            record,
            PRIVATE_KEYS[principal],
            test_trust_bundle(),
            key_id=f"test-key-{principal}",
        )
        with self.assertRaisesRegex(ValueError, "already contains a signature"):
            signer.validate_human_evidence(signed_input)

    def test_sign_files_rejects_float_schema_version_without_output(self) -> None:
        _, record = unsigned_records()[-1]
        record["schema_version"] = 3.0
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-float-version-") as temporary:
            root = Path(temporary)
            record_path, key_path, bundle_path, digest, key_id = write_signing_inputs(
                root,
                record=record,
            )
            output_path = root / "signed.json"

            with self.assertRaisesRegex(ValueError, "schema_version must be an integer"):
                signer.sign_files(record_path, key_path, bundle_path, digest, key_id, output_path)

            self.assertFalse(output_path.exists())
            self.assertEqual(list(root.glob(".signed.json.*.tmp")), [])

    def test_integer_schema_version_signs_and_verifies(self) -> None:
        principal, record = unsigned_records()[-1]
        self.assertIs(type(record["schema_version"]), int)

        signed = signer.sign_document(
            record,
            PRIVATE_KEYS[principal],
            test_trust_bundle(),
            key_id=f"test-key-{principal}",
        )

        self.assertTrue(
            verify_signed_document(
                signed,
                test_trust_bundle(),
                expected_principal_id=principal,
                expected_role=ROLE,
            )
        )

    def test_encrypted_key_sign_files_creates_private_verified_output(self) -> None:
        principal, record = unsigned_records()[-1]
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-success-") as temporary:
            root = Path(temporary)
            record_path, key_path, bundle_path, digest, key_id = write_signing_inputs(
                root,
                record=record,
                encrypted_key=True,
            )
            output_path = root / "signed.json"
            with patch.object(signer.getpass, "getpass", return_value="test-passphrase") as prompt:
                signed = signer.sign_files(
                    record_path,
                    key_path,
                    bundle_path,
                    digest,
                    key_id,
                    output_path,
                )

            prompt.assert_called_once()
            self.assertEqual(signed, signer.read_json(output_path))
            self.assertTrue(
                verify_signed_document(
                    signed,
                    test_trust_bundle(),
                    expected_principal_id=principal,
                    expected_role=ROLE,
                )
            )
            self.assertEqual(stat.S_IMODE(output_path.stat().st_mode), 0o600)
            self.assertEqual(list(root.glob(".signed.json.*.tmp")), [])

    def test_main_cli_signs_unsigned_record(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-cli-") as temporary:
            root = Path(temporary)
            record_path, key_path, bundle_path, digest, key_id = write_signing_inputs(root)
            output_path = root / "signed.json"
            captured = io.StringIO()
            with redirect_stdout(captured):
                result = signer.main(
                    [
                        "--record",
                        str(record_path),
                        "--private-key",
                        str(key_path),
                        "--trust-bundle",
                        str(bundle_path),
                        "--trust-bundle-sha256",
                        digest,
                        "--key-id",
                        key_id,
                        "--output",
                        str(output_path),
                    ]
                )
            self.assertEqual(result, 0)
            self.assertIn("Signed v3 human evidence", captured.getvalue())
            self.assertIn("signature", signer.read_json(output_path))

    def test_wrong_encrypted_key_passphrase_is_rejected_without_output(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-passphrase-") as temporary:
            root = Path(temporary)
            record_path, key_path, bundle_path, digest, key_id = write_signing_inputs(
                root,
                encrypted_key=True,
            )
            output_path = root / "signed.json"
            with patch.object(signer.getpass, "getpass", return_value="incorrect"):
                with self.assertRaisesRegex(ValueError, "passphrase was rejected"):
                    signer.sign_files(record_path, key_path, bundle_path, digest, key_id, output_path)
            self.assertFalse(output_path.exists())
            self.assertEqual(list(root.glob(".signed.json.*.tmp")), [])

    def test_sign_files_authorization_failure_creates_no_output(self) -> None:
        bundle = test_trust_bundle()
        bundle["keys"][-1]["status"] = "revoked"
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-revoked-") as temporary:
            root = Path(temporary)
            record_path, key_path, bundle_path, digest, key_id = write_signing_inputs(
                root,
                trust_bundle=bundle,
            )
            output_path = root / "signed.json"
            with self.assertRaisesRegex(ValueError, "not active"):
                signer.sign_files(record_path, key_path, bundle_path, digest, key_id, output_path)
            self.assertFalse(output_path.exists())
            self.assertEqual(list(root.glob(".signed.json.*.tmp")), [])

    def test_sign_files_rejects_trust_digest_mismatch_without_output(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-digest-") as temporary:
            root = Path(temporary)
            record_path, key_path, bundle_path, _, key_id = write_signing_inputs(root)
            output_path = root / "signed.json"
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                signer.sign_files(record_path, key_path, bundle_path, "0" * 64, key_id, output_path)
            self.assertFalse(output_path.exists())
            self.assertEqual(list(root.glob(".signed.json.*.tmp")), [])

    def test_sign_files_refuses_to_overwrite_and_cleans_temporary_file(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-no-overwrite-") as temporary:
            root = Path(temporary)
            record_path, key_path, bundle_path, digest, key_id = write_signing_inputs(root)
            output_path = root / "signed.json"
            output_path.write_bytes(b"preserve existing output\n")
            with self.assertRaises(FileExistsError):
                signer.sign_files(record_path, key_path, bundle_path, digest, key_id, output_path)
            self.assertEqual(output_path.read_bytes(), b"preserve existing output\n")
            self.assertEqual(list(root.glob(".signed.json.*.tmp")), [])

    @unittest.skipUnless(os.name == "posix", "private-key permission bits are POSIX-specific")
    def test_private_key_permissions_must_exclude_group_and_others(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-key-mode-") as temporary:
            path = Path(temporary) / "private-key.pem"
            path.write_bytes(
                PRIVATE_KEYS["test-reviewer"].private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "group or others"):
                signer.load_private_key(path)

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "no-follow open flag is unavailable")
    def test_private_key_symlinks_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-key-link-") as temporary:
            root = Path(temporary)
            target = root / "private-key.pem"
            target.write_bytes(
                PRIVATE_KEYS["test-reviewer"].private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            target.chmod(0o600)
            link = root / "private-key-link.pem"
            link.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "cannot read private key"):
                signer.load_private_key(link)

    def test_private_key_must_be_a_regular_file(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-key-type-") as temporary:
            directory = Path(temporary)
            with self.assertRaisesRegex(ValueError, "regular file"):
                signer.load_private_key(directory)

    @unittest.skipUnless(
        hasattr(os, "mkfifo") and hasattr(os, "O_NONBLOCK"),
        "nonblocking FIFO checks are POSIX-specific",
    )
    def test_private_key_fifo_is_rejected_without_blocking(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-key-fifo-") as temporary:
            fifo_path = Path(temporary) / "private-key.fifo"
            os.mkfifo(fifo_path, 0o600)
            child_code = (
                "import sys\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import human_evidence_sign as signer\n"
                "try:\n"
                "    signer.load_private_key(sys.argv[2])\n"
                "except ValueError as exc:\n"
                "    if 'regular file' not in str(exc):\n"
                "        raise\n"
                "else:\n"
                "    raise AssertionError('FIFO private-key path was accepted')\n"
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    child_code,
                    str(Path(__file__).resolve().parent),
                    str(fifo_path),
                ],
                capture_output=True,
                text=True,
                timeout=20.0,
                check=False,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr or result.stdout)

    def test_malformed_and_non_ed25519_private_keys_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-key-format-") as temporary:
            path = Path(temporary) / "private-key.pem"
            path.write_bytes(b"not a private key")
            path.chmod(0o600)
            with self.assertRaisesRegex(ValueError, "cannot parse an Ed25519"):
                signer.load_private_key(path)

            non_ed25519_key = ec.generate_private_key(ec.SECP256R1())
            path.write_bytes(
                non_ed25519_key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            with self.assertRaisesRegex(ValueError, "must be Ed25519"):
                signer.load_private_key(path)

    def test_unencrypted_openssh_ed25519_key_loads(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-human-sign-openssh-") as temporary:
            path = Path(temporary) / "private-key"
            private_key = PRIVATE_KEYS["test-reviewer"]
            path.write_bytes(
                private_key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.OpenSSH,
                    serialization.NoEncryption(),
                )
            )
            path.chmod(0o600)
            loaded = signer.load_private_key(path)
            expected_public = private_key.public_key().public_bytes(
                serialization.Encoding.Raw,
                serialization.PublicFormat.Raw,
            )
            self.assertEqual(
                loaded.public_key().public_bytes(
                    serialization.Encoding.Raw,
                    serialization.PublicFormat.Raw,
                ),
                expected_public,
            )


if __name__ == "__main__":
    unittest.main()
