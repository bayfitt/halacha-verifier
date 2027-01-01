import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

MODULE_PATH = Path(__file__).resolve().parents[1] / "build_feeds.py"
SPEC = importlib.util.spec_from_file_location("build_feeds_review_gate_test", MODULE_PATH)
build_feeds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_feeds)


def canonical_bytes(document):
    return json.dumps(
        document,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def review_item():
    return {
        "id": "audit-one",
        "package": {"sha256": "a" * 64},
        "findings": [{"id": "claim-one"}],
        "_package_review_issue_ids": {"claim-one": ["later-gap", "first-gap"]},
    }


class PublicReviewGateTests(unittest.TestCase):
    def setUp(self):
        temp_root = Path(__file__).resolve().parents[3] / "local" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(
            prefix="hsa-public-review-gate-test-",
            dir=temp_root,
        )
        self.addCleanup(self.temp.cleanup)
        self.env_patch = mock.patch.dict(os.environ, {}, clear=True)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.root = Path(self.temp.name)
        self.dist = self.root / "dist"
        self.dist.mkdir()
        self.review_dir = self.dist / "reviews"
        self.review_dir.mkdir()
        self.registry = {
            "schema_version": 1,
            "record_type": "reviewer_key_registry",
            "principals": {"coordinator": {"active": True, "public_key": "0" * 64, "roles": ["coordinator"]}},
        }
        self.registry_path = self.root / "trusted-reviewer-registry.json"
        self.registry_path.write_bytes(canonical_bytes(self.registry))
        self.registry_sha256 = hashlib.sha256(canonical_bytes(self.registry)).hexdigest()
        (self.review_dir / "audit-one.json").write_text("{}", encoding="utf-8")

    def test_nonempty_public_set_requires_external_trusted_registry(self):
        with self.assertRaisesRegex(ValueError, "external reviewer registry"):
            build_feeds.validate_public_review_bundles([review_item()], self.dist)

    def test_empty_public_set_does_not_require_review_trust_material(self):
        (self.review_dir / "audit-one.json").unlink()
        build_feeds.validate_public_review_bundles([], self.dist)

    def test_registry_pin_and_package_derived_inventory_reach_validator(self):
        with mock.patch.object(build_feeds, "validate_review_bundle") as validator:
            build_feeds.validate_public_review_bundles(
                [review_item()],
                self.dist,
                reviewer_registry_path=self.registry_path,
                reviewer_registry_sha256=self.registry_sha256,
            )

        validator.assert_called_once_with(
            {},
            self.registry,
            expected_registry_sha256=self.registry_sha256,
            audit_id="audit-one",
            package_sha256="a" * 64,
            finding_ids=["claim-one"],
            issue_ids_by_finding={"claim-one": ["later-gap", "first-gap"]},
        )

    def test_registry_pin_uses_canonical_record_digest(self):
        self.registry_path.write_text(
            json.dumps(self.registry, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        with mock.patch.object(build_feeds, "validate_review_bundle") as validator:
            build_feeds.validate_public_review_bundles(
                [review_item()],
                self.dist,
                reviewer_registry_path=self.registry_path,
                reviewer_registry_sha256=self.registry_sha256,
            )
        validator.assert_called_once()

    def test_wrong_registry_pin_blocks_publication(self):
        with self.assertRaisesRegex(ValueError, "does not match its protected SHA-256"):
            build_feeds.validate_public_review_bundles(
                [review_item()],
                self.dist,
                reviewer_registry_path=self.registry_path,
                reviewer_registry_sha256="f" * 64,
            )

    def test_reviewer_registry_cannot_live_in_public_site_tree(self):
        public_registry = self.dist / "reviewer-registry.json"
        public_registry.write_bytes(canonical_bytes(self.registry))
        with self.assertRaisesRegex(ValueError, "outside the public Site"):
            build_feeds.validate_public_review_bundles(
                [review_item()],
                self.dist,
                reviewer_registry_path=public_registry,
                reviewer_registry_sha256=self.registry_sha256,
            )

    def test_review_directory_must_exactly_cover_public_audits(self):
        (self.review_dir / "extra.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "does not exactly cover"):
            build_feeds.validate_public_review_bundles(
                [review_item()],
                self.dist,
                reviewer_registry_path=self.registry_path,
                reviewer_registry_sha256=self.registry_sha256,
            )

    def test_duplicate_registry_keys_are_rejected_before_validation(self):
        self.registry_path.write_text(
            '{"schema_version":1,"schema_version":1,"record_type":"reviewer_key_registry","principals":{}}',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "duplicate JSON object key"):
            build_feeds.validate_public_review_bundles(
                [review_item()],
                self.dist,
                reviewer_registry_path=self.registry_path,
                reviewer_registry_sha256=hashlib.sha256(
                    canonical_bytes(self.registry)
                ).hexdigest(),
            )

    def test_review_bundle_must_be_regular_file_inside_site(self):
        (self.review_dir / "audit-one.json").unlink()
        outside = self.root / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        (self.review_dir / "audit-one.json").symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "non-regular entry"):
            build_feeds.validate_public_review_bundles(
                [review_item()],
                self.dist,
                reviewer_registry_path=self.registry_path,
                reviewer_registry_sha256=self.registry_sha256,
            )


if __name__ == "__main__":
    unittest.main()
