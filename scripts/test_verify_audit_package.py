"""Adversarial tests for the lightweight downloaded-package integrity check."""

from __future__ import annotations

import hashlib
import json
import stat
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path

from scripts.verify_audit_package import PackageError, verify_package


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def package_files(*, source_id: str = "source-one", quote_digest: str | None = None) -> dict[str, bytes]:
    quote = "A source passage."
    mapping = {
        "source_id": source_id,
        "locator": "section 1",
        "quoted_text": quote,
        "quoted_text_sha256": quote_digest or digest(quote.encode()),
    }
    claim = {
        "schema_version": 6,
        "id": "claim-one",
        "finding_id": "finding-one",
        "premises": [
            {
                "id": "premise-one",
                "source_ids": [source_id],
                "source_mappings": [mapping],
            }
        ],
        "lean_check": {"solution_source": "claims/finding-one.lean"},
    }
    audit = {
        "schema_version": 6,
        "id": "audit-one",
        "findings": [{"id": "finding-one", "status": "logical_gap"}],
        "sources": [{
            "id": "source-one",
            "url": "https://example.org/source",
            "queue_source_id": "3065",
            "contributors": [{
                "name": "Synthetic institution",
                "role": "author",
                "entity_kind": "institution",
                "evidence_url": "https://example.org/source",
                "byline_evidence": "Synthetic-only fixture credit.",
                "state": "unverified",
            }],
        }],
    }
    return {
        "audit.json": json.dumps(audit).encode(),
        "claims/finding-one.json": json.dumps(claim).encode(),
        "claims/finding-one.lean": b"-- synthetic theorem source\n",
    }


def integrity_bytes(files: dict[str, bytes]) -> bytes:
    manifest = {
        "schema_version": 2,
        "algorithm": "sha256",
        "files": {name: digest(content) for name, content in sorted(files.items())},
    }
    return json.dumps(manifest, sort_keys=True).encode()


def write_zip(path: Path, files: dict[str, bytes], extra: list[tuple[str, bytes]] | None = None) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        archive.writestr("integrity.json", integrity_bytes(files))
        for name, content in extra or []:
            archive.writestr(name, content)


