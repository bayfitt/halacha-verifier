from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from jsonschema import Draft202012Validator


SITE = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[3]
MODULE_PATH = SITE / "build_feeds.py"
SPEC = importlib.util.spec_from_file_location("hsa_review_manifest_build_feeds", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load the Human Slop Audit feed builder")
build_feeds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_feeds)

SCHEMA_PATH = REPO / "schema" / "review-manifest-v1.schema.json"
BASE = "https://human-slop-audit.example.site"
FEED_EN = b'<?xml version="1.0"?><rss version="2.0"><channel /></rss>'
FEED_HE = b'<?xml version="1.0"?><rss version="2.0"><channel /></rss>'


def registry_bytes(document: dict) -> bytes:
    return json.dumps(
        document,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def manifest_row(audit_id: str, *, suffix: str = "a") -> dict[str, str]:
    return {
        "audit_id": audit_id,
        "package_sha256": suffix * 64,
        "reviewer_registry_sha256": "b" * 64,
        "bundle_url": f"/reviews/{audit_id}.json",
        "bundle_sha256": "c" * 64,
    }


class ReviewManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema)

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.dist = self.root / "dist"
        self.dist.mkdir()
        self.review_dir = self.dist / "reviews"
        self.review_dir.mkdir()
        self.registry = {
            "schema_version": 1,
            "record_type": "reviewer_key_registry",
            "principals": {},
        }
        raw_registry = registry_bytes(self.registry)
        self.registry_path = self.root / "trusted-reviewer-registry.json"
        self.registry_path.write_bytes(raw_registry)
        self.registry_sha256 = hashlib.sha256(raw_registry).hexdigest()

    def _run_main(self, *args: str) -> int:
        argv = [
            "build_feeds.py",
            "--base-url",
            BASE,
            "--dist",
            str(self.dist),
            *args,
        ]
        with mock.patch.object(sys, "argv", argv):
            return build_feeds.main()

    def _verified_build_result(self, manifest: bytes):
        return ((FEED_EN, FEED_HE), [], manifest)

    def test_schema_accepts_empty_and_populated_manifest(self) -> None:
        empty = {
            "schema_version": 1,
            "record_type": "public_review_manifest",
            "audits": [],
        }
        populated = {
            **empty,
            "audits": [manifest_row("audit-one")],
        }
        self.assertEqual(list(self.validator.iter_errors(empty)), [])
        self.assertEqual(list(self.validator.iter_errors(populated)), [])

    def test_schema_rejects_unknown_fields_and_malformed_values(self) -> None:
        malformed = manifest_row("audit-one")
        malformed["bundle_sha256"] = "A" * 64
        bad_url = manifest_row("audit-two")
        bad_url["bundle_url"] = "https://evil.example/reviews/audit-two.json"
        for document in (
            {
                "schema_version": 1,
                "record_type": "public_review_manifest",
                "audits": [malformed],
            },
            {
                "schema_version": 1,
                "record_type": "public_review_manifest",
                "audits": [bad_url],
            },
            {
                "schema_version": 1,
                "record_type": "public_review_manifest",
                "audits": [],
                "generated_at": "now",
            },
        ):
            with self.subTest(document=document):
                self.assertTrue(list(self.validator.iter_errors(document)))

    def test_validated_sidecars_produce_sorted_manifest_with_raw_byte_hashes(self) -> None:
        items = [
            {
                "id": "audit-zeta",
                "package": {"sha256": "d" * 64},
                "findings": [{"id": "finding-zeta"}],
            },
            {
                "id": "audit-alpha",
                "package": {"sha256": "e" * 64},
                "findings": [{"id": "finding-alpha"}],
            },
        ]
        raw_sidecars = {
            "audit-zeta": b'{ "signed_bundle" : "zeta" }\n',
            "audit-alpha": b'{"signed_bundle":"alpha"}',
        }
        for audit_id, content in raw_sidecars.items():
            (self.review_dir / f"{audit_id}.json").write_bytes(content)

        with mock.patch.object(build_feeds, "validate_review_bundle") as validator:
            audits = build_feeds.validate_public_review_bundles(
                items,
                self.dist,
                reviewer_registry_path=self.registry_path,
                reviewer_registry_sha256=self.registry_sha256,
            )

        self.assertEqual(validator.call_count, 2)
        encoded = build_feeds.render_review_manifest(audits)
        manifest = json.loads(encoded)
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(manifest["record_type"], "public_review_manifest")
        self.assertEqual(
            [row["audit_id"] for row in manifest["audits"]],
            ["audit-alpha", "audit-zeta"],
        )
        by_id = {row["audit_id"]: row for row in manifest["audits"]}
        self.assertEqual(by_id["audit-zeta"]["package_sha256"], "d" * 64)
        self.assertEqual(by_id["audit-alpha"]["package_sha256"], "e" * 64)
        for audit_id, sidecar in raw_sidecars.items():
            with self.subTest(audit_id=audit_id):
                row = by_id[audit_id]
                self.assertEqual(row["reviewer_registry_sha256"], self.registry_sha256)
                self.assertEqual(row["bundle_url"], f"/reviews/{audit_id}.json")
                self.assertEqual(row["bundle_sha256"], hashlib.sha256(sidecar).hexdigest())

    def test_empty_public_set_renders_empty_manifest(self) -> None:
        self.assertEqual(build_feeds.validate_public_review_bundles([], self.dist), [])
        manifest = json.loads(build_feeds.render_review_manifest([]))
        self.assertEqual(manifest, {
            "schema_version": 1,
            "record_type": "public_review_manifest",
            "audits": [],
        })
        self.review_dir.rmdir()
        self.assertEqual(build_feeds.validate_public_review_bundles([], self.dist), [])
        self.review_dir.mkdir()
        (self.review_dir / "stale-audit.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "does not exactly cover"):
            build_feeds.validate_public_review_bundles([], self.dist)

    def test_empty_public_set_rejects_nonregular_review_entries(self) -> None:
        nested = self.review_dir / "nested"
        nested.mkdir()
        with self.assertRaisesRegex(ValueError, "non-regular entry"):
            build_feeds.validate_public_review_bundles([], self.dist)

        nested.rmdir()
        self.review_dir.rmdir()
        external = self.root / "external-reviews"
        external.mkdir()
        try:
            self.review_dir.symlink_to(external, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"directory symlinks are unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "must not be a symbolic link"):
            build_feeds.validate_public_review_bundles([], self.dist)

    def test_manifest_rejects_duplicate_ids_and_mismatched_bundle_urls(self) -> None:
        duplicate = manifest_row("audit-one")
        duplicate_copy = {**duplicate, "bundle_sha256": "d" * 64}
        with self.assertRaisesRegex(ValueError, "duplicate audit IDs"):
            build_feeds.render_review_manifest([duplicate, duplicate_copy])

        mismatch = manifest_row("audit-one")
        mismatch["bundle_url"] = "/reviews/audit-other.json"
        with self.assertRaisesRegex(ValueError, "bundle URL must match"):
            build_feeds.render_review_manifest([mismatch])

    def test_check_mode_compares_exact_manifest_bytes(self) -> None:
        manifest = build_feeds.render_review_manifest([manifest_row("audit-one")])
        for name, content in (("feed.xml", FEED_EN), ("feed-he.xml", FEED_HE)):
            (self.dist / name).write_bytes(content)
        manifest_path = self.dist / build_feeds.REVIEW_MANIFEST_NAME
        manifest_path.write_bytes(manifest)
        with (
            mock.patch.object(build_feeds, "_build_verified", return_value=self._verified_build_result(manifest)),
            mock.patch.object(build_feeds, "build_visualizations"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(self._run_main("--check"), 0)

        manifest_path.write_bytes(manifest + b" ")
        with (
            mock.patch.object(build_feeds, "_build_verified", return_value=self._verified_build_result(manifest)),
            mock.patch.object(build_feeds, "build_visualizations"),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            with self.assertRaises(SystemExit) as raised:
                self._run_main("--check")
        self.assertEqual(raised.exception.code, 2)

    def test_normal_build_atomically_publishes_manifest_with_feeds(self) -> None:
        manifest = build_feeds.render_review_manifest([])
        with (
            mock.patch.object(build_feeds, "_build_verified", return_value=self._verified_build_result(manifest)),
            mock.patch.object(build_feeds, "build_visualizations"),
            contextlib.redirect_stdout(io.StringIO()),
            mock.patch.object(build_feeds.os, "replace", wraps=build_feeds.os.replace) as replace,
        ):
            self.assertEqual(self._run_main(), 0)

        self.assertEqual(replace.call_count, 3)
        self.assertEqual((self.dist / "feed.xml").read_bytes(), FEED_EN)
        self.assertEqual((self.dist / "feed-he.xml").read_bytes(), FEED_HE)
        self.assertEqual((self.dist / build_feeds.REVIEW_MANIFEST_NAME).read_bytes(), manifest)


if __name__ == "__main__":
    unittest.main()
