import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "build_review_queue", REPO / "scripts" / "build_review_queue.py"
)
build_review_queue = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_review_queue)


def localized(en: str, he: str) -> dict[str, str]:
    return {"en": en, "he": he}


def inventory(inventory_id: str, unit_id: str = "unit-one") -> dict:
    return {
        "schema_version": 2,
        "id": inventory_id,
        "publication": {
            "title": localized("Publication", "פרסום"),
            "publisher": localized("Publisher", "מוציא לאור"),
            "issue_date_label": localized("2026", "תשפ״ז"),
            "gregorian_publication_date": None,
            "contents_url": "https://publisher.example.org/contents",
            "inventory_basis": localized("Complete contents page", "תוכן מלא"),
            "inventory_complete": True,
        },
        "queue_notice": localized("Editorial queue", "תור עריכה"),
        "units": [
            {
                "id": unit_id,
                "source_id": "source-one",
                "kind": "complete_teshuvah",
                "title": localized("A complete responsum", "תשובה שלמה"),
                "contributors": [{
                    "name": "Named author",
                    "role": "author",
                    "entity_kind": "human",
                    "evidence_url": "https://publisher.example.org/responsum/1",
                    "byline_evidence": "Publisher page names the author.",
                    "state": "publisher_page_checked",
                }],
                "boundary": {
                    "kind": "reply_letter",
                    "description": localized("Complete published reply letter", "מכתב תשובה שלם שפורסם"),
                    "evidence_url": "https://publisher.example.org/responsum/1",
                    "state": "publisher_page_checked",
                },
                "source_url": "https://publisher.example.org/responsum/1",
                "status": "queued",
                "reason": localized("Complete unit", "יחידה שלמה"),
            }
        ],
    }