class VerifyAuditPackageTests(unittest.TestCase):
    def test_accepts_distinct_source_text_provider_role(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "source-text-provider.zip"
            files = package_files()
            audit = json.loads(files["audit.json"])
            audit["sources"][0]["contributors"][0]["role"] = "source_text_provider"
            files["audit.json"] = json.dumps(audit).encode()
            write_zip(path, files)
            report = verify_package(path)
            self.assertEqual(report["status"], "integrity_and_bindings_verified")

    def test_rejects_invalid_or_duplicate_queue_source_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "invalid-queue-source-id.zip"
            files = package_files()
            audit = json.loads(files["audit.json"])
            audit["sources"][0]["queue_source_id"] = "bad source id"
            files["audit.json"] = json.dumps(audit).encode()
            write_zip(path, files)
            with self.assertRaisesRegex(PackageError, "invalid queue source ID"):
                verify_package(path)

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "duplicate-queue-source-id.zip"
            files = package_files()
            audit = json.loads(files["audit.json"])
            second = json.loads(json.dumps(audit["sources"][0]))
            second["id"] = "source-two"
            audit["sources"].append(second)
            files["audit.json"] = json.dumps(audit).encode()
            write_zip(path, files)
            with self.assertRaisesRegex(PackageError, "repeats queue source ID"):
                verify_package(path)

    def test_accepts_valid_zip_and_binds_report_to_exact_archive(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "valid.zip"
            write_zip(path, package_files())
            report = verify_package(path)
            self.assertEqual(report["status"], "integrity_and_bindings_verified")
            self.assertEqual(report["artifact_kind"], "zip")
            self.assertEqual(report["artifact_sha256"], digest(path.read_bytes()))
            self.assertEqual(report["bindings"][0]["finding_id"], "finding-one")
            self.assertEqual(report["bindings"][0]["claim_id"], "claim-one")
            self.assertEqual(report["bindings"][0]["source_ids"], ["source-one"])
            self.assertEqual(report["formal_proof_replay"], "not_performed")

    def test_rejects_untyped_source_authorship(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "missing-contributors.zip"
            files = package_files()
            audit = json.loads(files["audit.json"])
            del audit["sources"][0]["contributors"]
            files["audit.json"] = json.dumps(audit).encode()
            write_zip(path, files)
            with self.assertRaisesRegex(PackageError, "typed contributor evidence"):
                verify_package(path)

    def test_accepts_extracted_package_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "package"
            root.mkdir()
            files = package_files()
            files["integrity.json"] = integrity_bytes(files)
            for name, content in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            report = verify_package(root)
            self.assertEqual(report["artifact_kind"], "directory")
            self.assertEqual(report["verified_file_count"], 3)

    def test_rejects_integrity_duplicate_json_keys(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "duplicate-key.zip"
            files = package_files()
            normal_manifest = json.loads(integrity_bytes(files))
            files["integrity.json"] = (
                '{"schema_version":2,"schema_version":2,"algorithm":"sha256","files":'
                + json.dumps(normal_manifest["files"])
                + "}"
            ).encode()
            with zipfile.ZipFile(path, "w") as archive:
                for name, content in files.items():
                    archive.writestr(name, content)
            with self.assertRaisesRegex(PackageError, "duplicate JSON key"):
                verify_package(path)

    def test_rejects_traversal_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "traversal.zip"
            write_zip(path, package_files(), [("../escape.txt", b"outside")])
            with self.assertRaisesRegex(PackageError, "unsafe package path"):
                verify_package(path)

    def test_rejects_symlink_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "symlink.zip"
            files = package_files()
            with zipfile.ZipFile(path, "w") as archive:
                for name, content in files.items():
                    archive.writestr(name, content)
                archive.writestr("integrity.json", integrity_bytes(files))
                link = zipfile.ZipInfo("claims/linked")
                link.create_system = 3
                link.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link, "../../outside")
            with self.assertRaisesRegex(PackageError, "symbolic link"):
                verify_package(path)

    def test_rejects_duplicate_zip_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "duplicate-entry.zip"
            files = package_files()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                with zipfile.ZipFile(path, "w") as archive:
                    for name, content in files.items():
                        archive.writestr(name, content)
                    archive.writestr("integrity.json", integrity_bytes(files))
                    archive.writestr("audit.json", files["audit.json"])
            with self.assertRaisesRegex(PackageError, "duplicate ZIP entry"):
                verify_package(path)

    def test_rejects_file_hash_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "tampered.zip"
            files = package_files()
            with zipfile.ZipFile(path, "w") as archive:
                for name, content in files.items():
                    if name == "audit.json":
                        content += b" "
                    archive.writestr(name, content)
                archive.writestr("integrity.json", integrity_bytes(files))
            with self.assertRaisesRegex(PackageError, "SHA-256 mismatch"):
                verify_package(path)

    def test_rejects_unlisted_or_extra_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "extra.zip"
            write_zip(path, package_files(), [("notes.txt", b"not covered by manifest")])
            with self.assertRaisesRegex(PackageError, "does not list exactly"):
                verify_package(path)

    def test_rejects_claim_that_points_to_different_finding(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "wrong-finding.zip"
            files = package_files()
            claim = json.loads(files["claims/finding-one.json"])
            claim["finding_id"] = "other-finding"
            files["claims/finding-one.json"] = json.dumps(claim).encode()
            write_zip(path, files)
            with self.assertRaisesRegex(PackageError, "different audit finding"):
                verify_package(path)

    def test_rejects_unknown_source_binding(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "unknown-source.zip"
            files = package_files(source_id="missing-source")
            write_zip(path, files)
            with self.assertRaisesRegex(PackageError, "unknown source"):
                verify_package(path)

    def test_rejects_non_string_premise_source_id_without_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "malformed-source-id.zip"
            files = package_files()
            claim_path = "claims/finding-one.json"
            claim = json.loads(files[claim_path])
            claim["premises"][0]["source_ids"] = [{}]
            files[claim_path] = json.dumps(claim).encode()
            write_zip(path, files)
            with self.assertRaisesRegex(PackageError, "premise source ID is not a valid stable ID"):
                verify_package(path)

    def test_rejects_quote_digest_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "bad-quote.zip"
            write_zip(path, package_files(quote_digest="0" * 64))
            with self.assertRaisesRegex(PackageError, "quoted-source digest does not match"):
                verify_package(path)

    def test_rejects_missing_lean_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "missing-lean.zip"
            files = package_files()
            del files["claims/finding-one.lean"]
            write_zip(path, files)
            with self.assertRaisesRegex(PackageError, "missing Lean source"):
                verify_package(path)


if __name__ == "__main__":
    unittest.main()
