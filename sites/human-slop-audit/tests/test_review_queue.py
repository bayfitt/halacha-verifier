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


def inventory(source_url, source_id):
    return {
        "schema_version": 1,
        "id": "source-id-fixture",
        "publication": {
            "title": {"en": "Fixture", "he": "בדיקה"},
            "publisher": {"en": "Publisher", "he": "מו״ל"},
            "issue_date_label": {"en": "2026", "he": "2026"},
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
                "author": "Named author",
                "source_url": source_url,
                "status": "queued",
                "reason": {"en": "Complete unit", "he": "יחידה שלמה"},
            }
        ],
    }


class ReviewQueueSourceIdTests(unittest.TestCase):
    def check(self, data):
        with tempfile.TemporaryDirectory(prefix="review-queue-source-id-") as temp:
            path = Path(temp) / "inventory.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            return validate_review_queue.check_file(path)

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


if __name__ == "__main__":
    unittest.main()
