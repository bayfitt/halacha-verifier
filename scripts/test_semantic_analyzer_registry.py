from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile
import unittest

MODULE_PATH = Path(__file__).resolve().with_name("semantic_analyzer_registry.py")
SPEC = importlib.util.spec_from_file_location("semantic_analyzer_registry", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load semantic_analyzer_registry.py")
registry_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(registry_module)
REPO_ROOT = registry_module.REPO_ROOT
load_approved_analyzers = registry_module.load_approved_analyzers
require_approved_analyzer = registry_module.require_approved_analyzer


BASE_BINDING = {
    "approval_id": "unit-test-only",
    "engine_id": "fixture-engine",
    "engine_version": "1.0.0",
    "adapter_sha256": "a" * 64,
    "model_id": "fixture-model",
    "model_sha256": "b" * 64,
    "prompt_sha256": "c" * 64,
    "runtime_toolchain_sha256": "d" * 64,
}
TASK_IDS = (
    "source_span_locator",
    "attribution_historical_layer",
    "premise_role",
    "proposition_formalization",
    "atom_meaning",
    "material_claim_coverage",
    "first_issue_classification",
)


def evidence_file(root: Path, name: str, document: dict | None = None) -> dict:
    path = root / "evaluations" / "evidence" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(document or {"synthetic_fixture": name}, sort_keys=True) + "\n"
    path.write_text(content, encoding="utf-8")
    return {
        "path": path.relative_to(root).as_posix(),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def replace_evidence(root: Path, evidence: dict, document: dict) -> None:
    path = root / evidence["path"]
    path.write_text(json.dumps(document, sort_keys=True) + "\n", encoding="utf-8")
    evidence["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()


def evaluation_record(root: Path, binding: dict, *, decision: str = "approved") -> dict:
    item_ids = [f"test-item-{index}" for index in range(1, 5)]
    split_rows = []
    for partition, work_id, author_id, period_id, edition_id, count in (
        ("train", "work-train", "author-train", "period-train", "edition-train", 2),
        ("validation", "work-validation", "author-validation", "period-validation", "edition-validation", 2),
        ("test", "work-test-1", "author-test-1", "period-test-1", "edition-test-1", 2),
        ("test", "work-test-2", "author-test-2", "period-test-2", "edition-test-2", 2),
    ):
        language_cycle = ("hebrew", "aramaic")
        for index in range(count):
            item_id = (
                item_ids.pop(0)
                if partition == "test"
                else f"{partition}-item-{work_id}-{index + 1}"
            )
            split_rows.append(
                {
                    "item_id": item_id,
                    "source_work_id": work_id,
                    "source_edition_id": edition_id,
                    "author_id": author_id,
                    "historical_period_id": period_id,
                    "language": language_cycle[index % len(language_cycle)],
                    "partition": partition,
                }
            )
    test_rows = [row for row in split_rows if row["partition"] == "test"]
    test_ids = [row["item_id"] for row in test_rows]
    split_manifest = evidence_file(
        root,
        "split-manifest",
        {"schema_version": 1, "items": split_rows},
    )
    held_out_manifest = evidence_file(
        root,
        "held-out-manifest",
        {"schema_version": 1, "item_ids": test_ids},
    )
    source_work_ids = evidence_file(
        root,
        "source-work-ids",
        {"schema_version": 1, "ids": ["work-test-1", "work-test-2"]},
    )
    annotation_rows = []
    adjudication_rows = []
    for item_id in test_ids:
        annotations = []
        for annotator_id, role in (
            ("reader-a", "source_language_reader"),
            ("reader-b", "formal_methods_reviewer"),
        ):
            annotations.append(
                {
                    "annotator_id": annotator_id,
                    "evidence": evidence_file(
                        root,
                        f"annotations/{item_id}-{annotator_id}",
                        {
                            "schema_version": 2,
                            "item_id": item_id,
                            "annotator_id": annotator_id,
                            "actor_type": "human",
                            "role": role,
                            "qualification": f"Synthetic fixture {role} qualification",
                            "qualification_attestation": "self_attested",
                            "model_evidence_exposure": "none",
                            "task_labels": {task_id: ["fixture-label"] for task_id in TASK_IDS},
                        },
                    ),
                }
            )
        annotation_rows.append({"item_id": item_id, "annotations": annotations})
        adjudication_rows.append(
            {
                "item_id": item_id,
                "outcome": evidence_file(
                    root,
                    f"adjudications/{item_id}",
                    {
                        "schema_version": 2,
                        "item_id": item_id,
                        "adjudicator_id": "reader-adjudicator",
                        "actor_type": "human",
                        "role": "source_language_reader",
                        "qualification": "Synthetic fixture adjudicator qualification",
                        "qualification_attestation": "self_attested",
                        "independence_attestation": "self_attested",
                        "independent_of": ["reader-a", "reader-b"],
                        "model_evidence_exposure": "none",
                        "task_labels": {task_id: ["fixture-label"] for task_id in TASK_IDS},
                    },
                ),
            }
        )
    annotation_manifest = evidence_file(
        root,
        "annotation-manifest",
        {"schema_version": 2, "items": annotation_rows},
    )
    adjudicated_labels = evidence_file(
        root,
        "adjudication-manifest",
        {"schema_version": 2, "items": adjudication_rows},
    )
    run_rows = []
    for run_id in ("run-a", "run-b"):
        run_items = []
        for item_id in test_ids:
            run_items.append(
                {
                    "item_id": item_id,
                    "output": evidence_file(
                        root,
                        f"outputs/{run_id}/{item_id}",
                        {
                            "schema_version": 1,
                            "run_id": run_id,
                            "item_id": item_id,
                            "semantic_result": {
                                "task_labels": {
                                    task_id: ["fixture-label"] for task_id in TASK_IDS
                                },
                                "raw_response": {"fixture_result": "supported"},
                            },
                        },
                    ),
                }
            )
        run_rows.append({"run_id": run_id, "items": run_items})
    raw_output_manifest = evidence_file(
        root,
        "raw-output-manifest",
        {"schema_version": 1, "runs": run_rows},
    )
    return {
        "schema_version": 2,
        "evaluation_id": "fixture-evaluation",
        "acceptance_policy_id": registry_module.ACCEPTANCE_POLICY_ID,
        "ci_metadata": {
            "method": registry_module.CI_METHOD,
            "unit": "source_work",
            "seed": 42,
            "replicates": 1000,
            "scorer_sha256": registry_module.CI_SCORER_SHA256,
        },
        "analyzer_binding": {field: binding[field] for field in registry_module.BINDING_KEYS},
        "held_out_corpus": {
            "corpus_manifest": evidence_file(root, "corpus-manifest"),
            "held_out_manifest": held_out_manifest,
            "split_manifest": split_manifest,
            "source_work_ids": source_work_ids,
            "annotation_manifest": annotation_manifest,
            "adjudicated_labels": adjudicated_labels,
            "source_work_count": 2,
            "source_edition_count": 2,
            "sample_count": 4,
            "languages": ["hebrew", "aramaic"],
            "split_dimensions": ["source_work", "author", "historical_period"],
            "used_for_model_prompt_or_threshold_selection": False,
        },
        "run_profile": {
            "output_protocol_version": 3,
            "decoder_settings": evidence_file(root, "decoder-settings"),
            "raw_output_manifest": raw_output_manifest,
            "hardware_profile": evidence_file(root, "hardware-profile"),
            "repeated_run_count": 2,
            "compared_item_count": 4,
            "stable_item_count": 4,
        },
        "task_results": [
            {
                "task_id": task_id,
                "sample_count": 8,
                "true_positive": 8,
                "false_positive": 0,
                "false_negative": 0,
                "exact_match_count": 8,
                "precision_ci95": [1.0, 1.0],
                "recall_ci95": [1.0, 1.0],
                "exact_match_ci95": [1.0, 1.0],
                "acceptance_thresholds": dict(registry_module.TASK_ACCEPTANCE_THRESHOLDS[task_id]),
                "error_analysis": {
                    "total_errors": 0,
                    "false_supported": 0,
                    "false_contradiction": 0,
                    "false_gap": 0,
                    "misattributed_source": 0,
                    "missing_material_claim": 0,
                    "wrong_source_span": 0,
                    "summary": "Unit-test fixture; not an evaluated analyzer.",
                    "report": evidence_file(
                        root,
                        f"{task_id}-error-report",
                        {"schema_version": 1, "task_id": task_id, "items": []},
                    ),
                },
            }
            for task_id in TASK_IDS
        ],
        "review": {
            "decision": decision,
            "date": "2026-12-22",
            "rationale": "Unit-test fixture only.",
            "reviewers": [
                {
                    "name": "Fixture source reviewer",
                    "role": "source_language_reader",
                    "qualification": "Unit-test fixture only.",
                    "date": "2026-12-22",
                    "decision": decision,
                },
                {
                    "name": "Fixture formal reviewer",
                    "role": "formal_methods_reviewer",
                    "qualification": "Unit-test fixture only.",
                    "date": "2026-12-22",
                    "decision": decision,
                },
            ],
        },
    }


class SemanticAnalyzerRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        (REPO_ROOT / "local" / "tmp").mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(
            prefix="semantic-analyzer-registry-",
            dir=REPO_ROOT / "local" / "tmp",
        )
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write_registry(self, rows: list[dict]) -> Path:
        path = self.root / "config" / "approved-analyzers.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"schema_version": 1, "approved_analyzers": rows}) + "\n",
            encoding="utf-8",
        )
        return path

    def valid_entry(self) -> tuple[dict, dict, Path]:
        record_path = self.root / "evaluations" / "fixture-evaluation.json"
        record_path.parent.mkdir(parents=True, exist_ok=True)
        record_path.write_text(json.dumps(evaluation_record(self.root, BASE_BINDING), sort_keys=True) + "\n", encoding="utf-8")
        evaluation_sha256 = hashlib.sha256(record_path.read_bytes()).hexdigest()
        entry = {
            **BASE_BINDING,
            "evaluation_record": {
                "path": "evaluations/fixture-evaluation.json",
                "sha256": evaluation_sha256,
            },
        }
        run = {**BASE_BINDING, "evaluation_record_sha256": evaluation_sha256}
        return entry, run, record_path

    def test_default_public_registry_has_no_approved_analyzer(self) -> None:
        self.assertEqual(load_approved_analyzers(), [])
        with self.assertRaisesRegex(ValueError, "not approved for public publication"):
            require_approved_analyzer(
                {**BASE_BINDING, "evaluation_record_sha256": "e" * 64},
                audit_id="forged-self-assertion",
            )

    def test_exact_binding_and_evaluation_record_are_required(self) -> None:
        entry, run, _ = self.valid_entry()
        registry = self.write_registry([entry])

        approved = require_approved_analyzer(
            run,
            audit_id="fixture-audit",
            registry_path=registry,
            repo_root=self.root,
        )
        self.assertEqual(approved["approval_id"], "unit-test-only")

        for field in (
            "approval_id",
            "engine_id",
            "engine_version",
            "adapter_sha256",
            "model_id",
            "model_sha256",
            "prompt_sha256",
            "runtime_toolchain_sha256",
            "evaluation_record_sha256",
        ):
            changed = dict(run)
            changed[field] = "different" if not field.endswith("_sha256") else "e" * 64
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, "not approved for public publication"):
                    require_approved_analyzer(
                        changed,
                        audit_id="fixture-audit",
                        registry_path=registry,
                        repo_root=self.root,
                    )

    def test_changed_or_missing_evaluation_record_fails_closed(self) -> None:
        entry, _, record_path = self.valid_entry()
        registry = self.write_registry([entry])
        record_path.write_text('{"changed": true}\n', encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "evaluation_record SHA-256 does not match"):
            load_approved_analyzers(registry, self.root)

        record_path.unlink()
        with self.assertRaisesRegex(ValueError, "path is missing or escapes"):
            load_approved_analyzers(registry, self.root)

    def test_evaluation_evidence_files_are_hashed_and_path_contained(self) -> None:
        entry, _, record_path = self.valid_entry()
        registry = self.write_registry([entry])
        record = json.loads(record_path.read_text(encoding="utf-8"))
        evidence_ref = record["held_out_corpus"]["corpus_manifest"]
        evidence_path = self.root / evidence_ref["path"]
        evidence_path.write_text('{"changed":true}\n', encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "corpus_manifest SHA-256 does not match its file"):
            load_approved_analyzers(registry, self.root)

        record["held_out_corpus"]["corpus_manifest"]["path"] = "evaluations/../outside.json"
        record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "safe repository-relative path"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_evaluation_evidence_rejects_symlink_paths(self) -> None:
        entry, _, record_path = self.valid_entry()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        target = self.root / "evaluations" / "target.json"
        target.write_text('{"target":true}\n', encoding="utf-8")
        link = self.root / "evaluations" / "evidence" / "linked.json"
        link.symlink_to(target)
        record["held_out_corpus"]["corpus_manifest"] = {
            "path": "evaluations/evidence/linked.json",
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        }
        record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()

        with self.assertRaisesRegex(ValueError, "must not traverse a symbolic link"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_duplicate_keys_and_duplicate_bindings_are_rejected(self) -> None:
        registry = self.root / "duplicate.json"
        registry.write_text(
            '{"schema_version":1,"schema_version":1,"approved_analyzers":[]}\n',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            load_approved_analyzers(registry, self.root)

        entry, _, _ = self.valid_entry()
        duplicate = dict(entry)
        duplicate["approval_id"] = "a-second-id"
        registry = self.write_registry([entry, duplicate])
        with self.assertRaisesRegex(ValueError, "repeats an analyzer binding"):
            load_approved_analyzers(registry, self.root)

    def test_approval_id_uses_the_audit_schema_slug_pattern(self) -> None:
        audit_schema = json.loads((REPO_ROOT / "schema" / "audit.schema.json").read_text(encoding="utf-8"))
        registry_schema = json.loads((REPO_ROOT / "schema" / "approved-analyzers.schema.json").read_text(encoding="utf-8"))
        expected_pattern = audit_schema["$defs"]["id"]["pattern"]
        self.assertEqual(expected_pattern, "^[a-z][a-z0-9_-]{0,79}$")
        self.assertEqual(registry_schema["$defs"]["approvalId"]["pattern"], expected_pattern)
        self.assertEqual(registry_module.APPROVAL_ID.pattern, expected_pattern)

        entry, _, _ = self.valid_entry()
        entry["approval_id"] = "UnitTestOnly"
        registry = self.write_registry([entry])
        with self.assertRaisesRegex(ValueError, "invalid approval_id"):
            load_approved_analyzers(registry, self.root)

    def test_evidence_path_schema_is_scoped_to_public_evaluations(self) -> None:
        schema = json.loads((REPO_ROOT / "schema" / "approved-analyzers.schema.json").read_text(encoding="utf-8"))
        pattern = re.compile(schema["$defs"]["repoEvidencePath"]["pattern"])
        accepted = "evaluations/evidence/fixture.json"
        self.assertIsNotNone(pattern.fullmatch(accepted))
        for rejected in (
            "../outside.json",
            "evaluations/../outside.json",
            "evaluations/./fixture.json",
            "elsewhere/fixture.json",
            "/evaluations/fixture.json",
            "evaluations//fixture.json",
        ):
            with self.subTest(path=rejected):
                self.assertIsNone(pattern.fullmatch(rejected))

    def test_evaluation_record_path_cannot_escape_or_be_noncanonical(self) -> None:
        entry, _, _ = self.valid_entry()
        entry["evaluation_record"]["path"] = "../evaluations/fixture-evaluation.json"
        registry = self.write_registry([entry])
        with self.assertRaisesRegex(ValueError, "safe repository-relative JSON path"):
            load_approved_analyzers(registry, self.root)

    def test_evaluation_record_requires_complete_held_out_evidence_and_reviews(self) -> None:
        entry, _, _ = self.valid_entry()
        record_path = self.root / "evaluations" / "fixture-evaluation.json"

        weak = evaluation_record(self.root, BASE_BINDING)
        del weak["task_results"][-1]
        record_path.write_text(json.dumps(weak) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "exactly one result for every required task"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        weak = evaluation_record(self.root, BASE_BINDING)
        weak["held_out_corpus"]["languages"] = ["hebrew"]
        record_path.write_text(json.dumps(weak) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "include distinct Hebrew and Aramaic"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        weak = evaluation_record(self.root, BASE_BINDING)
        weak["run_profile"]["repeated_run_count"] = 1
        record_path.write_text(json.dumps(weak) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "repeated_run_count must be an integer >= 2"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        weak = evaluation_record(self.root, BASE_BINDING)
        weak["review"]["reviewers"] = weak["review"]["reviewers"][:1]
        record_path.write_text(json.dumps(weak) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "at least two named reviewers"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_model_authorship_and_exposure_cannot_qualify_as_human_annotations(self) -> None:
        for field, value, expected_error in (
            ("actor_type", "model", "must declare actor_type='human'"),
            ("role", [], "must declare a source-language or formal-methods role"),
            ("model_evidence_exposure", "seen", "must declare no exposure to model evidence"),
        ):
            with self.subTest(field=field):
                entry, _, record_path = self.valid_entry()
                record = json.loads(record_path.read_text(encoding="utf-8"))
                annotation_ref = record["held_out_corpus"]["annotation_manifest"]
                manifest = json.loads((self.root / annotation_ref["path"]).read_text(encoding="utf-8"))
                evidence_ref = manifest["items"][0]["annotations"][0]["evidence"]
                evidence = json.loads((self.root / evidence_ref["path"]).read_text(encoding="utf-8"))
                evidence[field] = value
                replace_evidence(self.root, evidence_ref, evidence)
                replace_evidence(self.root, annotation_ref, manifest)
                record_path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
                entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()

                with self.assertRaisesRegex(ValueError, expected_error):
                    load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_v1_annotation_evidence_and_annotator_as_adjudicator_fail_closed(self) -> None:
        entry, _, record_path = self.valid_entry()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        annotation_ref = record["held_out_corpus"]["annotation_manifest"]
        manifest = json.loads((self.root / annotation_ref["path"]).read_text(encoding="utf-8"))
        manifest["schema_version"] = 1
        replace_evidence(self.root, annotation_ref, manifest)
        record_path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "annotation manifest has an unsupported schema_version"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        entry, _, record_path = self.valid_entry()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        adjudication_ref = record["held_out_corpus"]["adjudicated_labels"]
        manifest = json.loads((self.root / adjudication_ref["path"]).read_text(encoding="utf-8"))
        outcome_ref = manifest["items"][0]["outcome"]
        outcome = json.loads((self.root / outcome_ref["path"]).read_text(encoding="utf-8"))
        outcome["adjudicator_id"] = "reader-a"
        replace_evidence(self.root, outcome_ref, outcome)
        replace_evidence(self.root, adjudication_ref, manifest)
        record_path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "adjudicator must be distinct from every annotator"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_v1_per_item_annotation_and_adjudication_evidence_fail_closed(self) -> None:
        entry, _, record_path = self.valid_entry()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        annotation_ref = record["held_out_corpus"]["annotation_manifest"]
        manifest = json.loads((self.root / annotation_ref["path"]).read_text(encoding="utf-8"))
        evidence_ref = manifest["items"][0]["annotations"][0]["evidence"]
        evidence = json.loads((self.root / evidence_ref["path"]).read_text(encoding="utf-8"))
        evidence["schema_version"] = 1
        replace_evidence(self.root, evidence_ref, evidence)
        replace_evidence(self.root, annotation_ref, manifest)
        record_path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "per-item annotation evidence has an unsupported schema_version"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        entry, _, record_path = self.valid_entry()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        adjudication_ref = record["held_out_corpus"]["adjudicated_labels"]
        manifest = json.loads((self.root / adjudication_ref["path"]).read_text(encoding="utf-8"))
        outcome_ref = manifest["items"][0]["outcome"]
        outcome = json.loads((self.root / outcome_ref["path"]).read_text(encoding="utf-8"))
        outcome["schema_version"] = 1
        replace_evidence(self.root, outcome_ref, outcome)
        replace_evidence(self.root, adjudication_ref, manifest)
        record_path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "per-item adjudication outcome has an unsupported schema_version"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_evaluation_record_is_bound_to_exact_analyzer_and_recomputed_metrics(self) -> None:
        entry, _, _ = self.valid_entry()
        record_path = self.root / "evaluations" / "fixture-evaluation.json"

        wrong_binding = evaluation_record(self.root, BASE_BINDING)
        wrong_binding["analyzer_binding"]["model_sha256"] = "f" * 64
        record_path.write_text(json.dumps(wrong_binding) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "does not match approved analyzer model_sha256"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        bad_metric = evaluation_record(self.root, BASE_BINDING)
        bad_metric["task_results"][0]["precision_ci95"] = [0.2, 0.8]
        record_path.write_text(json.dumps(bad_metric) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(
            ValueError,
            "precision 95% confidence interval does not match deterministic source-work bootstrap",
        ):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_evaluation_metrics_and_intervals_are_recomputed_from_predictions(self) -> None:
        entry, _, record_path = self.valid_entry()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        record["task_results"][0]["true_positive"] -= 1
        record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(
            ValueError,
            "metric counts do not match bound per-item predictions and adjudicated labels",
        ):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        record = json.loads(record_path.read_text(encoding="utf-8"))
        record["task_results"][0]["true_positive"] += 1
        record["task_results"][0]["precision_ci95"] = [0.99, 1.0]
        record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(
            ValueError,
            "confidence interval does not match deterministic source-work bootstrap",
        ):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_prediction_mismatch_and_error_report_are_bound_per_run_and_item(self) -> None:
        entry, _, record_path = self.valid_entry()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        run_ref = record["run_profile"]["raw_output_manifest"]
        run_manifest = json.loads((self.root / run_ref["path"]).read_text(encoding="utf-8"))
        output_ref = run_manifest["runs"][0]["items"][0]["output"]
        output = json.loads((self.root / output_ref["path"]).read_text(encoding="utf-8"))
        output["semantic_result"]["task_labels"]["source_span_locator"] = ["wrong-span"]
        replace_evidence(self.root, output_ref, output)
        replace_evidence(self.root, run_ref, run_manifest)
        record["run_profile"]["stable_item_count"] -= 1
        record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(
            ValueError,
            "metric counts do not match bound per-item predictions and adjudicated labels",
        ):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        entry, _, record_path = self.valid_entry()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        result = record["task_results"][0]
        report_ref = result["error_analysis"]["report"]
        replace_evidence(
            self.root,
            report_ref,
            {
                "schema_version": 1,
                "task_id": result["task_id"],
                "items": [
                    {
                        "run_id": "run-a",
                        "item_id": "test-item-1",
                        "categories": ["wrong_source_span"],
                    }
                ],
            },
        )
        record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(
            ValueError,
            "error report has a matched, unknown or repeated run/item row",
        ):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_empty_raw_model_response_is_rejected(self) -> None:
        entry, _, record_path = self.valid_entry()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        run_ref = record["run_profile"]["raw_output_manifest"]
        run_manifest = json.loads((self.root / run_ref["path"]).read_text(encoding="utf-8"))
        output_ref = run_manifest["runs"][0]["items"][0]["output"]
        output = json.loads((self.root / output_ref["path"]).read_text(encoding="utf-8"))
        output["semantic_result"]["raw_response"] = "  "
        replace_evidence(self.root, output_ref, output)
        replace_evidence(self.root, run_ref, run_manifest)
        record_path.write_text(json.dumps(record) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "raw_response must not be empty"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_source_work_bootstrap_is_deterministic_and_keeps_clusters_intact(self) -> None:
        task_id = "source_span_locator"
        item_ids = ("work-a-item-1", "work-a-item-2", "work-b-item-1", "work-b-item-2")
        item_to_work = {
            "work-a-item-1": "work-a",
            "work-a-item-2": "work-a",
            "work-b-item-1": "work-b",
            "work-b-item-2": "work-b",
        }
        gold = {
            item_id: {task_id: frozenset({"gold-span"})} for item_id in item_ids
        }
        predictions = {
            "run-a": {
                item_id: {
                    task_id: frozenset(
                        {"gold-span"} if item_to_work[item_id] == "work-a" else {"wrong-span"}
                    )
                }
                for item_id in item_ids
            }
        }
        first = registry_module._score_task(
            task_id=task_id,
            item_to_work=item_to_work,
            gold_by_item=gold,
            predictions_by_run=predictions,
            seed=91,
            replicates=1000,
        )
        second = registry_module._score_task(
            task_id=task_id,
            item_to_work=item_to_work,
            gold_by_item=gold,
            predictions_by_run=predictions,
            seed=91,
            replicates=1000,
        )
        self.assertEqual(first, second)
        self.assertEqual(
            (first["true_positive"], first["false_positive"], first["false_negative"]),
            (2, 2, 2),
        )
        self.assertEqual(first["exact_match_count"], 2)
        self.assertEqual(first["precision_ci95"], [0.0, 1.0])
        self.assertEqual(first["recall_ci95"], [0.0, 1.0])

    def test_percentile_interval_validation_does_not_require_containing_the_point_estimate(self) -> None:
        self.assertEqual(
            registry_module._require_ci([0.0, 0.9], metric="fixture"),
            [0.0, 0.9],
        )

    def test_evaluation_record_rejects_values_outside_schema_enums(self) -> None:
        entry, _, _ = self.valid_entry()
        record_path = self.root / "evaluations" / "fixture-evaluation.json"

        invalid_language = evaluation_record(self.root, BASE_BINDING)
        invalid_language["held_out_corpus"]["languages"].append("unknown-script")
        record_path.write_text(json.dumps(invalid_language) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "no unknown languages"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        invalid_dimension = evaluation_record(self.root, BASE_BINDING)
        invalid_dimension["held_out_corpus"]["split_dimensions"].append("random-row")
        record_path.write_text(json.dumps(invalid_dimension) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "must split by source_work"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        stale_scorer = evaluation_record(self.root, BASE_BINDING)
        stale_scorer["ci_metadata"]["scorer_sha256"] = "e" * 64
        record_path.write_text(json.dumps(stale_scorer) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(
            ValueError,
            "scorer SHA-256 does not match this validator",
        ):
            load_approved_analyzers(self.write_registry([entry]), self.root)

    def test_rejected_evaluation_cannot_back_an_approval(self) -> None:
        entry, _, _ = self.valid_entry()
        record_path = self.root / "evaluations" / "fixture-evaluation.json"
        record_path.write_text(json.dumps(evaluation_record(self.root, BASE_BINDING, decision="rejected")) + "\n", encoding="utf-8")
        entry["evaluation_record"]["sha256"] = hashlib.sha256(record_path.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "not approved by every named reviewer"):
            load_approved_analyzers(self.write_registry([entry]), self.root)

        entry["evaluation_record"]["path"] = "evaluations//fixture-evaluation.json"
        registry = self.write_registry([entry])
        with self.assertRaisesRegex(ValueError, "safe repository-relative JSON path"):
            load_approved_analyzers(registry, self.root)


if __name__ == "__main__":
    unittest.main()
