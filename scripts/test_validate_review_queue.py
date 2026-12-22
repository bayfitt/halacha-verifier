#!/usr/bin/env python3
"""Regression checks for malformed and hostile review-queue manifests."""

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_review_queue as validator  # noqa: E402


def unit(unit_id: str, parent_id: str | None = None) -> dict[str, object]:
    record: dict[str, object] = {
        "id": unit_id,
        "source_id": "source-1",
        "kind": "standalone_essay",
        "title": {"en": "Essay", "he": "מאמר"},
        "contributors": [{
            "name": "Named author",
            "role": "author",
            "entity_kind": "human",
            "evidence_url": f"https://example.test/articles/{unit_id}",
            "byline_evidence": "Publisher page names the author.",
            "state": "publisher_page_checked",
        }],
        "boundary": {
            "kind": "whole_document",
            "description": {"en": "Complete article", "he": "מאמר שלם"},
            "evidence_url": f"https://example.test/articles/{unit_id}",
            "state": "publisher_page_checked",
        },
        "source_url": f"https://example.test/articles/{unit_id}",
        "status": "queued",
        "reason": {"en": "Complete essay", "he": "מאמר שלם"},
    }
    if parent_id is not None:
        record["parent_id"] = parent_id
    return record


def inventory(units: list[dict[str, object]] | None = None) -> dict[str, object]:
    return {
        "schema_version": 2,
        "id": "sample-inventory",
        "publication": {
            "title": {"en": "Publication", "he": "פרסום"},
            "publisher": {"en": "Publisher", "he": "מו״ל"},
            "issue_date_label": {"en": "December 2026", "he": "דצמבר 2026"},
            "gregorian_publication_date": None,
            "inventory_basis": {"en": "Complete contents list", "he": "רשימת תוכן מלאה"},
            "contents_url": "https://example.test/contents",
            "inventory_complete": True,
        },
        "queue_notice": {"en": "Queue only", "he": "תור בלבד"},
        "units": units if units is not None else [unit("essay")],
        "scan_false_positives": [],
    }


class ReviewQueueValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = Path(__file__).resolve().parents[1] / "local" / "tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="queue-validator-", dir=temp_root)
        self.root = Path(self.temp.name)
        self.queue = self.root / "queue"
        self.queue.mkdir()
        self.globals = mock.patch.multiple(validator, ROOT=self.root, QUEUE_DIR=self.queue)
        self.globals.start()
        self.addCleanup(self.globals.stop)
        self.addCleanup(self.temp.cleanup)

    def write(self, name: str, value: object) -> Path:
        path = self.queue / name
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return path

    def test_accepts_valid_manifest(self) -> None:
        path = self.write("valid.json", inventory())
        self.assertEqual(
            validator.check_file(path, queue_dir=self.queue, root=self.root),
            (1, 0),
        )

    def test_complete_work_requires_explicit_source_id_and_checked_boundary(self) -> None:
        for kind in ("complete_teshuvah", "standalone_essay"):
            with self.subTest(kind=kind):
                record = unit("responsum")
                record["kind"] = kind
                record.pop("source_id")
                path = self.write(f"missing-source-id-{kind}.json", inventory([record]))
                with self.assertRaisesRegex(ValueError, "needs an explicit stable source id"):
                    validator.check_file(path)

                record["source_id"] = "responsum-1"
                record.pop("boundary")
                path = self.write(f"missing-boundary-{kind}.json", inventory([record]))
                with self.assertRaisesRegex(ValueError, "needs a source boundary record"):
                    validator.check_file(path)

                record["boundary"] = {
                    "kind": "reply_letter",
                    "description": {"en": "Complete reply", "he": "תשובה שלמה"},
                    "evidence_url": "https://example.test/articles/responsum",
                    "state": "feed_observed",
                }
                path = self.write(f"unverified-boundary-{kind}.json", inventory([record]))
                with self.assertRaisesRegex(ValueError, "needs a checked source boundary"):
                    validator.check_file(path)

    def test_accepts_book_parent_with_complete_siman_child(self) -> None:
        # Synthetic contract fixture only; it must not become a live queue item
        # without publisher evidence for a real book and unit boundary.
        book = unit("book")
        book.update(
            {
                "kind": "whole_work",
                "title": {"en": "Publisher book record", "he": "רישום ספר אצל המו״ל"},
                "reason": {"en": "Book-level coverage", "he": "כיסוי ברמת הספר"},
                "boundary": {
                    "kind": "whole_document",
                    "description": {"en": "Book-level unit", "he": "יחידה ברמת הספר"},
                    "evidence_url": "https://example.test/books/42",
                    "state": "publisher_page_checked",
                },
                "source_url": "https://example.test/books/42",
            }
        )
        siman = unit("siman-217", "book")
        siman.update(
            {
                "kind": "complete_siman",
                "title": {"en": "Complete Siman 217", "he": "סימן רי״ז שלם"},
                "reason": {"en": "Separate complete-siman child unit", "he": "יחידת בת נפרדת של סימן שלם"},
                "boundary": {
                    "kind": "page_range",
                    "description": {"en": "Complete Siman 217", "he": "סימן רי״ז שלם"},
                    "evidence_url": "https://example.test/books/42#siman-217",
                    "state": "publisher_page_checked",
                },
                "source_url": "https://example.test/books/42#siman-217",
            }
        )
        path = self.write("synthetic-book-parent.json", inventory([book, siman]))

        self.assertEqual(validator.check_file(path), (2, 0))

    def test_queued_items_require_publisher_checked_human_or_institutional_author(self) -> None:
        for entity_kind, state in (("system", "publisher_page_checked"), ("human", "feed_observed")):
            record = unit("essay")
            record["contributors"][0]["entity_kind"] = entity_kind
            record["contributors"][0]["state"] = state
            path = self.write(f"ineligible-{entity_kind}-{state}.json", inventory([record]))
            with self.subTest(entity_kind=entity_kind, state=state):
                expected = "must remain in review" if state == "feed_observed" else "needs a publisher-page-checked"
                with self.assertRaisesRegex(ValueError, expected):
                    validator.check_file(path)

        institution = unit("institutional-essay")
        institution["contributors"][0]["entity_kind"] = "institution"
        path = self.write("institutional-author.json", inventory([institution]))
        self.assertEqual(validator.check_file(path), (1, 0))

    def test_feed_observed_candidates_are_only_in_review(self) -> None:
        record = unit("feed-candidate")
        record["status"] = "in_review"
        record["contributors"][0]["state"] = "feed_observed"
        path = self.write("feed-candidate.json", inventory([record]))
        self.assertEqual(validator.check_file(path), (1, 0))

        record["status"] = "excluded"
        path = self.write("feed-excluded.json", inventory([record]))
        with self.assertRaisesRegex(ValueError, "must remain in review"):
            validator.check_file(path)

    def test_non_complete_queued_item_may_omit_boundary(self) -> None:
        record = unit("essay")
        record["kind"] = "research_essay"
        record.pop("boundary")
        path = self.write("no-boundary-essay.json", inventory([record]))
        self.assertEqual(validator.check_file(path), (1, 0))

    def test_rejects_malformed_record_shapes_with_validation_error(self) -> None:
        cases: list[tuple[str, object]] = []
        cases.append(("root-list", []))

        boolean_schema_version = inventory()
        boolean_schema_version["schema_version"] = True
        cases.append(("boolean-schema-version", boolean_schema_version))

        publication_list = inventory()
        publication_list["publication"] = []
        cases.append(("publication-list", publication_list))

        scalar_unit = inventory()
        scalar_unit["units"] = ["not an object"]
        cases.append(("scalar-unit", scalar_unit))

        list_status = inventory()
        list_status["units"] = [unit("essay")]
        list_status["units"][0]["status"] = []
        cases.append(("list-status", list_status))

        bad_title = inventory()
        bad_title["units"] = [unit("essay")]
        bad_title["units"][0]["title"] = "not localized"
        cases.append(("bad-title", bad_title))

        missing_publication_title = inventory()
        missing_publication_title["publication"].pop("title")
        cases.append(("missing-publication-title", missing_publication_title))

        invalid_publication_date = inventory()
        invalid_publication_date["publication"]["gregorian_publication_date"] = "2026-02-30"
        cases.append(("invalid-publication-date", invalid_publication_date))

        missing_publication_date = inventory()
        missing_publication_date["publication"].pop("gregorian_publication_date")
        cases.append(("missing-publication-date", missing_publication_date))

        extra_inventory_property = inventory()
        extra_inventory_property["unexpected"] = True
        cases.append(("extra-inventory-property", extra_inventory_property))

        extra_unit_property = inventory()
        extra_unit_property["units"] = [unit("essay")]
        extra_unit_property["units"][0]["unexpected"] = True
        cases.append(("extra-unit-property", extra_unit_property))

        extra_localized_property = inventory()
        extra_localized_property["units"] = [unit("essay")]
        extra_localized_property["units"][0]["title"]["fr"] = "Article"
        cases.append(("extra-localized-property", extra_localized_property))

        null_parent_id = inventory()
        null_parent_id["units"] = [unit("essay")]
        null_parent_id["units"][0]["parent_id"] = None
        cases.append(("null-parent-id", null_parent_id))

        null_audit_id = inventory()
        null_audit_id["units"] = [unit("essay")]
        null_audit_id["units"][0]["audit_id"] = None
        cases.append(("null-audit-id", null_audit_id))

        bad_authors = inventory()
        bad_authors["units"] = [unit("essay")]
        bad_authors["units"][0]["authors"] = 7
        cases.append(("bad-authors", bad_authors))

        bad_parent = inventory()
        bad_parent["units"] = [unit("essay")]
        bad_parent["units"][0]["parent_id"] = ["other"]
        cases.append(("bad-parent", bad_parent))

        bad_fp_list = inventory()
        bad_fp_list["scan_false_positives"] = "not a list"
        cases.append(("bad-fp-list", bad_fp_list))

        bad_fp_item = inventory()
        bad_fp_item["scan_false_positives"] = [False]
        cases.append(("bad-fp-item", bad_fp_item))

        invalid_port = inventory()
        invalid_port["units"] = [unit("essay")]
        invalid_port["units"][0]["source_url"] = "https://example.test:bad/essay"
        cases.append(("invalid-port", invalid_port))

        for filename, data in cases:
            with self.subTest(filename=filename):
                path = self.write(f"{filename}.json", data)
                with self.assertRaises(ValueError):
                    validator.check_file(path)

    def test_rejects_duplicate_json_keys(self) -> None:
        path = self.queue / "duplicate.json"
        path.write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate JSON object key"):
            validator.check_file(path)

    def test_main_reports_invalid_utf8_as_a_validation_failure(self) -> None:
        path = self.queue / "invalid-utf8.json"
        path.write_bytes(b"\xff\xfe")
        stderr = io.StringIO()
        with mock.patch("sys.stderr", stderr):
            self.assertEqual(validator.main(), 1)
        self.assertIn("review queue validation failed", stderr.getvalue())

    def test_rejects_parent_cycles_with_stable_path(self) -> None:
        records = [unit("a", "b"), unit("b", "c"), unit("c", "a")]
        path = self.write("cycle.json", inventory(records))
        with self.assertRaisesRegex(ValueError, r"parent cycle: a -> b -> c -> a"):
            validator.check_file(path)
        with self.assertRaisesRegex(ValueError, r"parent cycle: a -> b -> c -> a"):
            validator.check_file(path)

    def test_rejects_external_and_symlinked_manifest_paths(self) -> None:
        outside = self.root / "outside.json"
        outside.write_text(json.dumps(inventory()), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "escapes the queue directory"):
            validator.check_file(outside, queue_dir=self.queue, root=self.root)

        linked = self.queue / "linked.json"
        linked.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "must not be a symlink"):
            validator.check_file(linked, queue_dir=self.queue, root=self.root)

    def test_rejects_symlinked_queue_directory(self) -> None:
        outside_queue = self.root / "outside-queue"
        outside_queue.mkdir()
        linked_queue = self.root / "queue-link"
        linked_queue.symlink_to(outside_queue, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "queue directory must not be a symlink"):
            validator.queue_file(
                outside_queue / "manifest.json",
                queue_dir=linked_queue,
                root=self.root,
            )

    def test_accepts_current_curated_inventories(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        queue_dir = repo_root / "queue"
        with mock.patch.multiple(validator, ROOT=repo_root, QUEUE_DIR=queue_dir):
            for path in sorted(queue_dir.glob("*.json")):
                with self.subTest(path=path.name):
                    self.assertGreater(validator.check_file(path)[0], 0)


if __name__ == "__main__":
    unittest.main()
