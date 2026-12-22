import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "validate_review_queue", REPO / "scripts" / "validate_review_queue.py"
)
validate_review_queue = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validate_review_queue)

BUILDER_SPEC = importlib.util.spec_from_file_location(
    "build_review_queue", REPO / "scripts" / "build_review_queue.py"
)
build_review_queue = importlib.util.module_from_spec(BUILDER_SPEC)
BUILDER_SPEC.loader.exec_module(build_review_queue)

FEEDS_SPEC = importlib.util.spec_from_file_location(
    "build_feeds", REPO / "sites" / "human-slop-audit" / "build_feeds.py"
)
build_feeds = importlib.util.module_from_spec(FEEDS_SPEC)
FEEDS_SPEC.loader.exec_module(build_feeds)


def inventory(source_url, source_id):
    return {
        "schema_version": 2,
        "id": "source-id-fixture",
        "publication": {
            "title": {"en": "Fixture", "he": "בדיקה"},
            "publisher": {"en": "Publisher", "he": "מו״ל"},
            "issue_date_label": {"en": "2026", "he": "2026"},
            "gregorian_publication_date": None,
            "contents_url": "https://publisher.example.org/contents",
            "inventory_basis": {"en": "Fixture basis", "he": "בסיס בדיקה"},
            "inventory_complete": True,
        },
        "queue_notice": {"en": "Queue only", "he": "תור בלבד"},
        "units": [
            {
                "id": "source-id-fixture-unit",
                "source_id": source_id,
                "kind": "complete_siman",
                "title": {"en": "Siman 217", "he": "סימן רי״ז"},
                "source_url": source_url,
                "status": "queued",
                "reason": {"en": "Complete unit", "he": "יחידה שלמה"},
                "contributors": [{"name": "Named author", "role": "author", "entity_kind": "human", "evidence_url": "https://publisher.example.org/contents", "byline_evidence": "The publisher identifies Named author.", "state": "publisher_page_checked"}],
                "boundary": {"kind": "page_range", "description": {"en": "Pages 1–3 form the complete unit.", "he": "עמודים 1–3 הם היחידה השלמה."}, "evidence_url": "https://publisher.example.org/contents", "state": "publisher_page_checked"},
            }
        ],
    }


