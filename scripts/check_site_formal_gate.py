#!/usr/bin/env python3
"""Exercise the real Site gate with one valid and one tampered proof ZIP."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import zipfile


REPO = Path(__file__).resolve().parents[1]
SITE_BUILDER = REPO / "sites" / "human-slop-audit" / "build_feeds.py"
SPEC = importlib.util.spec_from_file_location("build_feeds", SITE_BUILDER)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load the Site feed builder")
build_feeds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_feeds)
from scripts.semantic_analyzer_registry import (  # noqa: E402
    ACCEPTANCE_POLICY_ID,
    BINDING_KEYS,
    CI_METHOD,
    CI_SCORER_SHA256,
    TASK_ACCEPTANCE_THRESHOLDS,
    TASK_IDS,
)

BASE = "https://formal-gate.example.test"
TEST_APPROVAL_ID = "test-fixture-only-v1"
TEST_EVALUATION_ID = "synthetic-gate-test-only-v1"
TEST_DATE = "2026-01-01"
TEST_QUEUE_SOURCE_ID_START = 9001


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_boundary(source_url: str) -> dict:
    """Return a marked simulation of publisher-checked boundary evidence."""

    return {
        "kind": "whole_document",
        "description": {
            "en": "TEST FIXTURE ONLY: simulated complete fictional document boundary.",
            "he": "לצורך בדיקה בלבד: גבול מדומה של מסמך בדיוני שלם.",
        },
        "evidence_url": source_url,
        "state": "publisher_page_checked",
    }


def test_source_url(source_url: str, queue_source_id: str) -> str:
    """Give the synthetic publisher URL the numeric ID used by its queue row."""

    parts = urlsplit(source_url)
    query = [(key, value) for key, value in parse_qsl(parts.query) if key != "id"]
    query.append(("id", queue_source_id))
    return urlunsplit(parts._replace(query=urlencode(query)))


def write_test_evidence(root: Path, name: str, document: dict) -> dict:
    """Write one explicitly synthetic evidence file under the evaluation root."""

    path = root / "evaluations" / "test-only" / "evidence" / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (json.dumps(document, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    path.write_bytes(content)
    return {
        "path": path.relative_to(root).as_posix(),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def build_test_evaluation_record(root: Path, binding: dict) -> dict:
    """Build a structurally valid, test-only record for the temporary registry.

    The fixture's perfect metrics are intentionally synthetic and are used only
    to exercise the formal Site gate. They are not evidence that an analyzer was
    evaluated or approved for production.
    """

    test_items = [
        {
            "item_id": "gate-test-hebrew",
            "source_work_id": "gate-work-hebrew",
            "source_edition_id": "gate-edition-hebrew",
            "author_id": "gate-author-hebrew",
            "historical_period_id": "gate-period-hebrew",
            "language": "hebrew",
            "partition": "test",
        },
        {
            "item_id": "gate-test-aramaic",
            "source_work_id": "gate-work-aramaic",
            "source_edition_id": "gate-edition-aramaic",
            "author_id": "gate-author-aramaic",
            "historical_period_id": "gate-period-aramaic",
            "language": "aramaic",
            "partition": "test",
        },
    ]
    split_rows = [
        {
            "item_id": "gate-train-item",
            "source_work_id": "gate-train-work",
            "source_edition_id": "gate-train-edition",
            "author_id": "gate-train-author",
            "historical_period_id": "gate-train-period",
            "language": "hebrew",
            "partition": "train",
        },
        {
            "item_id": "gate-validation-item",
            "source_work_id": "gate-validation-work",
            "source_edition_id": "gate-validation-edition",
            "author_id": "gate-validation-author",
            "historical_period_id": "gate-validation-period",
            "language": "aramaic",
            "partition": "validation",
        },
        *test_items,
    ]
    test_ids = [item["item_id"] for item in test_items]
    split_ref = write_test_evidence(
        root,
        "split-manifest",
        {"schema_version": 1, "items": split_rows},
    )
    held_out_ref = write_test_evidence(
        root,
        "held-out-manifest",
        {"schema_version": 1, "item_ids": test_ids},
    )
    source_work_ids_ref = write_test_evidence(
        root,
        "source-work-ids",
        {"schema_version": 1, "ids": [item["source_work_id"] for item in test_items]},
    )
    annotation_rows = []
    adjudication_rows = []
    for item_id in test_ids:
        annotation_rows.append(
            {
                "item_id": item_id,
                "annotations": [
                    {
                        "annotator_id": annotator_id,
                        "evidence": write_test_evidence(
                            root,
                            f"annotation-{item_id}-{annotator_id}",
                            {
                                "schema_version": 2,
                                "item_id": item_id,
                                "annotator_id": annotator_id,
                                "actor_type": "human",
                                "role": role,
                                "qualification": f"Synthetic fixture {role} qualification",
                                "qualification_attestation": "self_attested",
                                "model_evidence_exposure": "none",
                                "task_labels": {
                                    task_id: ["test-fixture-only"] for task_id in TASK_IDS
                                },
                            },
                        ),
                    }
                    for annotator_id, role in (
                        ("gate-reader-a", "source_language_reader"),
                        ("gate-reader-b", "formal_methods_reviewer"),
                    )
                ],
            }
        )
        adjudication_rows.append(
            {
                "item_id": item_id,
                "outcome": write_test_evidence(
                    root,
                    f"adjudication-{item_id}",
                    {
                        "schema_version": 2,
                        "item_id": item_id,
                        "adjudicator_id": "gate-adjudicator",
                        "actor_type": "human",
                        "role": "source_language_reader",
                        "qualification": "Synthetic fixture adjudicator qualification",
                        "qualification_attestation": "self_attested",
                        "independence_attestation": "self_attested",
                        "independent_of": ["gate-reader-a", "gate-reader-b"],
                        "model_evidence_exposure": "none",
                        "task_labels": {
                            task_id: ["test-fixture-only"] for task_id in TASK_IDS
                        },
                    },
                ),
            }
        )
    annotation_ref = write_test_evidence(
        root,
        "annotation-manifest",
        {"schema_version": 2, "items": annotation_rows},
    )
    adjudication_ref = write_test_evidence(
        root,
        "adjudication-manifest",
        {"schema_version": 2, "items": adjudication_rows},
    )
    run_rows = []
    for run_id in ("gate-run-a", "gate-run-b"):
        run_rows.append(
            {
                "run_id": run_id,
                "items": [
                    {
                        "item_id": item_id,
                        "output": write_test_evidence(
                            root,
                            f"output-{run_id}-{item_id}",
                            {
                                "schema_version": 1,
                                "run_id": run_id,
                                "item_id": item_id,
                                "semantic_result": {
                                    "task_labels": {
                                        task_id: ["test-fixture-only"]
                                        for task_id in TASK_IDS
                                    },
                                    "raw_response": {"fixture": "synthetic-test-only"},
                                },
                            },
                        ),
                    }
                    for item_id in test_ids
                ],
            }
        )
    raw_output_ref = write_test_evidence(
        root,
        "raw-output-manifest",
        {"schema_version": 1, "runs": run_rows},
    )

    return {
        "schema_version": 2,
        "evaluation_id": TEST_EVALUATION_ID,
        "acceptance_policy_id": ACCEPTANCE_POLICY_ID,
        "ci_metadata": {
            "method": CI_METHOD,
            "unit": "source_work",
            "seed": 17,
            "replicates": 1000,
            "scorer_sha256": CI_SCORER_SHA256,
        },
        "analyzer_binding": {field: binding[field] for field in BINDING_KEYS},
        "held_out_corpus": {
            "corpus_manifest": write_test_evidence(
                root, "corpus-manifest", {"fixture": "test-only synthetic corpus metadata"}
            ),
            "held_out_manifest": held_out_ref,
            "split_manifest": split_ref,
            "source_work_ids": source_work_ids_ref,
            "annotation_manifest": annotation_ref,
            "adjudicated_labels": adjudication_ref,
            "source_work_count": len(test_items),
            "source_edition_count": len(test_items),
            "sample_count": len(test_items),
            "languages": ["hebrew", "aramaic"],
            "split_dimensions": ["source_work", "author", "historical_period"],
            "used_for_model_prompt_or_threshold_selection": False,
        },
        "run_profile": {
            "output_protocol_version": 3,
            "decoder_settings": write_test_evidence(
                root, "decoder-settings", {"fixture": "test-only"}
            ),
            "raw_output_manifest": raw_output_ref,
            "hardware_profile": write_test_evidence(
                root, "hardware-profile", {"fixture": "test-only"}
            ),
            "repeated_run_count": 2,
            "compared_item_count": len(test_items),
            "stable_item_count": len(test_items),
        },
        "task_results": [
            {
                "task_id": task_id,
                "sample_count": len(test_items) * 2,
                "true_positive": len(test_items) * 2,
                "false_positive": 0,
                "false_negative": 0,
                "exact_match_count": len(test_items) * 2,
                "precision_ci95": [1.0, 1.0],
                "recall_ci95": [1.0, 1.0],
                "exact_match_ci95": [1.0, 1.0],
                "acceptance_thresholds": dict(TASK_ACCEPTANCE_THRESHOLDS[task_id]),
                "error_analysis": {
                    "total_errors": 0,
                    "false_supported": 0,
                    "false_contradiction": 0,
                    "false_gap": 0,
                    "misattributed_source": 0,
                    "missing_material_claim": 0,
                    "wrong_source_span": 0,
                    "summary": "Synthetic gate fixture only; not an analyzer evaluation.",
                    "report": write_test_evidence(
                        root,
                        f"error-report-{task_id}",
                        {"schema_version": 1, "task_id": task_id, "items": []},
                    ),
                },
            }
            for task_id in TASK_IDS
        ],
        "review": {
            "decision": "approved",
            "date": TEST_DATE,
            "rationale": "Temporary synthetic record only; it is not a production analyzer evaluation or approval.",
            "reviewers": [
                {
                    "name": "Synthetic source-language fixture reviewer",
                    "role": "source_language_reader",
                    "qualification": "Test fixture only; no linguistic review occurred.",
                    "date": TEST_DATE,
                    "decision": "approved",
                },
                {
                    "name": "Synthetic formal-methods fixture reviewer",
                    "role": "formal_methods_reviewer",
                    "qualification": "Test fixture only; no analyzer evaluation occurred.",
                    "date": TEST_DATE,
                    "decision": "approved",
                },
            ],
        },
    }


def prepare_test_approval(root: Path, package: Path) -> tuple[dict, Path, Path]:
    """Bind a temporary, explicitly synthetic analyzer approval to a test ZIP."""

    with zipfile.ZipFile(package) as archive:
        files = {
            name: archive.read(name)
            for name in archive.namelist()
            if not name.endswith("/")
        }
    audit = json.loads(files["audit.json"].decode("utf-8"))
    analysis = audit["source_analysis"]
    coverage = audit["coverage"]
    inventory_source_ids = coverage.get("inventory_source_ids")
    if not isinstance(inventory_source_ids, list) or not inventory_source_ids:
        raise RuntimeError("synthetic audit coverage has no source IDs for the Site gate fixture")
    default_source_id = inventory_source_ids[0]
    sources_by_id = {source["id"]: source for source in audit["sources"]}
    queue_source_id_by_citation_id: dict[str, str] = {}
    for index, citation_id in enumerate(inventory_source_ids):
        citation = sources_by_id.get(citation_id)
        if citation is None:
            raise RuntimeError(f"synthetic audit inventory references unknown citation {citation_id!r}")
        queue_source_id = str(TEST_QUEUE_SOURCE_ID_START + index)
        citation["queue_source_id"] = queue_source_id
        citation["url"] = test_source_url(citation["url"], queue_source_id)
        queue_source_id_by_citation_id[citation_id] = queue_source_id
    coverage["queue_ref"] = {
        "inventory_id": coverage["work_id"],
        "unit_id": coverage["current_unit_id"],
    }
    for unit in coverage.get("units", []):
        if not isinstance(unit, dict):
            raise RuntimeError("synthetic audit coverage contains an invalid unit")
        citation_id = unit.get("source_id")
        if citation_id not in queue_source_id_by_citation_id:
            citation_id = next(
                (
                    candidate_id
                    for candidate_id, candidate_source in sources_by_id.items()
                    if candidate_source.get("queue_source_id") == unit.get("source_id")
                    and candidate_id in queue_source_id_by_citation_id
                ),
                default_source_id,
            )
        unit["source_id"] = queue_source_id_by_citation_id[citation_id]
        source = sources_by_id.get(citation_id)
        if source is None:
            raise RuntimeError(f"synthetic audit coverage references unknown source {citation_id!r}")
        source["contributors"] = [
            {
                "name": audit["author"],
                "role": "author",
                "entity_kind": "institution",
                "evidence_url": source["url"],
                "byline_evidence": "TEST FIXTURE ONLY: simulates a checked byline state; this is not a real author attribution.",
                "state": "publisher_page_checked",
            }
        ]
        unit["boundary"] = test_boundary(source["url"])
        if unit.get("parent_id") is None:
            unit.pop("parent_id", None)
    claim_documents = [
        json.loads(content.decode("utf-8"))
        for name, content in sorted(files.items())
        if name.startswith("claims/") and name.endswith(".json")
    ]
    analysis["input_sha256"], analysis["output_sha256"] = build_feeds.source_analysis_digests(
        audit, claim_documents
    )
    analysis["approval_id"] = TEST_APPROVAL_ID
    binding = {field: analysis[field] for field in BINDING_KEYS}
    evaluation_record = build_test_evaluation_record(root, binding)
    evaluation_path = root / "evaluations" / "test-only" / "evaluation-record.json"
    evaluation_path.parent.mkdir(parents=True, exist_ok=True)
    evaluation_bytes = (
        json.dumps(evaluation_record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")
    evaluation_path.write_bytes(evaluation_bytes)
    evaluation_sha256 = hashlib.sha256(evaluation_bytes).hexdigest()
    analysis["evaluation_record_sha256"] = evaluation_sha256
    files["audit.json"] = (
        json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    integrity = json.loads(files["integrity.json"].decode("utf-8"))
    integrity["files"] = {
        name: hashlib.sha256(content).hexdigest()
        for name, content in files.items()
        if name != "integrity.json"
    }
    files["integrity.json"] = (
        json.dumps(integrity, ensure_ascii=False, sort_keys=True) + "\n"
    ).encode("utf-8")
    test_package = root / "library-gap-test-only-approved.zip"
    with zipfile.ZipFile(test_package, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            archive.writestr(name, content)

    registry_path = root / "approved-analyzers-test-only.json"
    registry_entry = {
        "approval_id": analysis["approval_id"],
        **{
            field: analysis[field]
            for field in (
                "engine_id",
                "engine_version",
                "adapter_sha256",
                "model_id",
                "model_sha256",
                "prompt_sha256",
                "runtime_toolchain_sha256",
            )
        },
        "evaluation_record": {
            "path": evaluation_path.relative_to(root).as_posix(),
            "sha256": evaluation_sha256,
        },
    }
    registry_path.write_text(
        json.dumps(
            {"schema_version": 1, "approved_analyzers": [registry_entry]},
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    build_feeds.require_approved_analyzer(
        analysis,
        audit_id=audit["id"],
        registry_path=registry_path,
        repo_root=root,
    )
    return audit, test_package, registry_path


def make_item(audit: dict, lang: str, package: Path) -> dict:
    findings = []
    for finding in audit["findings"]:
        record = {key: value for key, value in finding.items() if key not in {"summary"}}
        record["summary"] = finding["summary"]
        findings.append(record)
    coverage = dict(audit["coverage"])
    coverage["queue_ref"] = {
        "inventory_id": coverage["work_id"],
        "unit_id": coverage["current_unit_id"],
    }
    return {
        "id": audit["id"],
        "published_at": audit["published_at"],
        "title": audit["title"][lang],
        "author": audit["author"],
        "work": audit["work"],
        "material_claim_inventory_complete": audit["material_claim_inventory_complete"],
        "coverage": coverage,
        "source_analysis": audit["source_analysis"],
        "topics": audit["topics"],
        "summary": audit["summary"][lang],
        "source_notice": audit["source_notice"],
        "findings": findings,
        "sources": audit["sources"],
        "package": {
            "url": "packages/library-gap.zip",
            "sha256": digest(package),
            "size_bytes": package.stat().st_size,
        },
    }


def make_dist(root: Path, audit: dict, package: Path) -> Path:
    dist = root / "dist"
    packages = dist / "packages"
    packages.mkdir(parents=True, exist_ok=True)
    copied_package = packages / "library-gap.zip"
    copied_package.write_bytes(package.read_bytes())
    for lang in ("en", "he"):
        dataset = {
            "schema_version": 2,
            "generated_at": audit["published_at"],
            "items": [make_item(audit, lang, copied_package)],
        }
        (dist / f"audits-{lang}.json").write_text(
            json.dumps(dataset, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    coverage = audit["coverage"]
    source_by_id = {source["id"]: source for source in audit["sources"]}
    source_by_queue_source_id = {
        source["queue_source_id"]: source
        for source in audit["sources"]
        if source.get("queue_source_id") is not None
    }
    inventory_source_id = coverage["inventory_source_ids"][0]
    source = source_by_id[inventory_source_id]
    source_url = source["url"]
    queue_units = []
    for unit in coverage["units"]:
        unit_source = source_by_queue_source_id[unit["source_id"]]
        boundary = unit.get("boundary") or test_boundary(unit_source["url"])
        queue_unit = {
            "id": unit["id"],
            "source_id": unit["source_id"],
            "kind": unit["kind"],
            "title": unit["title"],
            "contributors": unit_source["contributors"],
            "boundary": boundary,
            "source_url": unit_source["url"],
            "status": unit["status"],
            "reason": {
                "en": "Temporary fictional unit used only to exercise the Site gate.",
                "he": "יחידה בדיונית וזמנית המשמשת רק לבדיקת שער האתר.",
            },
        }
        if unit.get("parent_id") is not None:
            queue_unit["parent_id"] = unit["parent_id"]
        if unit["status"] == "audited":
            queue_unit["audit_id"] = audit["id"]
        queue_units.append(queue_unit)
    (dist / "review-queue.json").write_text(
        json.dumps(
            {
                "schema_version": 2,
                "issues": [
                    {
                        "id": coverage["queue_ref"]["inventory_id"],
                        "title": coverage["work_title"],
                        "publisher": {
                            "en": "Synthetic gate fixture",
                            "he": "דוגמה מדומה לשער",
                        },
                        "issue_date_label": {
                            "en": "Synthetic test date",
                            "he": "תאריך בדיקה מדומה",
                        },
                        "gregorian_publication_date": audit["published_at"].split("T", 1)[0],
                        "contents_url": source_url,
                        "inventory_basis": {
                            "en": "Single synthetic unit created only for this formal-gate test.",
                            "he": "יחידה מדומה יחידה שנוצרה רק לבדיקת השער הפורמלי.",
                        },
                        "inventory_complete": coverage["inventory_complete"],
                        "queue_notice": {
                            "en": "Temporary synthetic test data; not a real audit or publisher record.",
                            "he": "נתוני בדיקה מדומים וזמניים; לא ביקורת אמיתית או רשומת מו״ל.",
                        },
                        "units": queue_units,
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return dist


def tamper_with_file(source: Path, destination: Path, suffix: str, replacement: bytes) -> None:
    with zipfile.ZipFile(source) as archive:
        files = {name: archive.read(name) for name in archive.namelist() if not name.endswith("/")}
    target = next(name for name in files if name.endswith(suffix))
    files[target] = replacement
    integrity = json.loads(files["integrity.json"])
    integrity["files"] = {
        name: hashlib.sha256(content).hexdigest()
        for name, content in files.items()
        if name != "integrity.json"
    }
    files["integrity.json"] = (json.dumps(integrity, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="valid synthetic ZIP created by halacha-verifier package")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="hsa-formal-gate-") as temp:
        root = Path(temp)
        audit, test_package, registry_path = prepare_test_approval(root, args.package)
        dist = make_dist(root / "valid", audit, test_package)
        en_feed, he_feed = build_feeds.build(
            dist,
            BASE,
            analyzer_registry_path=registry_path,
            analyzer_repo_root=root,
        )
        if b"cvc5" not in en_feed or b"cvc5" not in he_feed:
            raise RuntimeError("valid synthetic package did not produce checked bilingual feeds")

        cases = [
            (".lean", b"this is deliberately invalid Lean syntax\n", "Lean"),
            (".mm0", b"tampered MM0 specification\n", "MM0"),
        ]
        for index, (suffix, replacement, label) in enumerate(cases):
            bad_package = root / f"tampered-{index}.zip"
            try:
                tamper_with_file(test_package, bad_package, suffix, replacement)
            except StopIteration as error:
                raise RuntimeError(f"valid package did not contain the expected {label} attachment") from error
            bad_dist = make_dist(root / f"invalid-{index}", audit, bad_package)
            try:
                build_feeds.build(
                    bad_dist,
                    BASE,
                    analyzer_registry_path=registry_path,
                    analyzer_repo_root=root,
                )
            except ValueError as error:
                if "formal proof checker rejected the package" not in str(error):
                    raise
            else:
                raise RuntimeError(f"the Site feed gate accepted a tampered {label} attachment")
        print("PASS: the real checker accepted the valid package and blocked tampered Lean and MM0 attachments")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
