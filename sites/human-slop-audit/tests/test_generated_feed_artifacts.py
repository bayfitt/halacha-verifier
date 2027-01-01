"""End-to-end checks for checked RSS/Atom artifacts and their attachments."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import test_feed_contract as fixture  # noqa: E402

build_feeds = fixture.build_feeds
REPO = Path(__file__).resolve().parents[3]
DIST = Path(__file__).resolve().parents[1] / "dist"
BASE = "https://human-slop-audit.example.site"
ATOM = "http://www.w3.org/2005/Atom"


def setUpModule():
    # This module imports the fixture helpers directly, so unittest does not
    # invoke the source module's module-level setup on its own.
    fixture.setUpModule()


def tearDownModule():
    fixture.tearDownModule()


class GeneratedFeedArtifactTests(unittest.TestCase):
    def setUp(self):
        # Reuse its synthetic evidence bytes and checker, but point the
        # registry at a record under evaluations/ as required by the gate.
        local_tmp = REPO / "local" / "tmp"
        local_tmp.mkdir(parents=True, exist_ok=True)
        self.registry_temp = tempfile.TemporaryDirectory(
            prefix="hsa-artifact-registry-", dir=local_tmp
        )
        self.addCleanup(self.registry_temp.cleanup)
        record_path = Path(fixture._EVALUATION_TEMP.name) / "evaluation.json"
        record_path.write_bytes(fixture.FIXTURE_EVALUATION_BYTES)
        registry_path = Path(self.registry_temp.name) / "approved-analyzers.json"
        entry = {
            "approval_id": fixture.FIXTURE_APPROVAL_ID,
            **fixture.FIXTURE_ANALYZER_BINDING,
            "evaluation_record": {
                "path": record_path.relative_to(REPO).as_posix(),
                "sha256": fixture.FIXTURE_EVALUATION_SHA256,
            },
        }
        registry_path.write_text(
            json.dumps({"schema_version": 1, "approved_analyzers": [entry]}),
            encoding="utf-8",
        )
        registry_patch = mock.patch.object(build_feeds, "ANALYZER_REGISTRY", registry_path)
        registry_patch.start()
        self.addCleanup(registry_patch.stop)
        loader_patch = mock.patch.object(
            build_feeds,
            "load_approved_analyzers",
            fixture._load_approved_analyzers_with_test_trust,
        )
        loader_patch.start()
        self.addCleanup(loader_patch.stop)
        approval_patch = mock.patch.object(
            build_feeds,
            "require_approved_analyzer",
            fixture._require_approved_analyzer_with_test_trust,
        )
        approval_patch.start()
        self.addCleanup(approval_patch.stop)
        checker_patch = mock.patch.object(
            build_feeds,
            "run_formal_verifier",
            side_effect=fixture.FeedContractTests.accept_synthetic_report,
        )
        checker_patch.start()
        self.addCleanup(checker_patch.stop)

    def _synthetic_dist(self, *, approved=True):
        en = fixture.dataset([fixture.audited_item("en", {})])
        he = fixture.dataset([fixture.audited_item("he", {})])
        if not approved:
            for records in (en, he):
                records["items"][0]["source_analysis"]["approval_id"] = "not-approved"
        local_tmp = REPO / "local" / "tmp"
        local_tmp.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=local_tmp)
        self.addCleanup(temporary.cleanup)
        return fixture.prepare_dist(Path(temporary.name), en, he)

    @staticmethod
    def _rss_items(feed_bytes: bytes, lang: str, base: str = BASE):
        root = ET.fromstring(feed_bytes)
        if root.tag != "rss" or root.get("version") != "2.0":
            raise AssertionError("feed is not RSS 2.0")
        channel = root.find("channel")
        if channel is None:
            raise AssertionError("RSS channel is missing")
        self_link = channel.find(f"{{{ATOM}}}link")
        expected_name = "feed.xml" if lang == "en" else "feed-he.xml"
        if self_link is None or self_link.get("rel") != "self":
            raise AssertionError("Atom self link is missing")
        if self_link.get("href") != f"{base}/{expected_name}":
            raise AssertionError("Atom self link does not identify this feed")
        return channel, channel.findall("item")

    def test_checked_generated_dist_has_valid_xml_and_matching_item_counts(self):
        # Reuse the checked-in feed's declared Site origin, then ensure the
        # artifacts are exactly what the current audit data regenerates.
        existing = ET.parse(DIST / "feed.xml").getroot()
        base = existing.findtext("./channel/link")
        self.assertIsNotNone(base)
        english, hebrew = build_feeds.build(DIST, base)
        for lang, generated in (("en", english), ("he", hebrew)):
            with self.subTest(lang=lang):
                channel, items = self._rss_items(generated, lang, base)
                data = json.loads((DIST / f"audits-{lang}.json").read_text(encoding="utf-8"))
                self.assertEqual(len(items), len(data["items"]))
                self.assertEqual(generated, (DIST / ("feed.xml" if lang == "en" else "feed-he.xml")).read_bytes())
                self.assertEqual(channel.findtext("language"), lang)

    def test_synthetic_checked_records_have_stable_ids_and_bound_attachments(self):
        dist = self._synthetic_dist()
        first = build_feeds.build(dist, BASE, require_verifier_provenance=False)
        second = build_feeds.build(dist, BASE, require_verifier_provenance=False)
        self.assertEqual(first, second)

        for lang, feed_bytes in zip(("en", "he"), first, strict=True):
            with self.subTest(lang=lang):
                _, items = self._rss_items(feed_bytes, lang)
                self.assertEqual(len(items), 1)
                item = items[0]
                guid = item.findtext("guid")
                self.assertEqual(guid, f"urn:halacha-audit:fixture-only-logic:{lang}")
                self.assertEqual(item.findtext("link"), f"{BASE}/?lang={lang}#audit-fixture-only-logic")
                description = item.findtext("description") or ""
                checked_claims = (
                    "Formal replay passed for 1 claim(s)"
                    if lang == "en"
                    else "הבדיקה הפורמלית החוזרת הצליחה עבור 1 טענות"
                )
                self.assertIn(checked_claims, description)

                record = json.loads((dist / f"audits-{lang}.json").read_text(encoding="utf-8"))["items"][0]
                package = record["package"]
                archive_path = dist / "packages" / "fixture-only-logic.zip"
                enclosure = item.find("enclosure")
                self.assertIsNotNone(enclosure)
                self.assertEqual(enclosure.get("type"), "application/zip")
                self.assertEqual(enclosure.get("url"), BASE + package["url"])
                self.assertEqual(enclosure.get("length"), str(package["size_bytes"]))
                archive_bytes = archive_path.read_bytes()
                self.assertEqual(len(archive_bytes), package["size_bytes"])
                self.assertEqual(hashlib.sha256(archive_bytes).hexdigest(), package["sha256"])

    def test_unapproved_analyzer_never_generates_feed_entries(self):
        dist = self._synthetic_dist(approved=False)
        with self.assertRaisesRegex(ValueError, "source analyzer is not approved for public publication"):
            build_feeds.build(dist, BASE, require_verifier_provenance=False)


if __name__ == "__main__":
    unittest.main()
