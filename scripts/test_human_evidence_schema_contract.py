"""Contract tests for signed human-evidence schemas and runtime validation."""

from __future__ import annotations

import base64
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

from jsonschema import Draft202012Validator, FormatChecker

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import semantic_analyzer_registry as registry
import test_semantic_analyzer_registry as registry_fixtures
from human_evidence_signatures import (
    _validate_trust_bundle,
    verify_signed_document,
)


REPO_ROOT = SCRIPT_DIR.parent
HUMAN_EVIDENCE_SCHEMA_PATH = REPO_ROOT / "schema" / "human-evidence-v3.schema.json"
TRUST_BUNDLE_SCHEMA_PATH = REPO_ROOT / "schema" / "human-evidence-trust-bundle-v1.schema.json"
APPROVED_ANALYZERS_SCHEMA_PATH = REPO_ROOT / "schema" / "approved-analyzers.schema.json"
TASK_IDS = (
    "source_span_locator",
    "attribution_historical_layer",
    "premise_role",
    "proposition_formalization",
    "atom_meaning",
    "material_claim_coverage",
    "first_issue_classification",
)
BASE64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def load_schema(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def schema_validator(schema: dict) -> Draft202012Validator:
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def evaluation_record_validator(schema: dict) -> Draft202012Validator:
    wrapper = {
        "$schema": schema["$schema"],
        "$defs": schema["$defs"],
        "$ref": "#/$defs/evaluationRecord",
    }
    Draft202012Validator.check_schema(wrapper)
    return Draft202012Validator(wrapper, format_checker=FormatChecker())


def signature_value(document: dict) -> str:
    return document["signature"]["value_base64"]


def signed_evidence_documents() -> tuple[dict, dict, dict, dict]:
    bundle = registry_fixtures.test_trust_bundle()
    labels = {task_id: ["label-a"] for task_id in TASK_IDS}
    annotation = registry_fixtures.sign_human_document(
        {
            "schema_version": 3,
            "item_id": "item-1",
            "source_edition_id": "edition-1",
            "annotator_id": "reader-a",
            "actor_type": "human",
            "role": registry_fixtures.SOURCE_ROLE,
            "qualification": "Fluent reader of the source edition",
            "qualification_attestation": "self_attested",
            "model_evidence_exposure": "none",
            "task_labels": copy.deepcopy(labels),
        },
        "reader-a",
    )
    adjudication = registry_fixtures.sign_human_document(
        {
            "schema_version": 3,
            "item_id": "item-1",
            "source_edition_id": "edition-1",
            "adjudicator_id": "reader-adjudicator",
            "actor_type": "human",
            "role": registry_fixtures.SOURCE_ROLE,
            "qualification": "Experienced independent source reviewer",
            "qualification_attestation": "self_attested",
            "independence_attestation": "self_attested",
            "independent_of": ["reader-a", "reader-b"],
            "model_evidence_exposure": "none",
            "task_labels": copy.deepcopy(labels),
        },
        "reader-adjudicator",
    )
    reviewer = registry_fixtures.sign_human_document(
        {
            "schema_version": 3,
            "reviewer_id": "reviewer-source",
            "actor_type": "human",
            "role": registry_fixtures.SOURCE_ROLE,
            "qualification": "Qualified source-language reviewer",
            "qualification_attestation": "self_attested",
            "model_evidence_exposure": "none",
            "date": "2026-12-27",
            "decision": "approved",
            "evaluation_subject_sha256": "a" * 64,
            "rationale": "The submitted evidence satisfies this synthetic test fixture.",
        },
        "reviewer-source",
    )
    return bundle, annotation, adjudication, reviewer


def noncanonical_pad_bits(value: str) -> str:
    """Change only unused base64 pad bits, preserving the decoded bytes."""
    index = len(value) - (3 if value.endswith("==") else 2)
    alphabet_index = BASE64_ALPHABET.index(value[index])
    changed = BASE64_ALPHABET[alphabet_index + 1]
    return value[:index] + changed + value[index + 1 :]


class HumanEvidenceSchemaContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.human_schema = load_schema(HUMAN_EVIDENCE_SCHEMA_PATH)
        cls.trust_schema = load_schema(TRUST_BUNDLE_SCHEMA_PATH)
        cls.approved_schema = load_schema(APPROVED_ANALYZERS_SCHEMA_PATH)
        cls.human_validator = schema_validator(cls.human_schema)
        cls.trust_validator = schema_validator(cls.trust_schema)
        cls.approved_registry_validator = schema_validator(cls.approved_schema)
        cls.approved_record_validator = evaluation_record_validator(cls.approved_schema)

    def assert_schema_valid(self, validator: Draft202012Validator, instance: object) -> None:
        errors = sorted(
            validator.iter_errors(instance),
            key=lambda error: (list(map(str, error.absolute_path)), error.message),
        )
        self.assertEqual(
            errors,
            [],
            "\n".join(
                f"{'/'.join(map(str, error.absolute_path))}: {error.message}"
                for error in errors
            ),
        )

    def test_signed_v3_records_and_trust_bundle_validate_at_both_boundaries(self) -> None:
        bundle, annotation, adjudication, reviewer = signed_evidence_documents()
        self.assert_schema_valid(self.trust_validator, bundle)
        self.assertEqual(_validate_trust_bundle(bundle), bundle)
        for document, principal_id, role in (
            (annotation, "reader-a", registry_fixtures.SOURCE_ROLE),
            (adjudication, "reader-adjudicator", registry_fixtures.SOURCE_ROLE),
            (reviewer, "reviewer-source", registry_fixtures.SOURCE_ROLE),
        ):
            with self.subTest(principal_id=principal_id):
                self.assert_schema_valid(self.human_validator, document)
                self.assertTrue(
                    verify_signed_document(
                        document,
                        bundle,
                        expected_principal_id=principal_id,
                        expected_role=role,
                    )
                )

    def test_empty_production_approval_registry_matches_its_schema_and_runtime(self) -> None:
        registry_document = json.loads(
            (REPO_ROOT / "config" / "approved-analyzers.json").read_text(encoding="utf-8")
        )
        self.assert_schema_valid(self.approved_registry_validator, registry_document)
        self.assertEqual(registry.load_approved_analyzers(), [])

    def test_synthetic_evaluation_fixture_validates_at_schema_and_runtime_boundaries(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-schema-contract-") as temporary:
            root = Path(temporary)
            record = registry_fixtures.evaluation_record(root, registry_fixtures.BASE_BINDING)
            self.assert_schema_valid(self.approved_record_validator, record)
            registry._check_evaluation_record(
                record,
                expected_binding=registry_fixtures.BASE_BINDING,
                repo_root=root,
                trust_bundle=registry_fixtures.test_trust_bundle(),
            )

    def test_schema_rejects_invalid_calendar_date_and_runtime_rejects_same_value(self) -> None:
        _, _, _, reviewer = signed_evidence_documents()
        invalid = copy.deepcopy(reviewer)
        invalid["date"] = "2026-99-99"
        self.assertFalse(self.human_validator.is_valid(invalid))
        with self.assertRaisesRegex(ValueError, "ISO date"):
            registry._require_date(invalid["date"], "reviewer date")

        with tempfile.TemporaryDirectory(prefix="hsa-schema-contract-date-") as temporary:
            root = Path(temporary)
            record = registry_fixtures.evaluation_record(root, registry_fixtures.BASE_BINDING)
            record["review"]["date"] = "2026-99-99"
            self.assertFalse(self.approved_record_validator.is_valid(record))
            with self.assertRaisesRegex(ValueError, "ISO date"):
                registry._check_evaluation_record(
                    record,
                    expected_binding=registry_fixtures.BASE_BINDING,
                    repo_root=root,
                    trust_bundle=registry_fixtures.test_trust_bundle(),
                )

    def test_qualification_and_rationale_limits_match_runtime(self) -> None:
        _, annotation, _, reviewer = signed_evidence_documents()
        for field, value in (
            ("qualification", " " * 4),
            ("qualification", "Qualified reader\n"),
            ("qualification", " Qualified reader"),
            ("qualification", "q" * 2049),
        ):
            invalid = copy.deepcopy(annotation)
            invalid[field] = value
            self.assertFalse(self.human_validator.is_valid(invalid))
            with self.assertRaisesRegex(ValueError, "qualification"):
                registry._require_human_provenance(invalid, "annotation fixture")

        for rationale in ("Needs another pass\n", " Needs another pass"):
            invalid_reviewer = copy.deepcopy(reviewer)
            invalid_reviewer["rationale"] = rationale
            self.assertFalse(self.human_validator.is_valid(invalid_reviewer))
            with tempfile.TemporaryDirectory(prefix="hsa-schema-contract-trimmed-rationale-") as temporary:
                root = Path(temporary)
                record = registry_fixtures.evaluation_record(root, registry_fixtures.BASE_BINDING)
                record["review"]["rationale"] = rationale
                for named_reviewer in record["review"]["reviewers"]:
                    named_reviewer["rationale"] = rationale
                registry_fixtures.refresh_reviewer_signatures(record)
                self.assertFalse(self.approved_record_validator.is_valid(record))
                with self.assertRaisesRegex(ValueError, "non-empty, trimmed"):
                    registry._check_evaluation_record(
                        record,
                        expected_binding=registry_fixtures.BASE_BINDING,
                        repo_root=root,
                        trust_bundle=registry_fixtures.test_trust_bundle(),
                    )

        invalid_reviewer = copy.deepcopy(reviewer)
        invalid_reviewer["rationale"] = "r" * 16385
        self.assertFalse(self.human_validator.is_valid(invalid_reviewer))
        with tempfile.TemporaryDirectory(prefix="hsa-schema-contract-rationale-") as temporary:
            root = Path(temporary)
            record = registry_fixtures.evaluation_record(root, registry_fixtures.BASE_BINDING)
            rationale = "r" * 16385
            record["review"]["rationale"] = rationale
            for named_reviewer in record["review"]["reviewers"]:
                named_reviewer["rationale"] = rationale
            registry_fixtures.refresh_reviewer_signatures(record)
            self.assertFalse(self.approved_record_validator.is_valid(record))
            with self.assertRaisesRegex(ValueError, "rationale exceeds"):
                registry._check_evaluation_record(
                    record,
                    expected_binding=registry_fixtures.BASE_BINDING,
                    repo_root=root,
                    trust_bundle=registry_fixtures.test_trust_bundle(),
                )

    def test_schema_and_runtime_reject_noncanonical_base64_pad_bits(self) -> None:
        bundle, _, _, reviewer = signed_evidence_documents()
        bad_reviewer = copy.deepcopy(reviewer)
        canonical_signature = signature_value(bad_reviewer)
        bad_reviewer["signature"]["value_base64"] = noncanonical_pad_bits(canonical_signature)
        self.assertEqual(
            base64.b64decode(canonical_signature),
            base64.b64decode(signature_value(bad_reviewer)),
        )
        self.assertFalse(self.human_validator.is_valid(bad_reviewer))
        with self.assertRaisesRegex(ValueError, "not canonical padded"):
            verify_signed_document(
                bad_reviewer,
                bundle,
                expected_principal_id="reviewer-source",
                expected_role=registry_fixtures.SOURCE_ROLE,
            )

        bad_bundle = copy.deepcopy(bundle)
        bad_bundle["keys"][0]["public_key_base64"] = noncanonical_pad_bits(
            bad_bundle["keys"][0]["public_key_base64"]
        )
        self.assertFalse(self.trust_validator.is_valid(bad_bundle))
        with self.assertRaisesRegex(ValueError, "not canonical padded"):
            _validate_trust_bundle(bad_bundle)

    def test_schema_array_shape_and_runtime_order_and_coverage_are_distinct_contracts(self) -> None:
        _, _, adjudication, _ = signed_evidence_documents()
        unsorted = copy.deepcopy(adjudication)
        unsorted["independent_of"] = ["reader-b", "reader-a"]
        self.assertTrue(self.human_validator.is_valid(unsorted))
        with self.assertRaisesRegex(ValueError, "distinct and sorted"):
            registry._require_independent_of(
                unsorted["independent_of"],
                expected_annotator_ids={"reader-a", "reader-b"},
            )
        with self.assertRaisesRegex(ValueError, "every annotator"):
            registry._require_independent_of(
                ["reader-a"],
                expected_annotator_ids={"reader-a", "reader-b"},
            )

        labels = {task_id: ["label-b", "label-a"] for task_id in TASK_IDS}
        with self.assertRaisesRegex(ValueError, "sorted order"):
            registry._require_task_labels(labels, "task_labels fixture")


if __name__ == "__main__":
    unittest.main()
