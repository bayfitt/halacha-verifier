from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock


REPO = Path(__file__).resolve().parents[3]
BUILDER_PATH = REPO / "sites" / "human-slop-audit" / "build_feeds.py"
SPEC = importlib.util.spec_from_file_location("hsa_build_feeds_verifier_trust", BUILDER_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load the Human Slop Audit feed builder")
build_feeds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_feeds)


def verifier_report(archive_sha256: str) -> dict:
    return {
        "schema_version": build_feeds.FORMAL_REPORT_SCHEMA_VERSION,
        "material_claim_inventory_complete": True,
        "audit_sha256": archive_sha256,
        "claims_checked": 0,
        "proposition_formalizations_checked": 0,
        "atom_formalizations_checked": 0,
        "source_mappings_checked": 0,
        "lean_checks": 0,
        "solver_checks": 0,
        "mm0_checks": 0,
        "sandboxed": True,
        "tool_versions": {
            "lean": "Lean test fixture",
            "lake": "Lake test fixture",
            "cvc5": "cvc5 test fixture",
            "cvc5_binary_sha256": build_feeds.CVC5_BINARY_SHA256,
            "bubblewrap": "bubblewrap test fixture",
        },
        "findings": [],
    }


class TrustedVerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="hsa-verifier-trust-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "repo"
        self.trusted_path = self.root / build_feeds.VERIFIER_RELATIVE_PATH
        self.receipt_path = self.root / build_feeds.VERIFIER_DIGEST_RELATIVE_PATH
        self.trusted_path.parent.mkdir(parents=True)
        self.trusted_bytes = b"fixed repo-local verifier image bytes"
        self.trusted_path.write_bytes(self.trusted_bytes)
        self.trusted_path.chmod(0o755)
        self.receipt_path.write_text(
            hashlib.sha256(self.trusted_bytes).hexdigest() + "\n", encoding="ascii"
        )

    def item(self) -> dict:
        return {"findings": []}

    def test_environment_verifier_cannot_replace_fixed_sealed_binary(self) -> None:
        fake_path = Path(self.temporary.name) / "fake-verifier"
        fake_bytes = b"environment-controlled fake verifier"
        fake_path.write_bytes(fake_bytes)
        fake_path.chmod(0o755)
        archive_sha256 = "a" * 64
        observed: dict[str, object] = {}

        def invoke(command: list[str], **kwargs: object) -> mock.Mock:
            pass_fds = kwargs["pass_fds"]
            self.assertIsInstance(pass_fds, tuple)
            self.assertEqual(len(pass_fds), 1)
            verifier_fd = pass_fds[0]
            self.assertEqual(command[0], f"/proc/self/fd/{verifier_fd}")
            observed["executed_bytes"] = Path(command[0]).read_bytes()
            observed["command"] = command
            return mock.Mock(
                returncode=0,
                stdout=json.dumps(verifier_report(archive_sha256)),
                stderr="",
            )

        with (
            mock.patch.object(build_feeds, "REPO_ROOT", self.root),
            mock.patch.dict(os.environ, {"HALACHA_VERIFIER": str(fake_path)}),
            mock.patch.object(build_feeds.subprocess, "run", side_effect=invoke) as run,
        ):
            report = build_feeds.run_formal_verifier(
                Path("package.zip"), archive_sha256, self.item(), [],
                require_verifier_provenance=True,
            )

        self.assertEqual(observed["executed_bytes"], self.trusted_bytes)
        self.assertNotEqual(observed["executed_bytes"], fake_bytes)
        self.assertEqual(report["_verified_checker_sha256"], hashlib.sha256(self.trusted_bytes).hexdigest())
        run.assert_called_once()

    def test_wrong_digest_receipt_fails_before_any_checker_runs(self) -> None:
        self.receipt_path.write_text("0" * 64 + "\n", encoding="ascii")
        with (
            mock.patch.object(build_feeds, "REPO_ROOT", self.root),
            mock.patch.object(build_feeds.subprocess, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "do not match the build digest receipt"):
                build_feeds.run_formal_verifier(
                    Path("package.zip"), "a" * 64, self.item(), [],
                    require_verifier_provenance=True,
                )
        run.assert_not_called()

    def test_missing_or_malformed_receipt_fails_closed(self) -> None:
        self.receipt_path.unlink()
        with mock.patch.object(build_feeds, "REPO_ROOT", self.root):
            with self.assertRaisesRegex(ValueError, "digest receipt is missing"):
                build_feeds.verifier_snapshot(require_provenance=True)

            self.receipt_path.write_text("sha256:" + "a" * 64 + "\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "one lowercase SHA-256 value"):
                build_feeds.verifier_snapshot(require_provenance=True)

    def test_command_line_build_requires_provenance_mode(self) -> None:
        dist = Path(self.temporary.name) / "dist"
        dist.mkdir()
        expected_feed = b"<rss/>"
        expected_manifest = build_feeds.render_review_manifest([])
        (dist / "feed.xml").write_bytes(expected_feed)
        (dist / "feed-he.xml").write_bytes(expected_feed)
        (dist / build_feeds.REVIEW_MANIFEST_NAME).write_bytes(expected_manifest)
        with (
            mock.patch.object(
                build_feeds,
                "_build_verified",
                return_value=((expected_feed, expected_feed), [], expected_manifest),
            ) as build,
            mock.patch.object(build_feeds, "build_visualizations") as visualizations,
            mock.patch.object(sys, "argv", ["build_feeds.py", "--base-url", "https://example.test", "--dist", str(dist), "--check"]),
        ):
            self.assertEqual(build_feeds.main(), 0)
        build.assert_called_once_with(
            dist,
            "https://example.test",
            require_verifier_provenance=True,
            reviewer_registry_path=None,
            reviewer_registry_sha256=None,
        )
        visualizations.assert_called_once_with([], dist, check=True)


if __name__ == "__main__":
    unittest.main()
