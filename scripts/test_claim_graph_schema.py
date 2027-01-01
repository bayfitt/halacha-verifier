"""Contract tests for the serialized Rust GraphProjection v1 JSON Schema."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator


SCHEMA_PATH = Path(__file__).resolve().parents[1] / "schema" / "claim-graph-v1.schema.json"


def node_id(digit: str) -> str:
    return "n_" + digit * 64


def edge_id(digit: str) -> str:
    return "e_" + digit * 64


def label(en: str, he: str) -> dict[str, str]:
    return {"en": en, "he": he}


def projection() -> dict[str, object]:
    claim_node = node_id("1")
    finding_node = node_id("2")
    premise_node = node_id("3")
    second_premise_node = node_id("4")
    passage_node = node_id("5")
    atom_node = node_id("6")
    return {
        "schema_version": 1,
        "projection_id": "g_" + "a" * 64,
        "audit_id": "audit-sample",
        "claim_id": "claim-sample",
        "finding_id": "finding-sample",
        "source_package_sha256": "b" * 64,
        "verifier_report_sha256": "c" * 64,
        "nodes": [
            {
                "id": claim_node,
                "kind": "claim",
                "label": label("Claim", "טענה"),
                "canonical_ref": "claims/finding-sample.json#/proposition",
            },
            {
                "id": finding_node,
                "kind": "finding",
                "label": label("Finding", "ממצא"),
                "canonical_ref": "audit.json#/findings/0",
                "finding_status": "supported",
            },
            {
                "id": premise_node,
                "kind": "premise",
                "label": label("First premise", "הנחה ראשונה"),
                "canonical_ref": "claims/finding-sample.json#/premises/0",
            },
            {
                "id": second_premise_node,
                "kind": "premise",
                "label": label("Second premise", "הנחה שנייה"),
                "canonical_ref": "claims/finding-sample.json#/premises/1",
            },
            {
                "id": passage_node,
                "kind": "passage",
                "label": label("Source rationale", "נימוק מקור"),
                "canonical_ref": "claims/finding-sample.json#/premises/0/source_mappings/0",
                "passage": {
                    "claim_id": "claim-sample",
                    "premise_id": "premise-sample",
                    "source_id": "source-sample",
                    "locator": "1:1",
                    "language": "hebrew",
                    "excerpt_sha256": "d" * 64,
                },
            },
            {
                "id": atom_node,
                "kind": "atom",
                "label": label("Factual atom", "אטום עובדתי"),
                "canonical_ref": "claims/finding-sample.json#/atom_formalizations/0",
                "atom": {"id": 7, "modality": "factual"},
            },
        ],
        "edges": [
            {
                "id": edge_id("1"),
                "kind": "finding_for_claim",
                "from": [claim_node],
                "to": finding_node,
                "canonical_ref": "audit.json#/findings/0",
            },
            {
                "id": edge_id("2"),
                "kind": "passage_supports_premise",
                "from": [passage_node],
                "to": premise_node,
                "source_assessment": "ambiguous",
                "label": label("Passage rationale", "נימוק לקטע"),
                "canonical_ref": "claims/finding-sample.json#/premises/0/source_mappings/0",
            },
            {
                "id": edge_id("3"),
                "kind": "formula_uses_atom",
                "from": [claim_node],
                "to": atom_node,
                "canonical_ref": "claims/finding-sample.json#/conclusion",
            },
            {
                "id": edge_id("4"),
                "kind": "inference",
                "from": [premise_node, second_premise_node],
                "to": claim_node,
                "relation": "supports",
                "status": "conditional",
                "label": label("Both inputs are used", "שני המקורות משמשים"),
                "canonical_ref": "claims/finding-sample.json#/argument_chain/0",
            },
        ],
        "graph_sha256": "e" * 64,
    }


class ClaimGraphSchemaTests(unittest.TestCase):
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

    def test_accepts_a_valid_projection_with_ordered_multi_premise_edge(self) -> None:
        value = projection()
        self.assert_valid(value)
        self.assertEqual(value["edges"][-1]["from"], [node_id("3"), node_id("4")])

    def test_rejects_unknown_fields_at_closed_boundaries(self) -> None:
        root = projection()
        root["authority"] = "ruling"
        self.assert_invalid(root)

        node = projection()
        node["nodes"][0]["href"] = "/unsafe"
        self.assert_invalid(node)

        edge = projection()
        edge["edges"][0]["weight"] = 1
        self.assert_invalid(edge)

        passage = projection()
        passage["nodes"][4]["passage"]["quote"] = "must not be embedded"
        self.assert_invalid(passage)

        atom = projection()
        atom["nodes"][5]["atom"]["name"] = "extra"
        self.assert_invalid(atom)

        bilingual_label = projection()
        bilingual_label["nodes"][0]["label"]["fr"] = "extra"
        self.assert_invalid(bilingual_label)

    def test_rejects_missing_root_and_nested_required_fields(self) -> None:
        root = projection()
        del root["graph_sha256"]
        self.assert_invalid(root)

        node = projection()
        del node["nodes"][0]["canonical_ref"]
        self.assert_invalid(node)

        edge = projection()
        del edge["edges"][0]["to"]
        self.assert_invalid(edge)

        passage = projection()
        del passage["nodes"][4]["passage"]["locator"]
        self.assert_invalid(passage)

        atom = projection()
        del atom["nodes"][5]["atom"]["modality"]
        self.assert_invalid(atom)

    def test_rejects_malformed_digests_and_generated_ids(self) -> None:
        for field in (
            "source_package_sha256",
            "verifier_report_sha256",
            "graph_sha256",
        ):
            for bad in ("f" * 63, "F" * 64, "g" * 64):
                value = projection()
                value[field] = bad
                with self.subTest(field=field, bad=bad[:8]):
                    self.assert_invalid(value)

        bad_projection_ids = ("x_" + "a" * 64, "g_" + "A" * 64, "g_" + "a" * 63)
        for bad in bad_projection_ids:
            value = projection()
            value["projection_id"] = bad
            with self.subTest(projection_id=bad[:8]):
                self.assert_invalid(value)

        bad_node = projection()
        bad_node["nodes"][0]["id"] = "e_" + "1" * 64
        self.assert_invalid(bad_node)

        bad_edge = projection()
        bad_edge["edges"][0]["id"] = "e_" + "G" * 64
        self.assert_invalid(bad_edge)

        bad_passage_digest = projection()
        bad_passage_digest["nodes"][4]["passage"]["excerpt_sha256"] = "z" * 64
        self.assert_invalid(bad_passage_digest)

    def test_rejects_invalid_enums_and_atom_bounds(self) -> None:
        value = projection()
        value["nodes"][4]["passage"]["language"] = "latin"
        self.assert_invalid(value)

        value = projection()
        value["nodes"][5]["atom"]["id"] = -1
        self.assert_invalid(value)

        value = projection()
        value["nodes"][5]["atom"]["id"] = 1000000001
        self.assert_invalid(value)

        value = projection()
        value["edges"][3]["relation"] = "decides"
        self.assert_invalid(value)

    def test_enforces_kind_specific_metadata(self) -> None:
        value = projection()
        value["nodes"][0]["finding_status"] = "supported"
        self.assert_invalid(value)

        value = projection()
        del value["nodes"][1]["finding_status"]
        self.assert_invalid(value)

        value = projection()
        del value["nodes"][4]["passage"]
        self.assert_invalid(value)

        value = projection()
        value["edges"][0]["label"] = label("unexpected", "לא צפוי")
        self.assert_invalid(value)

        value = projection()
        value["edges"][3]["source_assessment"] = "supported"
        self.assert_invalid(value)

        value = projection()
        value["edges"][1]["from"].append(node_id("3"))
        self.assert_invalid(value)

    def test_rejects_missing_claim_finding_and_finding_edge(self) -> None:
        value = projection()
        value["nodes"] = [node for node in value["nodes"] if node["kind"] != "finding"]
        self.assert_invalid(value)

        value = projection()
        value["nodes"].append(copy.deepcopy(value["nodes"][0]))
        self.assert_invalid(value)

        value = projection()
        value["edges"] = [edge for edge in value["edges"] if edge["kind"] != "finding_for_claim"]
        self.assert_invalid(value)

    def test_enforces_site_graph_node_and_edge_bounds(self) -> None:
        value = projection()
        value["nodes"] = [copy.deepcopy(value["nodes"][2]) for _ in range(501)]
        self.assert_invalid(value)

        value = projection()
        value["edges"] = [copy.deepcopy(value["edges"][3]) for _ in range(501)]
        self.assert_invalid(value)


if __name__ == "__main__":
    unittest.main()
