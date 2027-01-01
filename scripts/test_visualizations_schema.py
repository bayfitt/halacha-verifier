"""Regression tests for the strict visualization manifest JSON Schema."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator


SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "visualizations-v1.schema.json"


def graph_entry() -> dict[str, object]:
    return {
        "audit_id": "sample-audit",
        "claim_id": "sample-claim",
        "finding_id": "sample-finding",
        "source_package_sha256": "a" * 64,
        "verifier_report_sha256": "b" * 64,
        "graph_sha256": "c" * 64,
        "graph_json_url": "/graphs/sample-claim/graph.json",
        "graph_json_sha256": "d" * 64,
        "graph_mermaid_url": "/graphs/sample-claim/graph.mmd",
        "graph_mermaid_sha256": "e" * 64,
    }


def manifest(graphs: list[dict[str, object]] | None = None) -> dict[str, object]:
    return {"schema_version": 1, "graphs": graphs if graphs is not None else []}


class VisualizationManifestSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema)

    def assert_valid(self, value: object) -> None:
        errors = list(self.validator.iter_errors(value))
        self.assertEqual(errors, [], "\n".join(error.message for error in errors))

    def assert_invalid(self, value: object) -> None:
        self.assertTrue(list(self.validator.iter_errors(value)))

    def test_accepts_valid_empty_manifest(self) -> None:
        self.assert_valid(manifest())

    def test_accepts_valid_populated_manifest(self) -> None:
        self.assert_valid(manifest([graph_entry()]))

    def test_rejects_unknown_keys_at_both_levels(self) -> None:
        top_level = manifest()
        top_level["generated_at"] = 1
        self.assert_invalid(top_level)

        row = graph_entry()
        row["status"] = "supported"
        self.assert_invalid(manifest([row]))

    def test_rejects_malformed_digest_fields(self) -> None:
        digest_fields = (
            "source_package_sha256",
            "verifier_report_sha256",
            "graph_sha256",
            "graph_json_sha256",
            "graph_mermaid_sha256",
        )
        malformed_values = ("f" * 63, "f" * 63 + "\n", "F" * 64, "g" * 64)
        for field in digest_fields:
            for value in malformed_values:
                with self.subTest(field=field, value=value[:8]):
                    row = graph_entry()
                    row[field] = value
                    self.assert_invalid(manifest([row]))

    def test_rejects_unsafe_graph_urls(self) -> None:
        unsafe_urls = (
            "https://evil.example/graphs/graph.json",
            "//evil.example/graphs/graph.json",
            "graphs/graph.json",
            "/other/graph.json",
            "/graphs/../graph.json",
            "/graphs/%2e%2e/graph.json",
            "/graphs//graph.json",
            "/graphs/graph.json?download=1",
            "/graphs/graph.json#fragment",
            "/graphs\\graph.json",
            "/graphs/graph.json\n",
        )
        for field in ("graph_json_url", "graph_mermaid_url"):
            for value in unsafe_urls:
                with self.subTest(field=field, value=value):
                    row = graph_entry()
                    row[field] = value
                    self.assert_invalid(manifest([row]))

    def test_rejects_exact_duplicate_entries(self) -> None:
        row = graph_entry()
        self.assert_invalid(manifest([row, copy.deepcopy(row)]))

    def test_rejects_missing_manifest_and_graph_fields(self) -> None:
        top_level_fields = ("schema_version", "graphs")
        for field in top_level_fields:
            value = manifest()
            del value[field]
            with self.subTest(level="manifest", field=field):
                self.assert_invalid(value)

        for field in graph_entry():
            row = graph_entry()
            del row[field]
            with self.subTest(level="graph", field=field):
                self.assert_invalid(manifest([row]))

    def test_rejects_unsafe_identifiers_and_more_than_100_graphs(self) -> None:
        for field, value in (
            ("audit_id", "Audit"),
            ("claim_id", "../claim"),
            ("finding_id", "x" * 81),
            ("audit_id", "sample-audit\n"),
        ):
            row = graph_entry()
            row[field] = value
            with self.subTest(field=field, value=value[:12]):
                self.assert_invalid(manifest([row]))

        rows = []
        for index in range(101):
            row = graph_entry()
            row["claim_id"] = f"claim-{index}"
            row["graph_json_url"] = f"/graphs/claim-{index}/graph.json"
            row["graph_mermaid_url"] = f"/graphs/claim-{index}/graph.mmd"
            rows.append(row)
        self.assert_invalid(manifest(rows))


if __name__ == "__main__":
    unittest.main()