class ReviewQueueSourceIdTests(unittest.TestCase):
    def check(self, data):
        with tempfile.TemporaryDirectory(prefix="review-queue-source-id-") as temp:
            root = Path(temp)
            queue_dir = root / "queue"
            queue_dir.mkdir()
            path = queue_dir / "inventory.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            return validate_review_queue.check_file(path, root=root, queue_dir=queue_dir)

    def test_opaque_source_id_allows_canonical_path_url(self):
        self.assertEqual(
            self.check(
                inventory(
                    "https://www.etzion.org.il/en/halakha/orach-chaim/siman-217",
                    "etzion-siman-217",
                )
            ),
            (1, 0),
        )

    def test_numeric_source_id_still_matches_publisher_query_id(self):
        self.assertEqual(
            self.check(
                inventory(
                    "https://www.machonso.org/hamaayan/?id=3073",
                    "3073",
                )
            ),
            (1, 0),
        )
        with self.assertRaisesRegex(ValueError, "does not match its publisher URL"):
            self.check(
                inventory(
                    "https://www.machonso.org/hamaayan/?id=3074",
                    "3073",
                )
            )

    def test_unknown_unit_kind_is_rejected(self):
        data = inventory("https://publisher.example.org/siman-217", "siman-217")
        data["units"][0]["kind"] = "complete_siman_typo"
        with self.assertRaisesRegex(ValueError, "invalid work-unit kind"):
            self.check(data)

    def _build_site_queue(self, units):
        data = inventory("https://publisher.example.org/book/42", "book-42")
        data["id"] = "book-42-inventory"
        data["publication"]["gregorian_publication_date"] = None
        data["units"] = units
        with tempfile.TemporaryDirectory(prefix="review-queue-site-build-") as temp:
            queue_dir = Path(temp) / "queue"
            queue_dir.mkdir()
            (queue_dir / "book-42.json").write_text(json.dumps(data), encoding="utf-8")
            # The builder reads only this isolated, temporary fixture directory.
            original_queue_dir = build_review_queue.QUEUE_DIR
            try:
                build_review_queue.QUEUE_DIR = queue_dir
                return build_review_queue.build_queue()
            finally:
                build_review_queue.QUEUE_DIR = original_queue_dir

    @staticmethod
    def _unit(unit_id, kind, *, source_id="book-42", parent_id=None):
        unit = {
            "id": unit_id,
            "kind": kind,
            "title": {"en": unit_id, "he": "יחידה"},
            "source_url": "https://publisher.example.org/book/42",
            "status": "queued",
            "reason": {"en": "Complete identified work", "he": "יחידה מזוהה"},
            "source_id": source_id,
            "contributors": [{"name": "Named author", "role": "author", "entity_kind": "human", "evidence_url": "https://publisher.example.org/byline", "byline_evidence": "The publisher identifies Named author.", "state": "publisher_page_checked"}],
        }
        if kind in {"whole_work", "complete_siman", "complete_teshuvah", "self_contained_chapter", "standalone_essay"}:
            unit["boundary"] = {"kind": "section_heading", "description": {"en": "Publisher identifies this complete unit.", "he": "המוציא לאור מזהה יחידה שלמה זו."}, "evidence_url": "https://publisher.example.org/book/42", "state": "publisher_page_checked"}
        if parent_id is not None:
            unit["parent_id"] = parent_id
        return unit

    def test_site_build_preserves_complete_unit_kind_source_and_parent(self):
        queue = self._build_site_queue(
            [
                self._unit("whole-book", "whole_work"),
                self._unit(
                    "siman-217", "complete_siman", parent_id="whole-book"
                ),
                self._unit(
                    "teshuvah-31", "complete_teshuvah", parent_id="whole-book"
                ),
                self._unit(
                    "chapter-4", "self_contained_chapter", parent_id="whole-book"
                ),
                self._unit("essay-5", "standalone_essay", parent_id="whole-book"),
            ]
        )

        units = queue["issues"][0]["units"]
        self.assertEqual(
            [(unit["id"], unit["kind"], unit["source_id"], unit.get("parent_id"))
             for unit in units],
            [
                ("whole-book", "whole_work", "book-42", None),
                ("siman-217", "complete_siman", "book-42", "whole-book"),
                ("teshuvah-31", "complete_teshuvah", "book-42", "whole-book"),
                ("chapter-4", "self_contained_chapter", "book-42", "whole-book"),
                ("essay-5", "standalone_essay", "book-42", "whole-book"),
            ],
        )

    def test_site_build_requires_stable_source_id_for_complete_units(self):
        for kind in (
            "complete_siman",
            "complete_teshuvah",
            "self_contained_chapter",
            "whole_work",
        ):
            with self.subTest(kind=kind):
                unit = self._unit("complete-unit", kind, source_id=None)
                unit.pop("source_id")
                with self.assertRaisesRegex(ValueError, "stable source id"):
                    self._build_site_queue([unit])

    def test_site_rejects_standalone_essay_without_source_id(self):
        unit = self._unit("essay-5", "standalone_essay", source_id=None)
        unit.pop("source_id")
        with self.assertRaisesRegex(ValueError, "needs a stable source id"):
            self._build_site_queue([unit])

    def test_site_build_rejects_parent_from_different_publication(self):
        with self.assertRaisesRegex(ValueError, "share its parent source id"):
            self._build_site_queue(
                [
                    self._unit("whole-book", "whole_work", source_id="book-42"),
                    self._unit(
                        "siman-217",
                        "complete_siman",
                        source_id="different-book",
                        parent_id="whole-book",
                    ),
                ]
            )


if __name__ == "__main__":
    unittest.main()