class ReviewQueueBuilderTests(unittest.TestCase):
    def build_from(self, records: list[tuple[str, object]]) -> dict:
        with tempfile.TemporaryDirectory(prefix="review-queue-builder-") as temp:
            queue_dir = Path(temp)
            for filename, value in records:
                path = queue_dir / filename
                if isinstance(value, str):
                    path.write_text(value, encoding="utf-8")
                else:
                    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            with patch.object(build_review_queue, "QUEUE_DIR", queue_dir):
                return build_review_queue.build_queue()

    def render_from(self, records: list[tuple[str, object]]) -> str:
        with tempfile.TemporaryDirectory(prefix="review-queue-builder-") as temp:
            queue_dir = Path(temp)
            for filename, value in records:
                path = queue_dir / filename
                if isinstance(value, str):
                    path.write_text(value, encoding="utf-8")
                else:
                    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
            with patch.object(build_review_queue, "QUEUE_DIR", queue_dir):
                return build_review_queue.render()

    def test_inventory_order_is_lexical_and_unit_order_is_preserved(self) -> None:
        first = inventory("inventory-a", "unit-a")
        second = inventory("inventory-b", "unit-b")
        second["units"].append({**second["units"][0], "id": "unit-b-second"})
        queue = self.build_from([("z.json", second), ("a.json", first)])
        self.assertEqual([issue["id"] for issue in queue["issues"]], ["inventory-a", "inventory-b"])
        self.assertEqual(
            [unit["id"] for unit in queue["issues"][1]["units"]],
            ["unit-b", "unit-b-second"],
        )

    def test_render_is_independent_of_json_object_key_order(self) -> None:
        first = inventory("inventory-a")
        second = inventory("inventory-a")
        second["publication"] = dict(reversed(list(second["publication"].items())))
        second["publication"]["title"] = dict(reversed(list(second["publication"]["title"].items())))
        second["units"][0] = dict(reversed(list(second["units"][0].items())))
        second["units"][0]["title"] = dict(reversed(list(second["units"][0]["title"].items())))
        first_json = json.dumps(first, ensure_ascii=False)
        second_json = json.dumps(second, ensure_ascii=False)
        self.assertNotEqual(first_json, second_json)
        first_rendered = self.render_from([("inventory.json", first)])
        second_rendered = self.render_from([("inventory.json", second)])
        self.assertEqual(first_rendered, second_rendered)

    def test_duplicate_inventory_id_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "duplicate inventory id"):
            self.build_from(
                [("one.json", inventory("same-id", "unit-one")),
                 ("two.json", inventory("same-id", "unit-two"))]
            )

    def test_duplicate_json_object_key_is_rejected(self) -> None:
        raw = '{"schema_version":1,"schema_version":1}'
        with self.assertRaisesRegex(ValueError, "duplicate JSON object key 'schema_version'"):
            self.build_from([("inventory.json", raw)])

    def test_schema_fields_and_gregorian_date_are_checked(self) -> None:
        data = inventory("inventory-a")
        data["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "inventory has unsupported field"):
            self.build_from([("inventory.json", data)])

        data = inventory("inventory-a")
        data["publication"]["gregorian_publication_date"] = "2026-02-30"
        with self.assertRaisesRegex(ValueError, "Gregorian publication date must be an ISO date or null"):
            self.build_from([("inventory.json", data)])

        data = inventory("inventory-a")
        data["units"][0]["boundary"] = None
        with self.assertRaisesRegex(ValueError, "boundary must be an object"):
            self.build_from([("inventory.json", data)])

    def test_complete_work_units_require_explicit_source_ids(self) -> None:
        for kind in (
            "complete_siman", "complete_teshuvah", "self_contained_chapter", "standalone_essay", "whole_work",
        ):
            data = inventory("inventory-a")
            data["units"][0]["kind"] = kind
            del data["units"][0]["source_id"]
            with self.subTest(kind=kind, source_id="missing"):
                with self.assertRaisesRegex(ValueError, "needs a stable source id"):
                    self.build_from([("inventory.json", data)])
            data["units"][0]["source_id"] = None
            with self.subTest(kind=kind, source_id=None):
                with self.assertRaisesRegex(ValueError, "invalid source id"):
                    self.build_from([("inventory.json", data)])

    def test_publisher_checked_institution_author_is_eligible(self) -> None:
        data = inventory("inventory-a")
        author = data["units"][0]["contributors"][0]
        author.update({"name": "Publisher Institute", "entity_kind": "institution"})
        self.assertEqual(
            self.build_from([("inventory.json", data)])['issues'][0]['units'][0]['contributors'][0]['entity_kind'],
            "institution",
        )

    def test_feed_observed_candidates_must_remain_in_review(self) -> None:
        data = inventory("inventory-a")
        author = data["units"][0]["contributors"][0]
        author["state"] = "feed_observed"
        data["units"][0]["status"] = "in_review"
        self.assertEqual(
            self.build_from([("inventory.json", data)])['issues'][0]['units'][0]['status'],
            "in_review",
        )
        data["units"][0]["status"] = "queued"
        with self.assertRaisesRegex(ValueError, "must remain in review"):
            self.build_from([("inventory.json", data)])

    def test_non_complete_queued_unit_does_not_require_boundary(self) -> None:
        data = inventory("inventory-a")
        data["units"][0]["kind"] = "research_essay"
        data["units"][0].pop("boundary")
        unit = self.build_from([("inventory.json", data)])['issues'][0]['units'][0]
        self.assertNotIn("boundary", unit)

    def test_complete_work_requires_checked_boundary(self) -> None:
        for kind in ("complete_teshuvah", "standalone_essay"):
            with self.subTest(kind=kind):
                data = inventory("inventory-a")
                data["units"][0]["kind"] = kind
                data["units"][0].pop("boundary")
                with self.assertRaisesRegex(ValueError, "needs a source boundary record"):
                    self.build_from([("inventory.json", data)])
                data["units"][0]["boundary"] = {
                    "kind": "reply_letter",
                    "description": localized("Complete published reply", "תשובה שפורסמה בשלמותה"),
                    "evidence_url": "https://publisher.example.org/responsum/1",
                    "state": "feed_observed",
                }
                with self.assertRaisesRegex(ValueError, "needs a checked source boundary"):
                    self.build_from([("inventory.json", data)])

    def test_parent_must_resolve_within_inventory(self) -> None:
        data = inventory("inventory-a")
        data["units"][0]["parent_id"] = "missing-book-unit"
        with self.assertRaisesRegex(ValueError, "references a missing parent"):
            self.build_from([("inventory.json", data)])

    def test_parent_must_not_be_self(self) -> None:
        data = inventory("inventory-a", "unit-one")
        data["units"][0]["parent_id"] = "unit-one"
        with self.assertRaisesRegex(ValueError, "cannot parent itself"):
            self.build_from([("inventory.json", data)])

    def test_parent_and_complete_unit_must_share_source_id(self) -> None:
        data = inventory("inventory-a", "book")
        parent = data["units"][0]
        parent["kind"] = "whole_work"
        parent["source_id"] = "book-source"
        child = {**parent}
        child.update(
            {
                "id": "chapter-one",
                "kind": "self_contained_chapter",
                "source_id": "other-source",
                "parent_id": "book",
            }
        )
        data["units"].append(child)
        with self.assertRaisesRegex(ValueError, "must share its parent source id"):
            self.build_from([("inventory.json", data)])

    def test_parent_units_require_explicit_source_id_on_both_sides(self) -> None:
        for missing_side in ("parent", "child", "both"):
            with self.subTest(missing_side=missing_side):
                data = inventory("inventory-a", "book")
                parent = data["units"][0]
                parent["kind"] = "research_essay"
                parent["source_id"] = "publication-1"
                child = {**parent}
                child.update(
                    {
                        "id": "chapter-one",
                        "kind": "research_essay",
                        "parent_id": "book",
                    }
                )
                if missing_side in {"parent", "both"}:
                    parent.pop("source_id")
                if missing_side in {"child", "both"}:
                    child.pop("source_id")
                data["units"].append(child)
                with self.assertRaisesRegex(ValueError, "need explicit source ids"):
                    self.build_from([("inventory.json", data)])

    def test_parent_reference_cannot_cross_inventory_boundaries(self) -> None:
        parent_inventory = inventory("inventory-a", "book")
        parent_inventory["units"][0]["kind"] = "whole_work"
        parent_inventory["units"][0]["source_id"] = "book-source"
        child_inventory = inventory("inventory-b", "chapter-one")
        child_inventory["units"][0].update(
            {
                "kind": "self_contained_chapter",
                "source_id": "book-source",
                "parent_id": "book",
            }
        )
        with self.assertRaisesRegex(ValueError, "references a missing parent"):
            self.build_from(
                [("parent.json", parent_inventory), ("child.json", child_inventory)]
            )

    def test_parent_links_must_be_acyclic(self) -> None:
        data = inventory("inventory-a", "unit-one")
        first = data["units"][0]
        first["parent_id"] = "unit-two"
        second = {**first, "id": "unit-two", "parent_id": "unit-one"}
        data["units"].append(second)
        with self.assertRaisesRegex(ValueError, "parent cycle: unit-one -> unit-two -> unit-one"):
            self.build_from([("inventory.json", data)])

    def test_same_source_parent_is_preserved(self) -> None:
        data = inventory("inventory-a", "book")
        parent = data["units"][0]
        parent["kind"] = "whole_work"
        parent["source_id"] = "publisher-book-42"
        child = {**parent}
        child.update(
            {
                "id": "chapter-one",
                "kind": "self_contained_chapter",
                "parent_id": "book",
            }
        )
        data["units"].append(child)
        units = self.build_from([("inventory.json", data)])["issues"][0]["units"]
        self.assertEqual(units[1]["parent_id"], "book")
        self.assertEqual(units[1]["source_id"], "publisher-book-42")

    def test_book_parent_and_complete_siman_child_remain_separate_units(self) -> None:
        # Synthetic contract fixture only; this does not add a publisher record
        # to the live queue without source evidence.
        data = inventory("sample-book-inventory", "book")
        parent = data["units"][0]
        parent.update(
            {
                "kind": "whole_work",
                "source_id": "publisher-book-42",
                "source_url": "https://publisher.example.org/books/42",
                "title": localized("Publisher book record", "רישום ספר אצל המו״ל"),
                "reason": localized(
                    "Book-level coverage remains separately tracked.",
                    "הכיסוי ברמת הספר נשאר רשום בנפרד.",
                ),
                "boundary": {
                    "kind": "whole_document",
                    "description": localized("Book-level unit", "יחידה ברמת הספר"),
                    "evidence_url": "https://publisher.example.org/books/42",
                    "state": "publisher_page_checked",
                },
            }
        )
        child = {
            **parent,
            "id": "siman-217",
            "parent_id": "book",
            "kind": "complete_siman",
            "title": localized("Complete Siman 217", "סימן רי״ז שלם"),
            "source_url": "https://publisher.example.org/books/42#siman-217",
            "reason": localized("Separate complete-siman child unit.", "יחידת בת נפרדת של סימן שלם."),
            "boundary": {
                "kind": "page_range",
                "description": localized("Complete Siman 217", "סימן רי״ז שלם"),
                "evidence_url": "https://publisher.example.org/books/42#siman-217",
                "state": "publisher_page_checked",
            },
        }
        data["units"].append(child)

        units = self.build_from([("synthetic-book.json", data)])["issues"][0]["units"]

        self.assertEqual([item["id"] for item in units], ["book", "siman-217"])
        self.assertEqual(units[0]["kind"], "whole_work")
        self.assertEqual(units[1]["kind"], "complete_siman")
        self.assertEqual(units[1]["parent_id"], "book")
        self.assertEqual(units[1]["source_id"], units[0]["source_id"])

    def test_historical_research_essays_3072_and_3077_are_queued_with_checked_authors(self) -> None:
        queue = build_review_queue.build_queue()
        hamaayan = next(
            issue for issue in queue["issues"] if issue["id"] == "hamaayan-260-tevet-5787"
        )

        for source_id, author in (("3072", "Rabbi Shmaryah Gershuni"), ("3077", "Avraham Frankel")):
            with self.subTest(source_id=source_id):
                item = next(unit for unit in hamaayan["units"] if unit.get("source_id") == source_id)
                self.assertEqual(item["kind"], "historical_essay")
                self.assertEqual(item["status"], "in_review")
                self.assertIn("substantial", item["reason"]["en"])
                self.assertIn("not represented as halachic arguments", item["reason"]["en"])
                self.assertEqual(item["boundary"]["kind"], "whole_document")
                self.assertEqual(item["boundary"]["state"], "publisher_page_checked")
                self.assertEqual(item["contributors"][0]["name"], author)
                self.assertEqual(item["contributors"][0]["role"], "author")
                self.assertEqual(item["contributors"][0]["state"], "publisher_page_checked")

    def test_malformed_unit_record_fails_with_path_and_index(self) -> None:
        data = inventory("inventory-a")
        data["units"][0] = ["not", "an", "object"]
        with self.assertRaisesRegex(ValueError, "inventory.json: unit at index 0 must be an object"):
            self.build_from([("inventory.json", data)])

    def test_atomic_write_preserves_previous_file_after_replace_failure(self) -> None:
        with tempfile.TemporaryDirectory(prefix="review-queue-atomic-") as temp:
            output = Path(temp) / "review-queue.json"
            output.write_text("old contents\n", encoding="utf-8")
            with patch.object(build_review_queue.os, "replace", side_effect=OSError("injected failure")):
                with self.assertRaisesRegex(OSError, "injected failure"):
                    build_review_queue.write_atomic(output, "new contents\n")
            self.assertEqual(output.read_text(encoding="utf-8"), "old contents\n")
            self.assertEqual(list(Path(temp).iterdir()), [output])


if __name__ == "__main__":
    unittest.main()
