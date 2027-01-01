"""Load the reviewed allowlist for semantic analyzers used in public feeds.

Approval is an explicit repository change. Source-analysis metadata alone can
never approve an analyzer. The registry starts empty, so public publication is
denied until a versioned evaluation record and exact runtime/model binding have
been reviewed and added.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any

if __package__:
    from .human_evidence_signatures import (
        canonical_payload_bytes,
        load_trust_bundle,
        verify_signed_document,
    )
else:
    from human_evidence_signatures import (
        canonical_payload_bytes,
        load_trust_bundle,
        verify_signed_document,
    )


REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = REPO_ROOT / "config" / "approved-analyzers.json"
CI_SCORER_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
REGISTRY_KEYS = {"schema_version", "approved_analyzers"}
ENTRY_KEYS = {
    "approval_id",
    "engine_id",
    "engine_version",
    "adapter_sha256",
    "model_id",
    "model_sha256",
    "prompt_sha256",
    "runtime_toolchain_sha256",
    "evaluation_record",
}
BINDING_KEYS = (
    "engine_id",
    "engine_version",
    "adapter_sha256",
    "model_id",
    "model_sha256",
    "prompt_sha256",
    "runtime_toolchain_sha256",
)
RUN_KEYS = ("approval_id", *BINDING_KEYS, "evaluation_record_sha256")
EVALUATION_KEYS = {"path", "sha256"}
EVALUATION_EVIDENCE_KEYS = {"path", "sha256"}
EVALUATION_RECORD_KEYS = {
    "schema_version",
    "evaluation_id",
    "acceptance_policy_id",
    "ci_metadata",
    "analyzer_binding",
    "held_out_corpus",
    "run_profile",
    "task_results",
    "review",
}
CORPUS_KEYS = {
    "corpus_manifest",
    "held_out_manifest",
    "split_manifest",
    "source_work_ids",
    "annotation_manifest",
    "adjudicated_labels",
    "source_work_count",
    "source_edition_count",
    "sample_count",
    "languages",
    "split_dimensions",
    "used_for_model_prompt_or_threshold_selection",
}
RUN_PROFILE_KEYS = {
    "output_protocol_version",
    "decoder_settings",
    "raw_output_manifest",
    "hardware_profile",
    "repeated_run_count",
    "source_work_cluster_sizes",
    "compared_item_count",
    "stable_item_count",
}
TASK_IDS = {
    "source_span_locator",
    "attribution_historical_layer",
    "premise_role",
    "proposition_formalization",
    "atom_meaning",
    "material_claim_coverage",
    "first_issue_classification",
}
TASK_RESULT_KEYS = {
    "task_id",
    "sample_count",
    "true_positive",
    "false_positive",
    "false_negative",
    "exact_match_count",
    "precision_ci95",
    "recall_ci95",
    "exact_match_ci95",
    "acceptance_thresholds",
    "error_analysis",
}
ACCEPTANCE_THRESHOLD_KEYS = {
    "minimum_precision_lcb95",
    "minimum_recall_lcb95",
    "minimum_exact_match_lcb95",
    "maximum_false_supported",
    "maximum_false_contradiction",
    "maximum_false_gap",
    "maximum_misattributed_source",
    "maximum_missing_material_claim",
    "maximum_wrong_source_span",
}
ERROR_ANALYSIS_KEYS = {
    "total_errors",
    "false_supported",
    "false_contradiction",
    "false_gap",
    "misattributed_source",
    "missing_material_claim",
    "wrong_source_span",
    "summary",
    "report",
}
REVIEW_KEYS = {"decision", "date", "rationale", "reviewers"}
REVIEWER_KEYS = {
    "schema_version",
    "reviewer_id",
    "actor_type",
    "role",
    "qualification",
    "qualification_attestation",
    "model_evidence_exposure",
    "date",
    "decision",
    "evaluation_subject_sha256",
    "rationale",
    "signature",
}
REVIEWER_ROLES = {"source_language_reader", "formal_methods_reviewer"}
HUMAN_EVIDENCE_SCHEMA_VERSION = 3
HUMAN_EVIDENCE_TRUST_ENV = "HSA_HUMAN_EVIDENCE_TRUST_SHA256"
MAX_HUMAN_QUALIFICATION_LENGTH = 2048
MAX_REVIEW_RATIONALE_LENGTH = 16384
TASK_ID = re.compile(r"^[a-z][a-z0-9_]{0,79}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
APPROVAL_ID = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
STABLE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")

# This is a deliberately conservative floor for analyzer eligibility. It does
# not imply that a model is correct on a particular audit; every published audit
# still needs complete claim coverage and checked formal results.
ACCEPTANCE_POLICY_ID = "hsa-semantic-v2"
TASK_ACCEPTANCE_THRESHOLDS: dict[str, dict[str, float | int]] = {
    "source_span_locator": {
        "minimum_precision_lcb95": 0.98,
        "minimum_recall_lcb95": 0.99,
        "minimum_exact_match_lcb95": 0.95,
        "maximum_false_supported": 0,
        "maximum_false_contradiction": 0,
        "maximum_false_gap": 0,
        "maximum_misattributed_source": 0,
        "maximum_missing_material_claim": 0,
        "maximum_wrong_source_span": 0,
    },
    "attribution_historical_layer": {
        "minimum_precision_lcb95": 0.99,
        "minimum_recall_lcb95": 0.99,
        "minimum_exact_match_lcb95": 0.98,
        "maximum_false_supported": 0,
        "maximum_false_contradiction": 0,
        "maximum_false_gap": 0,
        "maximum_misattributed_source": 0,
        "maximum_missing_material_claim": 0,
        "maximum_wrong_source_span": 0,
    },
    "premise_role": {
        "minimum_precision_lcb95": 0.95,
        "minimum_recall_lcb95": 0.95,
        "minimum_exact_match_lcb95": 0.95,
        "maximum_false_supported": 0,
        "maximum_false_contradiction": 0,
        "maximum_false_gap": 0,
        "maximum_misattributed_source": 0,
        "maximum_missing_material_claim": 0,
        "maximum_wrong_source_span": 0,
    },
    "proposition_formalization": {
        "minimum_precision_lcb95": 0.98,
        "minimum_recall_lcb95": 0.98,
        "minimum_exact_match_lcb95": 0.95,
        "maximum_false_supported": 0,
        "maximum_false_contradiction": 0,
        "maximum_false_gap": 0,
        "maximum_misattributed_source": 0,
        "maximum_missing_material_claim": 0,
        "maximum_wrong_source_span": 0,
    },
    "atom_meaning": {
        "minimum_precision_lcb95": 0.98,
        "minimum_recall_lcb95": 0.98,
        "minimum_exact_match_lcb95": 0.95,
        "maximum_false_supported": 0,
        "maximum_false_contradiction": 0,
        "maximum_false_gap": 0,
        "maximum_misattributed_source": 0,
        "maximum_missing_material_claim": 0,
        "maximum_wrong_source_span": 0,
    },
    "material_claim_coverage": {
        "minimum_precision_lcb95": 0.95,
        "minimum_recall_lcb95": 0.99,
        "minimum_exact_match_lcb95": 0.95,
        "maximum_false_supported": 0,
        "maximum_false_contradiction": 0,
        "maximum_false_gap": 0,
        "maximum_misattributed_source": 0,
        "maximum_missing_material_claim": 0,
        "maximum_wrong_source_span": 0,
    },
    "first_issue_classification": {
        "minimum_precision_lcb95": 0.99,
        "minimum_recall_lcb95": 0.99,
        "minimum_exact_match_lcb95": 0.99,
        "maximum_false_supported": 0,
        "maximum_false_contradiction": 0,
        "maximum_false_gap": 0,
        "maximum_misattributed_source": 0,
        "maximum_missing_material_claim": 0,
        "maximum_wrong_source_span": 0,
    },
}
ERROR_COUNT_FIELDS = (
    "false_supported",
    "false_contradiction",
    "false_gap",
    "misattributed_source",
    "missing_material_claim",
    "wrong_source_span",
)
ERROR_REPORT_CATEGORIES = set(ERROR_COUNT_FIELDS)
CI_METHOD = "hsa_sha256_source_work_percentile_v1"
CI_REPLICATE_MINIMUM = 1_000
CI_REPLICATE_MAXIMUM = 10_000


def _object_without_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _read_json(path: Path) -> Any:
    try:
        return json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_object_without_duplicate_keys,
        )
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError(f"cannot read valid JSON from {path}: {error}") from error


def _safe_repo_file(
    path_text: object,
    *,
    repo_root: Path,
    label: str,
    suffix: str | None = ".json",
    required_prefix: str | None = None,
) -> Path:
    if not isinstance(path_text, str) or not path_text or "\\" in path_text:
        extension = " JSON" if suffix == ".json" else ""
        raise ValueError(f"{label} path must be a repository-relative{extension} path")
    relative = PurePosixPath(path_text)
    if (
        relative.is_absolute()
        or not relative.parts
        or any(part in {"", ".", ".."} for part in relative.parts)
        or (suffix is not None and relative.suffix != suffix)
        or path_text != relative.as_posix()
    ):
        extension = " JSON" if suffix == ".json" else ""
        raise ValueError(f"{label} path must be a safe repository-relative{extension} path")
    if required_prefix is not None and not path_text.startswith(required_prefix):
        raise ValueError(f"{label} path must be under {required_prefix}")

    root = repo_root.resolve()
    candidate = root.joinpath(*relative.parts)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"{label} path must not traverse a symbolic link")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as error:
        raise ValueError(f"{label} path is missing or escapes the repository") from error
    if not resolved.is_file():
        raise ValueError(f"{label} path is not a regular file")
    return resolved


def _require_evidence_ref(value: object, *, repo_root: Path, label: str) -> dict[str, Any]:
    evidence = _require_keys(value, EVALUATION_EVIDENCE_KEYS, label)
    path = _safe_repo_file(
        evidence.get("path"),
        repo_root=repo_root,
        label=label,
        suffix=None,
        required_prefix="evaluations/",
    )
    expected_digest = _require_digest(evidence.get("sha256"), f"{label}.sha256")
    actual_digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual_digest != expected_digest:
        raise ValueError(f"{label} SHA-256 does not match its file")
    return evidence


def _read_evidence_json(value: object, *, repo_root: Path, label: str) -> dict[str, Any]:
    evidence = _require_evidence_ref(value, repo_root=repo_root, label=label)
    path = _safe_repo_file(
        evidence.get("path"),
        repo_root=repo_root,
        label=label,
        suffix=None,
        required_prefix="evaluations/",
    )
    document = _read_json(path)
    if not isinstance(document, dict):
        raise ValueError(f"{label} must contain a JSON object")
    return document


def _require_stable_id(value: object, label: str) -> str:
    if not isinstance(value, str) or not STABLE_ID.fullmatch(value):
        raise ValueError(f"{label} must be a stable ASCII identifier")
    return value


def _require_manifest_version(document: dict[str, Any], label: str) -> None:
    if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        raise ValueError(f"{label} has an unsupported schema_version")


def _require_human_evidence_version(document: dict[str, Any], label: str) -> None:
    if (
        type(document.get("schema_version")) is not int
        or document["schema_version"] != HUMAN_EVIDENCE_SCHEMA_VERSION
    ):
        raise ValueError(f"{label} has an unsupported schema_version")


def _require_human_provenance(document: dict[str, Any], label: str) -> str:
    if document.get("actor_type") != "human":
        raise ValueError(f"{label} must declare actor_type='human'")
    role = document.get("role")
    if not isinstance(role, str) or role not in REVIEWER_ROLES:
        raise ValueError(f"{label} must declare a source-language or formal-methods role")
    qualification = document.get("qualification")
    if (
        not isinstance(qualification, str)
        or not qualification.strip()
        or qualification != qualification.strip()
        or len(qualification) > MAX_HUMAN_QUALIFICATION_LENGTH
    ):
        raise ValueError(
            f"{label} qualification must be trimmed, non-empty, and at most "
            f"{MAX_HUMAN_QUALIFICATION_LENGTH} characters"
        )
    if document.get("qualification_attestation") != "self_attested":
        raise ValueError(f"{label} qualification must be explicitly self-attested")
    if document.get("model_evidence_exposure") != "none":
        raise ValueError(f"{label} must declare no exposure to model evidence")
    return role


def _check_split_manifest(
    corpus: dict[str, Any],
    *,
    repo_root: Path,
) -> tuple[set[str], set[str], set[str], set[str], dict[str, str], dict[str, str]]:
    split = _read_evidence_json(
        corpus.get("split_manifest"),
        repo_root=repo_root,
        label="evaluation split manifest",
    )
    if set(split) != {"schema_version", "items"}:
        raise ValueError("evaluation split manifest has missing or unexpected fields")
    _require_manifest_version(split, "evaluation split manifest")
    rows = split.get("items")
    if not isinstance(rows, list) or not rows:
        raise ValueError("evaluation split manifest must contain per-item rows")

    item_ids: set[str] = set()
    partition_by_group: dict[tuple[str, str], str] = {}
    partitions: set[str] = set()
    test_item_ids: set[str] = set()
    test_work_ids: set[str] = set()
    test_edition_ids: set[str] = set()
    test_languages: set[str] = set()
    test_item_to_work: dict[str, str] = {}
    test_item_to_edition: dict[str, str] = {}
    for row in rows:
        expected = {
            "item_id",
            "source_work_id",
            "source_edition_id",
            "author_id",
            "historical_period_id",
            "language",
            "partition",
        }
        row = _require_keys(row, expected, "evaluation split manifest item")
        item_id = _require_stable_id(row.get("item_id"), "split manifest item_id")
        if item_id in item_ids:
            raise ValueError("evaluation split manifest repeats an item_id")
        item_ids.add(item_id)

        values = {
            "source_work": _require_stable_id(row.get("source_work_id"), "split source_work_id"),
            "source_edition": _require_stable_id(row.get("source_edition_id"), "split source_edition_id"),
            "author": _require_stable_id(row.get("author_id"), "split author_id"),
            "historical_period": _require_stable_id(
                row.get("historical_period_id"), "split historical_period_id"
            ),
        }
        language = row.get("language")
        if language not in {"hebrew", "aramaic", "english", "other"}:
            raise ValueError("evaluation split manifest has an unknown language")
        partition = row.get("partition")
        if partition not in {"train", "validation", "test"}:
            raise ValueError("evaluation split manifest partition must be train, validation or test")
        partitions.add(partition)
        for dimension, identifier in values.items():
            key = (dimension, identifier)
            existing_partition = partition_by_group.setdefault(key, partition)
            if existing_partition != partition:
                raise ValueError(
                    f"evaluation split manifest leaks {dimension} {identifier!r} across partitions"
                )
        if partition == "test":
            test_item_ids.add(item_id)
            test_work_ids.add(values["source_work"])
            test_edition_ids.add(values["source_edition"])
            test_languages.add(language)
            test_item_to_work[item_id] = values["source_work"]
            test_item_to_edition[item_id] = values["source_edition"]
    if partitions != {"train", "validation", "test"}:
        raise ValueError("evaluation split manifest must contain train, validation and test partitions")

    held_out = _read_evidence_json(
        corpus.get("held_out_manifest"),
        repo_root=repo_root,
        label="evaluation held-out manifest",
    )
    if set(held_out) != {"schema_version", "item_ids"}:
        raise ValueError("evaluation held-out manifest has missing or unexpected fields")
    _require_manifest_version(held_out, "evaluation held-out manifest")
    held_out_ids = held_out.get("item_ids")
    if (
        not isinstance(held_out_ids, list)
        or any(not isinstance(item_id, str) for item_id in held_out_ids)
        or len(held_out_ids) != len(set(held_out_ids))
        or set(held_out_ids) != test_item_ids
    ):
        raise ValueError("evaluation held-out manifest must list every test item exactly once")

    work_ids = _read_evidence_json(
        corpus.get("source_work_ids"),
        repo_root=repo_root,
        label="evaluation held-out source-work IDs",
    )
    if set(work_ids) != {"schema_version", "ids"}:
        raise ValueError("evaluation source-work ID file has missing or unexpected fields")
    _require_manifest_version(work_ids, "evaluation source-work ID file")
    source_ids = work_ids.get("ids")
    if (
        not isinstance(source_ids, list)
        or any(not isinstance(source_id, str) for source_id in source_ids)
        or len(source_ids) != len(set(source_ids))
        or set(source_ids) != test_work_ids
    ):
        raise ValueError("evaluation source-work ID file must match test work IDs exactly")
    return (
        test_item_ids,
        test_work_ids,
        test_edition_ids,
        test_languages,
        test_item_to_work,
        test_item_to_edition,
    )


def _check_annotation_evidence(
    value: object,
    *,
    repo_root: Path,
    expected_item_ids: set[str],
    expected_item_to_edition: dict[str, str],
    trust_bundle: dict[str, Any],
) -> dict[str, set[str]]:
    manifest = _read_evidence_json(
        value,
        repo_root=repo_root,
        label="evaluation annotation manifest",
    )
    if set(manifest) != {"schema_version", "items"}:
        raise ValueError("evaluation annotation manifest has missing or unexpected fields")
    _require_human_evidence_version(manifest, "evaluation annotation manifest")
    rows = manifest.get("items")
    if not isinstance(rows, list):
        raise ValueError("evaluation annotation manifest items must be a list")
    seen_items: set[str] = set()
    annotator_ids_by_item: dict[str, set[str]] = {}
    for row in rows:
        row = _require_keys(row, {"item_id", "annotations"}, "evaluation annotation manifest item")
        item_id = _require_stable_id(row.get("item_id"), "annotation item_id")
        if item_id in seen_items:
            raise ValueError("evaluation annotation manifest repeats an item_id")
        seen_items.add(item_id)
        annotations = row.get("annotations")
        if not isinstance(annotations, list) or len(annotations) < 2:
            raise ValueError(f"evaluation item {item_id!r} needs at least two human annotations")
        annotator_ids: set[str] = set()
        roles: set[str] = set()
        for annotation in annotations:
            annotation = _require_keys(
                annotation, {"annotator_id", "evidence"}, "evaluation per-item annotation"
            )
            annotator_id = _require_stable_id(annotation.get("annotator_id"), "annotator_id")
            if annotator_id in annotator_ids:
                raise ValueError(f"evaluation item {item_id!r} repeats an annotator_id")
            annotator_ids.add(annotator_id)
            document = _read_evidence_json(
                annotation.get("evidence"),
                repo_root=repo_root,
                label=f"evaluation annotation evidence for {item_id}",
            )
            expected = {
                "schema_version",
                "item_id",
                "source_edition_id",
                "annotator_id",
                "actor_type",
                "role",
                "qualification",
                "qualification_attestation",
                "model_evidence_exposure",
                "task_labels",
                "signature",
            }
            if set(document) != expected:
                raise ValueError("per-item annotation evidence has missing or unexpected fields")
            _require_human_evidence_version(document, "per-item annotation evidence")
            if (
                document.get("item_id") != item_id
                or document.get("source_edition_id") != expected_item_to_edition.get(item_id)
                or document.get("annotator_id") != annotator_id
            ):
                raise ValueError("per-item annotation evidence identity does not match its manifest")
            role = _require_human_provenance(document, "per-item annotation evidence")
            verify_signed_document(
                document,
                trust_bundle,
                expected_principal_id=annotator_id,
                expected_role=role,
            )
            roles.add(role)
            labels = document.get("task_labels")
            _require_task_labels(labels, "per-item annotation evidence task_labels")
        if not REVIEWER_ROLES.issubset(roles):
            raise ValueError(
                f"evaluation item {item_id!r} needs source-language and formal-methods annotations"
            )
        annotator_ids_by_item[item_id] = annotator_ids
    if seen_items != expected_item_ids:
        raise ValueError("evaluation annotation manifest must cover every test item exactly once")
    return annotator_ids_by_item


def _check_adjudication_evidence(
    value: object,
    *,
    repo_root: Path,
    expected_item_ids: set[str],
    expected_item_to_edition: dict[str, str],
    expected_annotator_ids_by_item: dict[str, set[str]],
    trust_bundle: dict[str, Any],
) -> dict[str, dict[str, frozenset[str]]]:
    manifest = _read_evidence_json(
        value,
        repo_root=repo_root,
        label="evaluation adjudication manifest",
    )
    if set(manifest) != {"schema_version", "items"}:
        raise ValueError("evaluation adjudication manifest has missing or unexpected fields")
    _require_human_evidence_version(manifest, "evaluation adjudication manifest")
    rows = manifest.get("items")
    if not isinstance(rows, list):
        raise ValueError("evaluation adjudication manifest items must be a list")
    seen_items: set[str] = set()
    labels_by_item: dict[str, dict[str, frozenset[str]]] = {}
    for row in rows:
        row = _require_keys(row, {"item_id", "outcome"}, "evaluation adjudication manifest item")
        item_id = _require_stable_id(row.get("item_id"), "adjudicated item_id")
        if item_id in seen_items:
            raise ValueError("evaluation adjudication manifest repeats an item_id")
        seen_items.add(item_id)
        outcome = _read_evidence_json(
            row.get("outcome"),
            repo_root=repo_root,
            label=f"evaluation adjudication outcome for {item_id}",
        )
        expected_outcome_keys = {
            "schema_version",
            "item_id",
            "source_edition_id",
            "adjudicator_id",
            "actor_type",
            "role",
            "qualification",
            "qualification_attestation",
            "independence_attestation",
            "independent_of",
            "model_evidence_exposure",
            "task_labels",
            "signature",
        }
        if set(outcome) != expected_outcome_keys:
            raise ValueError("per-item adjudication outcome has missing or unexpected fields")
        _require_human_evidence_version(outcome, "per-item adjudication outcome")
        if (
            outcome.get("item_id") != item_id
            or outcome.get("source_edition_id") != expected_item_to_edition.get(item_id)
        ):
            raise ValueError("per-item adjudication outcome identity does not match its manifest")
        adjudicator_id = _require_stable_id(outcome.get("adjudicator_id"), "adjudicator_id")
        role = _require_human_provenance(outcome, "per-item adjudication outcome")
        verify_signed_document(
            outcome,
            trust_bundle,
            expected_principal_id=adjudicator_id,
            expected_role=role,
        )
        if adjudicator_id in expected_annotator_ids_by_item.get(item_id, set()):
            raise ValueError("per-item adjudicator must be distinct from every annotator")
        if outcome.get("independence_attestation") != "self_attested":
            raise ValueError("per-item adjudication independence must be explicitly self-attested")
        independent_of = outcome.get("independent_of")
        _require_independent_of(
            independent_of,
            expected_annotator_ids=expected_annotator_ids_by_item.get(item_id, set()),
        )
        labels = outcome.get("task_labels")
        labels_by_item[item_id] = _require_task_labels(
            labels, f"per-item adjudication outcome for {item_id} task_labels"
        )
    if seen_items != expected_item_ids:
        raise ValueError("evaluation adjudication manifest must cover every test item exactly once")
    return labels_by_item


def _require_task_labels(value: object, label: str) -> dict[str, frozenset[str]]:
    if not isinstance(value, dict) or set(value) != TASK_IDS:
        raise ValueError(f"{label} must contain every required task exactly once")
    labels_by_task: dict[str, frozenset[str]] = {}
    for task_id in sorted(TASK_IDS):
        labels = value[task_id]
        if not isinstance(labels, list) or not labels:
            raise ValueError(f"{label}.{task_id} must be a non-empty label set")
        if any(not isinstance(item, str) or not STABLE_ID.fullmatch(item) for item in labels):
            raise ValueError(f"{label}.{task_id} contains an invalid stable label ID")
        if labels != sorted(set(labels)):
            raise ValueError(f"{label}.{task_id} must contain distinct labels in sorted order")
        labels_by_task[task_id] = frozenset(labels)
    return labels_by_task


def _require_independent_of(
    value: object,
    *,
    expected_annotator_ids: set[str],
) -> list[str]:
    if (
        not isinstance(value, list)
        or any(not isinstance(item, str) or not STABLE_ID.fullmatch(item) for item in value)
    ):
        raise ValueError("per-item adjudication must list stable annotator IDs")
    if value != sorted(set(value)):
        raise ValueError("per-item adjudication annotator IDs must be distinct and sorted")
    if set(value) != expected_annotator_ids:
        raise ValueError("per-item adjudication must identify every annotator it adjudicates")
    return value


def _require_raw_response(value: object, label: str) -> None:
    if isinstance(value, str):
        if not value.strip():
            raise ValueError(f"{label} must not be empty")
    elif isinstance(value, (dict, list)):
        if not value:
            raise ValueError(f"{label} must not be empty")
    else:
        raise ValueError(f"{label} must be a non-empty string, object or array")
    _canonical_json(value)


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError("evaluation semantic result must be canonical JSON data") from error


def _check_run_evidence(
    value: object,
    *,
    repo_root: Path,
    expected_item_ids: set[str],
    repeated_run_count: int,
) -> tuple[int, int, dict[str, dict[str, dict[str, frozenset[str]]]]]:
    manifest = _read_evidence_json(
        value,
        repo_root=repo_root,
        label="evaluation per-item run manifest",
    )
    if set(manifest) != {"schema_version", "runs"}:
        raise ValueError("evaluation per-item run manifest has missing or unexpected fields")
    _require_manifest_version(manifest, "evaluation per-item run manifest")
    runs = manifest.get("runs")
    if not isinstance(runs, list) or len(runs) != repeated_run_count:
        raise ValueError("evaluation per-item run manifest count does not match repeated_run_count")
    run_ids: set[str] = set()
    results_by_item: dict[str, list[str]] = {item_id: [] for item_id in expected_item_ids}
    predictions_by_run: dict[str, dict[str, dict[str, frozenset[str]]]] = {}
    for run in runs:
        run = _require_keys(run, {"run_id", "items"}, "evaluation run")
        run_id = _require_stable_id(run.get("run_id"), "evaluation run_id")
        if run_id in run_ids:
            raise ValueError("evaluation per-item run manifest repeats a run_id")
        run_ids.add(run_id)
        predictions_by_run[run_id] = {}
        items = run.get("items")
        if not isinstance(items, list):
            raise ValueError("evaluation run items must be a list")
        seen_items: set[str] = set()
        for item in items:
            item = _require_keys(item, {"item_id", "output"}, "evaluation per-item run")
            item_id = _require_stable_id(item.get("item_id"), "run item_id")
            if item_id in seen_items:
                raise ValueError(f"evaluation run {run_id!r} repeats item {item_id!r}")
            seen_items.add(item_id)
            output = _read_evidence_json(
                item.get("output"),
                repo_root=repo_root,
                label=f"evaluation output for {run_id}/{item_id}",
            )
            if set(output) != {"schema_version", "run_id", "item_id", "semantic_result"}:
                raise ValueError("per-item run output has missing or unexpected fields")
            _require_manifest_version(output, "per-item run output")
            if output.get("run_id") != run_id or output.get("item_id") != item_id:
                raise ValueError("per-item run output identity does not match its manifest")
            if item_id not in results_by_item:
                raise ValueError("evaluation run contains an item outside the held-out test set")
            semantic_result = _require_keys(
                output.get("semantic_result"),
                {"task_labels", "raw_response"},
                "per-item semantic result",
            )
            predictions_by_run[run_id][item_id] = _require_task_labels(
                semantic_result.get("task_labels"),
                f"per-item semantic result for {run_id}/{item_id} task_labels",
            )
            _require_raw_response(
                semantic_result.get("raw_response"),
                f"per-item semantic result for {run_id}/{item_id} raw_response",
            )
            results_by_item[item_id].append(_canonical_json(semantic_result))
        if seen_items != expected_item_ids:
            raise ValueError(f"evaluation run {run_id!r} must cover every test item exactly once")
    stable_count = sum(1 for outputs in results_by_item.values() if len(set(outputs)) == 1)
    return len(expected_item_ids), stable_count, predictions_by_run


def _bootstrap_cluster_index(
    *, seed: int, task_id: str, replicate: int, draw: int, cluster_count: int
) -> int:
    """Choose an exactly uniform, version-stable cluster index using SHA-256."""

    space = 1 << 256
    limit = space - space % cluster_count
    retry = 0
    while True:
        payload = (
            f"hsa-sha256-source-work-percentile-v1\0{seed}\0{task_id}\0"
            f"{replicate}\0{draw}\0{retry}"
        ).encode("ascii")
        value = int.from_bytes(hashlib.sha256(payload).digest(), "big")
        if value < limit:
            return value % cluster_count
        retry += 1


def _nearest_rank(values: list[float], probability: float) -> float:
    if not values:
        raise ValueError("bootstrap distribution must not be empty")
    ordered = sorted(values)
    index = max(0, math.ceil(probability * len(ordered)) - 1)
    return ordered[min(index, len(ordered) - 1)]


def _metric_ci95(values: list[float]) -> list[float]:
    return [_nearest_rank(values, 0.025), _nearest_rank(values, 0.975)]


def _score_task(
    *,
    task_id: str,
    item_to_work: dict[str, str],
    gold_by_item: dict[str, dict[str, frozenset[str]]],
    predictions_by_run: dict[str, dict[str, dict[str, frozenset[str]]]],
    seed: int,
    replicates: int,
) -> dict[str, Any]:
    """Recompute exact and set-overlap scores and source-work bootstrap CIs."""

    cluster_totals: dict[str, list[int]] = {}
    mismatch_rows: set[tuple[str, str]] = set()
    total_tp = total_fp = total_fn = total_exact = sample_count = 0
    for run_id, run_predictions in predictions_by_run.items():
        for item_id, item_predictions in run_predictions.items():
            predicted = item_predictions[task_id]
            adjudicated = gold_by_item[item_id][task_id]
            tp = len(predicted & adjudicated)
            fp = len(predicted - adjudicated)
            fn = len(adjudicated - predicted)
            exact = int(predicted == adjudicated)
            work_id = item_to_work[item_id]
            counts = cluster_totals.setdefault(work_id, [0, 0, 0, 0, 0])
            counts[0] += tp
            counts[1] += fp
            counts[2] += fn
            counts[3] += exact
            counts[4] += 1
            total_tp += tp
            total_fp += fp
            total_fn += fn
            total_exact += exact
            sample_count += 1
            if not exact:
                mismatch_rows.add((run_id, item_id))

    if not cluster_totals or sample_count == 0:
        raise ValueError(f"evaluation {task_id} has no source-work score observations")
    if total_tp + total_fp == 0 or total_tp + total_fn == 0:
        raise ValueError(f"evaluation {task_id} has an undefined precision or recall denominator")

    point = {
        "precision": total_tp / (total_tp + total_fp),
        "recall": total_tp / (total_tp + total_fn),
        "exact_match": total_exact / sample_count,
    }
    cluster_ids = sorted(cluster_totals)
    distributions: dict[str, list[float]] = {
        "precision": [],
        "recall": [],
        "exact_match": [],
    }
    for replicate in range(replicates):
        totals = [0, 0, 0, 0, 0]
        for draw in range(len(cluster_ids)):
            cluster_id = cluster_ids[
                _bootstrap_cluster_index(
                    seed=seed,
                    task_id=task_id,
                    replicate=replicate,
                    draw=draw,
                    cluster_count=len(cluster_ids),
                )
            ]
            cluster = cluster_totals[cluster_id]
            for index, value in enumerate(cluster):
                totals[index] += value
        tp, fp, fn, exact, samples = totals
        if samples == 0:
            raise ValueError(
                f"evaluation {task_id} bootstrap replicate {replicate} "
                "has an undefined exact-match denominator"
            )
        if tp + fp == 0:
            raise ValueError(
                f"evaluation {task_id} bootstrap replicate {replicate} "
                "has an undefined precision denominator"
            )
        if tp + fn == 0:
            raise ValueError(
                f"evaluation {task_id} bootstrap replicate {replicate} "
                "has an undefined recall denominator"
            )
        distributions["precision"].append(tp / (tp + fp))
        distributions["recall"].append(tp / (tp + fn))
        distributions["exact_match"].append(exact / samples)

    return {
        "sample_count": sample_count,
        "true_positive": total_tp,
        "false_positive": total_fp,
        "false_negative": total_fn,
        "exact_match_count": total_exact,
        "precision": point["precision"],
        "recall": point["recall"],
        "exact_match": point["exact_match"],
        "precision_ci95": _metric_ci95(distributions["precision"]),
        "recall_ci95": _metric_ci95(distributions["recall"]),
        "exact_match_ci95": _metric_ci95(distributions["exact_match"]),
        "mismatch_rows": mismatch_rows,
    }


def _require_keys(value: object, expected: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError(f"{label} has missing or unexpected fields")
    return value


def _require_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{label} must be a non-empty, trimmed string")
    return value


def _require_digest(value: object, label: str) -> str:
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        raise ValueError(f"{label} must be a lowercase SHA-256 digest")
    return value


def _require_count(value: object, label: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer >= {minimum}")
    return value


def _require_date(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{label} must be an ISO date") from error
    if parsed.isoformat() != value:
        raise ValueError(f"{label} must use canonical YYYY-MM-DD form")
    return value


def _require_ci(value: object, *, metric: str) -> list[float | int]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"evaluation {metric} 95% confidence interval must have two bounds")
    low, high = value
    if (
        isinstance(low, bool)
        or isinstance(high, bool)
        or not isinstance(low, (int, float))
        or not isinstance(high, (int, float))
        or not (0 <= low <= high <= 1)
    ):
        raise ValueError(f"evaluation {metric} 95% confidence interval is invalid")
    return value


def _check_evaluation_record(
    record: object,
    *,
    expected_binding: dict[str, Any],
    repo_root: Path,
    trust_bundle: dict[str, Any],
) -> dict[str, Any]:
    record = _require_keys(record, EVALUATION_RECORD_KEYS, "evaluation record")
    if type(record.get("schema_version")) is not int or record["schema_version"] != 2:
        raise ValueError("evaluation record has an unsupported schema_version")
    evaluation_id = record.get("evaluation_id")
    if not isinstance(evaluation_id, str) or not APPROVAL_ID.fullmatch(evaluation_id):
        raise ValueError("evaluation record has an invalid evaluation_id")
    if record.get("acceptance_policy_id") != ACCEPTANCE_POLICY_ID:
        raise ValueError("evaluation record has an unsupported acceptance_policy_id")
    ci_metadata = _require_keys(
        record.get("ci_metadata"),
        {"method", "unit", "seed", "replicates", "scorer_sha256"},
        "evaluation ci_metadata",
    )
    if ci_metadata.get("method") != CI_METHOD or ci_metadata.get("unit") != "source_work":
        raise ValueError("evaluation confidence intervals must use source-work cluster bootstrap")
    scorer_digest = _require_digest(
        ci_metadata.get("scorer_sha256"), "evaluation confidence interval scorer_sha256"
    )
    if scorer_digest != CI_SCORER_SHA256:
        raise ValueError("evaluation confidence interval scorer SHA-256 does not match this validator")
    seed = _require_count(ci_metadata.get("seed"), "evaluation confidence interval seed")
    if seed > 2**32 - 1:
        raise ValueError("evaluation confidence interval seed must fit in an unsigned 32-bit integer")
    replicates = _require_count(
        ci_metadata.get("replicates"),
        "evaluation confidence interval replicates",
        minimum=CI_REPLICATE_MINIMUM,
    )
    if replicates > CI_REPLICATE_MAXIMUM:
        raise ValueError(
            f"evaluation confidence interval replicates must be <= {CI_REPLICATE_MAXIMUM}"
        )

    binding = _require_keys(record.get("analyzer_binding"), set(BINDING_KEYS), "evaluation analyzer_binding")
    for field in BINDING_KEYS:
        if binding.get(field) != expected_binding[field]:
            raise ValueError(f"evaluation analyzer_binding does not match approved analyzer {field}")

    corpus = _require_keys(record.get("held_out_corpus"), CORPUS_KEYS, "evaluation held_out_corpus")
    for field in ("corpus_manifest",):
        _require_evidence_ref(
            corpus.get(field),
            repo_root=repo_root,
            label=f"evaluation held_out_corpus.{field}",
        )
    (
        test_item_ids,
        test_work_ids,
        test_edition_ids,
        test_languages,
        test_item_to_work,
        test_item_to_edition,
    ) = _check_split_manifest(corpus, repo_root=repo_root)
    source_work_count = _require_count(corpus.get("source_work_count"), "evaluation source_work_count", minimum=2)
    source_edition_count = _require_count(
        corpus.get("source_edition_count"), "evaluation source_edition_count", minimum=1
    )
    corpus_sample_count = _require_count(corpus.get("sample_count"), "evaluation corpus sample_count", minimum=1)
    if (
        corpus_sample_count != len(test_item_ids)
        or source_work_count != len(test_work_ids)
        or source_edition_count != len(test_edition_ids)
    ):
        raise ValueError("evaluation held-out corpus counts do not match the per-item split manifest")
    languages = corpus.get("languages")
    allowed_languages = {"hebrew", "aramaic", "english", "other"}
    if (
        not isinstance(languages, list)
        or any(not isinstance(value, str) for value in languages)
        or len(languages) != len(set(languages))
        or not set(languages).issubset(allowed_languages)
        or not {"hebrew", "aramaic"}.issubset(languages)
    ):
        raise ValueError("evaluation held_out_corpus must include distinct Hebrew and Aramaic labels and no unknown languages")
    if set(languages) != test_languages:
        raise ValueError("evaluation held-out languages do not match the per-item split manifest")
    split_dimensions = corpus.get("split_dimensions")
    allowed_split_dimensions = {"source_work", "author", "historical_period"}
    if (
        not isinstance(split_dimensions, list)
        or any(not isinstance(value, str) for value in split_dimensions)
        or len(split_dimensions) != len(set(split_dimensions))
        or not set(split_dimensions).issubset(allowed_split_dimensions)
        or not {"source_work", "author", "historical_period"}.issubset(split_dimensions)
    ):
        raise ValueError("evaluation held_out_corpus must split by source_work, author and historical_period")
    if corpus.get("used_for_model_prompt_or_threshold_selection") is not False:
        raise ValueError("evaluation held-out corpus must not be used for model, prompt or threshold selection")
    annotator_ids_by_item = _check_annotation_evidence(
        corpus.get("annotation_manifest"),
        repo_root=repo_root,
        expected_item_ids=test_item_ids,
        expected_item_to_edition=test_item_to_edition,
        trust_bundle=trust_bundle,
    )
    gold_by_item = _check_adjudication_evidence(
        corpus.get("adjudicated_labels"),
        repo_root=repo_root,
        expected_item_ids=test_item_ids,
        expected_item_to_edition=test_item_to_edition,
        expected_annotator_ids_by_item=annotator_ids_by_item,
        trust_bundle=trust_bundle,
    )

    profile = _require_keys(record.get("run_profile"), RUN_PROFILE_KEYS, "evaluation run_profile")
    if type(profile.get("output_protocol_version")) is not int or profile["output_protocol_version"] != 3:
        raise ValueError("evaluation run_profile must use source-analysis output protocol version 3")
    for field in ("decoder_settings", "hardware_profile"):
        _require_evidence_ref(
            profile.get(field),
            repo_root=repo_root,
            label=f"evaluation run_profile.{field}",
        )
    repeated_run_count = _require_count(
        profile.get("repeated_run_count"), "evaluation repeated_run_count", minimum=2
    )
    expected_source_work_cluster_sizes = sorted(
        sum(1 for work_id in test_item_to_work.values() if work_id == test_work_id)
        * repeated_run_count
        for test_work_id in test_work_ids
    )
    source_work_cluster_sizes = profile.get("source_work_cluster_sizes")
    if (
        not isinstance(source_work_cluster_sizes, list)
        or len(source_work_cluster_sizes) != source_work_count
        or any(type(size) is not int or size < 1 for size in source_work_cluster_sizes)
        or source_work_cluster_sizes != expected_source_work_cluster_sizes
    ):
        raise ValueError(
            "evaluation run_profile source_work_cluster_sizes do not match split-manifest item/run counts"
        )
    compared_count = _require_count(profile.get("compared_item_count"), "evaluation compared_item_count", minimum=1)
    stable_count = _require_count(profile.get("stable_item_count"), "evaluation stable_item_count")
    actual_compared_count, actual_stable_count, predictions_by_run = _check_run_evidence(
        profile.get("raw_output_manifest"),
        repo_root=repo_root,
        expected_item_ids=test_item_ids,
        repeated_run_count=repeated_run_count,
    )
    if compared_count != actual_compared_count or stable_count != actual_stable_count:
        raise ValueError("evaluation run_profile repeatability counts do not match bound per-item runs")

    task_results = record.get("task_results")
    if not isinstance(task_results, list) or len(task_results) != len(TASK_IDS):
        raise ValueError("evaluation must contain exactly one result for every required task")
    seen_tasks: set[str] = set()
    for result in task_results:
        result = _require_keys(result, TASK_RESULT_KEYS, "evaluation task result")
        task_id = result.get("task_id")
        if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id) or task_id not in TASK_IDS:
            raise ValueError("evaluation task result has an unknown task_id")
        if task_id in seen_tasks:
            raise ValueError("evaluation task results repeat a task_id")
        seen_tasks.add(task_id)
        sample_count = _require_count(result.get("sample_count"), f"evaluation {task_id} sample_count", minimum=1)
        expected_scores = _score_task(
            task_id=task_id,
            item_to_work=test_item_to_work,
            gold_by_item=gold_by_item,
            predictions_by_run=predictions_by_run,
            seed=seed,
            replicates=replicates,
        )
        if sample_count != expected_scores["sample_count"]:
            raise ValueError(
                f"evaluation {task_id} sample_count does not match bound per-item run outputs"
            )
        tp = _require_count(result.get("true_positive"), f"evaluation {task_id} true_positive")
        fp = _require_count(result.get("false_positive"), f"evaluation {task_id} false_positive")
        fn = _require_count(result.get("false_negative"), f"evaluation {task_id} false_negative")
        exact = _require_count(result.get("exact_match_count"), f"evaluation {task_id} exact_match_count")
        if (
            tp != expected_scores["true_positive"]
            or fp != expected_scores["false_positive"]
            or fn != expected_scores["false_negative"]
            or exact != expected_scores["exact_match_count"]
        ):
            raise ValueError(
                f"evaluation {task_id} metric counts do not match bound per-item predictions and adjudicated labels"
            )
        for metric in ("precision", "recall", "exact_match"):
            supplied_ci = _require_ci(
                result.get(f"{metric}_ci95"),
                metric=f"{task_id} {metric}",
            )
            if supplied_ci != expected_scores[f"{metric}_ci95"]:
                raise ValueError(
                    f"evaluation {task_id} {metric} 95% confidence interval does not match deterministic source-work bootstrap"
                )
        thresholds = _require_keys(
            result.get("acceptance_thresholds"),
            ACCEPTANCE_THRESHOLD_KEYS,
            f"evaluation {task_id} acceptance_thresholds",
        )
        expected_thresholds = TASK_ACCEPTANCE_THRESHOLDS[task_id]
        for field, expected_value in expected_thresholds.items():
            value = thresholds.get(field)
            if isinstance(expected_value, int):
                value = _require_count(value, f"evaluation {task_id} {field}")
            else:
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                    raise ValueError(f"evaluation {task_id} {field} must be a number from 0 to 1")
            if value != expected_value:
                raise ValueError(f"evaluation {task_id} acceptance threshold {field} does not match policy")
        if (
            result["precision_ci95"][0] < expected_thresholds["minimum_precision_lcb95"]
            or result["recall_ci95"][0] < expected_thresholds["minimum_recall_lcb95"]
            or result["exact_match_ci95"][0] < expected_thresholds["minimum_exact_match_lcb95"]
        ):
            raise ValueError(f"evaluation {task_id} does not meet its lower-bound acceptance thresholds")

        errors = _require_keys(result.get("error_analysis"), ERROR_ANALYSIS_KEYS, f"evaluation {task_id} error_analysis")
        total_errors = _require_count(errors.get("total_errors"), f"evaluation {task_id} total_errors")
        for field in ERROR_COUNT_FIELDS:
            error_count = _require_count(errors.get(field), f"evaluation {task_id} {field}")
            if error_count > total_errors:
                raise ValueError(f"evaluation {task_id} {field} cannot exceed total_errors")
            threshold_field = f"maximum_{field}"
            if error_count > expected_thresholds[threshold_field]:
                raise ValueError(f"evaluation {task_id} exceeds its acceptance threshold for {field}")
        _require_text(errors.get("summary"), f"evaluation {task_id} error summary")
        report = _read_evidence_json(
            errors.get("report"),
            repo_root=repo_root,
            label=f"evaluation {task_id} error report",
        )
        if set(report) != {"schema_version", "task_id", "items"}:
            raise ValueError(f"evaluation {task_id} error report has missing or unexpected fields")
        _require_manifest_version(report, f"evaluation {task_id} error report")
        if report.get("task_id") != task_id:
            raise ValueError(f"evaluation {task_id} error report task_id does not match")
        report_items = report.get("items")
        if not isinstance(report_items, list):
            raise ValueError(f"evaluation {task_id} error report items must be a list")
        report_row_ids: set[tuple[str, str]] = set()
        observed_error_counts = {field: 0 for field in ERROR_COUNT_FIELDS}
        for report_item in report_items:
            report_item = _require_keys(
                report_item,
                {"run_id", "item_id", "categories"},
                f"evaluation {task_id} error report item",
            )
            run_id = _require_stable_id(report_item.get("run_id"), "error report run_id")
            item_id = _require_stable_id(report_item.get("item_id"), "error report item_id")
            row_id = (run_id, item_id)
            if row_id not in expected_scores["mismatch_rows"] or row_id in report_row_ids:
                raise ValueError(
                    f"evaluation {task_id} error report has a matched, unknown or repeated run/item row"
                )
            report_row_ids.add(row_id)
            categories = report_item.get("categories")
            if (
                not isinstance(categories, list)
                or not categories
                or any(category not in ERROR_REPORT_CATEGORIES for category in categories)
                or len(categories) != len(set(categories))
            ):
                raise ValueError(f"evaluation {task_id} error report has invalid error categories")
            for category in categories:
                observed_error_counts[category] += 1
        if report_row_ids != expected_scores["mismatch_rows"]:
            raise ValueError(
                f"evaluation {task_id} error report does not cover every per-item run mismatch exactly once"
            )
        if total_errors != len(report_items) or any(
            errors[field] != observed_error_counts[field] for field in ERROR_COUNT_FIELDS
        ):
            raise ValueError(f"evaluation {task_id} error counts do not match the bound per-item report")
    if seen_tasks != TASK_IDS:
        raise ValueError("evaluation is missing one or more required tasks")

    review = _require_keys(record.get("review"), REVIEW_KEYS, "evaluation review")
    decision = review.get("decision")
    if not isinstance(decision, str) or decision not in {"approved", "rejected"}:
        raise ValueError("evaluation review decision must be approved or rejected")
    _require_date(review.get("date"), "evaluation review date")
    review_rationale = _require_text(review.get("rationale"), "evaluation review rationale")
    if len(review_rationale) > MAX_REVIEW_RATIONALE_LENGTH:
        raise ValueError(
            "evaluation review rationale exceeds "
            f"{MAX_REVIEW_RATIONALE_LENGTH} characters"
        )
    reviewers = review.get("reviewers")
    if not isinstance(reviewers, list) or len(reviewers) < 2:
        raise ValueError("evaluation review needs at least two signed human reviewers")
    review_subject = {key: value for key, value in record.items() if key != "review"}
    review_subject_sha256 = hashlib.sha256(canonical_payload_bytes(review_subject)).hexdigest()
    reviewer_ids: set[str] = set()
    roles: set[str] = set()
    for reviewer in reviewers:
        reviewer = _require_keys(reviewer, REVIEWER_KEYS, "evaluation reviewer")
        _require_human_evidence_version(reviewer, "evaluation reviewer")
        reviewer_id = _require_stable_id(reviewer.get("reviewer_id"), "evaluation reviewer_id")
        if reviewer_id in reviewer_ids:
            raise ValueError("evaluation review repeats a reviewer_id")
        reviewer_ids.add(reviewer_id)
        role = _require_human_provenance(reviewer, "evaluation reviewer")
        if role not in REVIEWER_ROLES:
            raise ValueError("evaluation reviewer role must be source_language_reader or formal_methods_reviewer")
        roles.add(role)
        _require_date(reviewer.get("date"), "evaluation reviewer date")
        reviewer_decision = reviewer.get("decision")
        if not isinstance(reviewer_decision, str) or reviewer_decision not in {"approved", "rejected"}:
            raise ValueError("evaluation reviewer decision must be approved or rejected")
        if reviewer.get("rationale") != review["rationale"]:
            raise ValueError("evaluation reviewer signature rationale does not match the review rationale")
        subject_digest = _require_digest(
            reviewer.get("evaluation_subject_sha256"),
            "evaluation reviewer evaluation_subject_sha256",
        )
        if subject_digest != review_subject_sha256:
            raise ValueError("evaluation reviewer signature is bound to another evaluation revision")
        verify_signed_document(
            reviewer,
            trust_bundle,
            expected_principal_id=reviewer_id,
            expected_role=role,
        )
    if roles != REVIEWER_ROLES:
        raise ValueError("evaluation review needs a source-language reader and a formal-methods reviewer")
    if decision != "approved" or any(reviewer["decision"] != "approved" for reviewer in reviewers):
        raise ValueError("evaluation record is not approved by every named reviewer")
    return record


def _check_entry(
    entry: object,
    *,
    repo_root: Path,
    trust_bundle: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(entry, dict) or set(entry) != ENTRY_KEYS:
        raise ValueError("approved analyzer has missing or unexpected fields")
    approval_id = entry.get("approval_id")
    if not isinstance(approval_id, str) or not APPROVAL_ID.fullmatch(approval_id):
        raise ValueError("approved analyzer has an invalid approval_id")
    for field in ("engine_id", "engine_version", "model_id"):
        value = entry.get(field)
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise ValueError(f"approved analyzer has an invalid {field}")
    for field in (
        "adapter_sha256",
        "model_sha256",
        "prompt_sha256",
        "runtime_toolchain_sha256",
    ):
        value = entry.get(field)
        if not isinstance(value, str) or not SHA256.fullmatch(value):
            raise ValueError(f"approved analyzer has an invalid {field}")

    evaluation = entry.get("evaluation_record")
    if not isinstance(evaluation, dict) or set(evaluation) != EVALUATION_KEYS:
        raise ValueError("approved analyzer needs an exact evaluation_record path and digest")
    record_path = _safe_repo_file(
        evaluation.get("path"),
        repo_root=repo_root,
        label="evaluation record",
        required_prefix="evaluations/",
    )
    expected_digest = evaluation.get("sha256")
    if not isinstance(expected_digest, str) or not SHA256.fullmatch(expected_digest):
        raise ValueError("approved analyzer has an invalid evaluation_record SHA-256")
    actual_digest = hashlib.sha256(record_path.read_bytes()).hexdigest()
    if actual_digest != expected_digest:
        raise ValueError("approved analyzer evaluation_record SHA-256 does not match its file")
    record = _read_json(record_path)
    _check_evaluation_record(
        record,
        expected_binding=entry,
        repo_root=repo_root,
        trust_bundle=trust_bundle,
    )

    return entry


def load_approved_analyzers(
    registry_path: Path | str | None = None,
    repo_root: Path | str | None = None,
    *,
    trust_bundle_path: Path | str | None = None,
    trust_bundle_sha256: str | None = None,
) -> list[dict[str, Any]]:
    """Read and validate the versioned analyzer approval registry."""

    path = Path(registry_path) if registry_path is not None else REGISTRY_PATH
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    document = _read_json(path)
    if not isinstance(document, dict) or set(document) != REGISTRY_KEYS:
        raise ValueError("semantic analyzer registry has missing or unexpected fields")
    if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        raise ValueError("semantic analyzer registry has an unsupported schema_version")
    rows = document.get("approved_analyzers")
    if not isinstance(rows, list):
        raise ValueError("semantic analyzer registry approved_analyzers must be a list")

    trust_bundle: dict[str, Any] | None = None
    if rows:
        trust_path = (
            Path(trust_bundle_path)
            if trust_bundle_path is not None
            else root / "config" / "human-evidence-trust.json"
        )
        expected_trust_digest = trust_bundle_sha256 or os.environ.get(HUMAN_EVIDENCE_TRUST_ENV)
        if not isinstance(expected_trust_digest, str) or not SHA256.fullmatch(expected_trust_digest):
            raise ValueError(
                f"{HUMAN_EVIDENCE_TRUST_ENV} must pin the external human-evidence trust bundle"
            )
        trust_bundle = load_trust_bundle(trust_path, expected_trust_digest)

    approved: list[dict[str, Any]] = []
    approval_ids: set[str] = set()
    bindings: set[tuple[str, ...]] = set()
    for raw in rows:
        if trust_bundle is None:
            raise ValueError("human-evidence trust bundle is required for every approval")
        entry = _check_entry(raw, repo_root=root, trust_bundle=trust_bundle)
        if entry["approval_id"] in approval_ids:
            raise ValueError("semantic analyzer registry repeats an approval_id")
        binding = tuple(str(entry[field]) for field in BINDING_KEYS)
        if binding in bindings:
            raise ValueError("semantic analyzer registry repeats an analyzer binding")
        approval_ids.add(entry["approval_id"])
        bindings.add(binding)
        approved.append(entry)
    return approved


def require_approved_analyzer(
    run: object,
    *,
    audit_id: str,
    registry_path: Path | str | None = None,
    repo_root: Path | str | None = None,
    trust_bundle_path: Path | str | None = None,
    trust_bundle_sha256: str | None = None,
) -> dict[str, Any]:
    """Return the exact matching approval or fail closed for public publication."""

    if not isinstance(run, dict):
        raise ValueError(f"{audit_id}: missing source-analysis run")
    for field in RUN_KEYS:
        value = run.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{audit_id}: source analysis is missing approved binding field {field}")
        if field.endswith("_sha256") and not SHA256.fullmatch(value):
            raise ValueError(f"{audit_id}: source analysis has an invalid {field}")

    actual = tuple(run[field] for field in RUN_KEYS)
    for entry in load_approved_analyzers(
        registry_path,
        repo_root,
        trust_bundle_path=trust_bundle_path,
        trust_bundle_sha256=trust_bundle_sha256,
    ):
        expected = (
            entry["approval_id"],
            *(entry[field] for field in BINDING_KEYS),
            entry["evaluation_record"]["sha256"],
        )
        if actual == expected:
            return entry
    raise ValueError(f"{audit_id}: source analyzer is not approved for public publication")
