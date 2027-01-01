import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from test_review_bundle import make_valid_review_fixture
from scripts.human_evidence_signatures import canonical_payload_bytes
from scripts.semantic_analyzer_registry import (
    ACCEPTANCE_POLICY_ID,
    CI_METHOD,
    CI_SCORER_SHA256,
    TASK_ACCEPTANCE_THRESHOLDS,
)

MODULE_PATH = Path(__file__).resolve().parents[1] / "build_feeds.py"
SPEC = importlib.util.spec_from_file_location("build_feeds", MODULE_PATH)
build_feeds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_feeds)
real_run_formal_verifier = build_feeds.run_formal_verifier
REPO = Path(__file__).resolve().parents[3]
SITE_DIST = Path(__file__).resolve().parents[1] / "dist"
GATE_SPEC = importlib.util.spec_from_file_location(
    "check_site_formal_gate", REPO / "scripts" / "check_site_formal_gate.py"
)
formal_gate = importlib.util.module_from_spec(GATE_SPEC)
GATE_SPEC.loader.exec_module(formal_gate)

BASE = "https://human-slop-audit.example.site"
SOURCE_NOTICE = build_feeds.SOURCE_NOTICE
CLAIM_ID = "toy-if-a-then-b"
FIRST_ISSUE = {
    "id": "gap-link",
    "summary": {
        "en": "This step adds a premise that the previous link did not establish.",
        "he": "בשלב זה מתווספת הנחה שהחוליה הקודמת לא ביססה.",
    },
}
FIXTURE_APPROVAL_ID = "test-fixture-only-v1"
FIXTURE_ANALYZER_BINDING = {
    "engine_id": "synthetic-fixture",
    "engine_version": "1",
    "adapter_sha256": "a" * 64,
    "model_id": "synthetic-fixture-no-model",
    "model_sha256": "b" * 64,
    "prompt_sha256": "c" * 64,
    "runtime_toolchain_sha256": "f" * 64,
}
EVALUATION_TASK_IDS = (
    "source_span_locator",
    "attribution_historical_layer",
    "premise_role",
    "proposition_formalization",
    "atom_meaning",
    "material_claim_coverage",
    "first_issue_classification",
)
_EVALUATION_TEMP = None
FIXTURE_EVALUATION_BYTES = b""
FIXTURE_EVALUATION_SHA256 = ""
FIXTURE_TRUST_BUNDLE_PATH = None
FIXTURE_TRUST_BUNDLE_SHA256 = ""

SOURCE_ROLE = "source_language_reader"
FORMAL_ROLE = "formal_methods_reviewer"
# Deterministic TEST-ONLY Ed25519 keys. Never use these fixtures as approvals.
_TEST_SIGNER_SEEDS = {
    "annotator-one": (13, SOURCE_ROLE),
    "annotator-two": (39, FORMAL_ROLE),
    "fixture-adjudicator": (87, SOURCE_ROLE),
    "fixture-source-reviewer": (131, SOURCE_ROLE),
    "fixture-formal-reviewer": (193, FORMAL_ROLE),
}
_TEST_PRIVATE_KEYS = {
    principal_id: Ed25519PrivateKey.from_private_bytes(
        bytes((seed + offset) % 256 for offset in range(32))
    )
    for principal_id, (seed, _) in _TEST_SIGNER_SEEDS.items()
}


def _test_public_key_base64(principal_id):
    raw_key = _TEST_PRIVATE_KEYS[principal_id].public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(raw_key).decode("ascii")


def _test_trust_bundle():
    return {
        "schema_version": 1,
        "keys": [
            {
                "key_id": f"test-only-{principal_id}",
                "principal_id": principal_id,
                "public_key_base64": _test_public_key_base64(principal_id),
                "roles": [role],
                "status": "active",
            }
            for principal_id, (_, role) in _TEST_SIGNER_SEEDS.items()
        ],
    }


def _sign_test_document(document, principal_id):
    signed = dict(document)
    signed.pop("signature", None)
    signature = _TEST_PRIVATE_KEYS[principal_id].sign(canonical_payload_bytes(signed))
    signed["signature"] = {
        "algorithm": "Ed25519",
        "key_id": f"test-only-{principal_id}",
        "value_base64": base64.b64encode(signature).decode("ascii"),
    }
    return signed


def _evaluation_evidence(directory, name, document=None):
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if document is None:
        document = {"schema_version": 1, "test_fixture_only": True, "evidence": name}
    content = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    path.write_bytes(content)
    return {
        "path": path.relative_to(REPO).as_posix(),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def _fixture_evaluation_record(directory):
    test_items = ["he-test-item", "aramaic-test-item"]
    test_work_ids = ["he-test-work", "aramaic-test-work"]
    test_edition_ids = ["he-test-edition", "aramaic-test-edition"]
    edition_by_item = dict(zip(test_items, test_edition_ids))
    split_items = [
        {
            "item_id": "train-item",
            "source_work_id": "train-work",
            "source_edition_id": "train-edition",
            "author_id": "train-author",
            "historical_period_id": "train-period",
            "language": "english",
            "partition": "train",
        },
        {
            "item_id": "validation-item",
            "source_work_id": "validation-work",
            "source_edition_id": "validation-edition",
            "author_id": "validation-author",
            "historical_period_id": "validation-period",
            "language": "english",
            "partition": "validation",
        },
        {
            "item_id": test_items[0],
            "source_work_id": test_work_ids[0],
            "source_edition_id": test_edition_ids[0],
            "author_id": "he-test-author",
            "historical_period_id": "he-test-period",
            "language": "hebrew",
            "partition": "test",
        },
        {
            "item_id": test_items[1],
            "source_work_id": test_work_ids[1],
            "source_edition_id": test_edition_ids[1],
            "author_id": "aramaic-test-author",
            "historical_period_id": "aramaic-test-period",
            "language": "aramaic",
            "partition": "test",
        },
    ]
    task_labels = {task_id: ["fixture-label"] for task_id in EVALUATION_TASK_IDS}
    annotation_rows = []
    adjudication_rows = []
    runs = [{"run_id": "run-one", "items": []}, {"run_id": "run-two", "items": []}]
    for item_id in test_items:
        annotations = []
        for annotator_id, role in (
            ("annotator-one", SOURCE_ROLE),
            ("annotator-two", FORMAL_ROLE),
        ):
            annotation_document = _sign_test_document(
                {
                    "schema_version": 3,
                    "item_id": item_id,
                    "source_edition_id": edition_by_item[item_id],
                    "annotator_id": annotator_id,
                    "actor_type": "human",
                    "role": role,
                    "qualification": f"Synthetic fixture {role} qualification",
                    "qualification_attestation": "self_attested",
                    "model_evidence_exposure": "none",
                    "task_labels": task_labels,
                },
                annotator_id,
            )
            evidence = _evaluation_evidence(
                directory,
                f"annotations/{item_id}/{annotator_id}.json",
                annotation_document,
            )
            annotations.append({"annotator_id": annotator_id, "evidence": evidence})
        annotation_rows.append({"item_id": item_id, "annotations": annotations})
        adjudication_document = _sign_test_document(
            {
                "schema_version": 3,
                "item_id": item_id,
                "source_edition_id": edition_by_item[item_id],
                "adjudicator_id": "fixture-adjudicator",
                "actor_type": "human",
                "role": SOURCE_ROLE,
                "qualification": "Synthetic fixture adjudicator qualification",
                "qualification_attestation": "self_attested",
                "independence_attestation": "self_attested",
                "independent_of": ["annotator-one", "annotator-two"],
                "model_evidence_exposure": "none",
                "task_labels": task_labels,
            },
            "fixture-adjudicator",
        )
        outcome = _evaluation_evidence(
            directory,
            f"adjudications/{item_id}.json",
            adjudication_document,
        )
        adjudication_rows.append({"item_id": item_id, "outcome": outcome})
        for run in runs:
            output = _evaluation_evidence(
                directory,
                f"runs/{run['run_id']}/{item_id}.json",
                {
                    "schema_version": 1,
                    "run_id": run["run_id"],
                    "item_id": item_id,
                    "semantic_result": {
                        "task_labels": task_labels,
                        "raw_response": {"fixture_only": True},
                    },
                },
            )
            run["items"].append({"item_id": item_id, "output": output})
    record = {
        "schema_version": 2,
        "evaluation_id": "test-fixture-only-v1",
        "acceptance_policy_id": ACCEPTANCE_POLICY_ID,
        "ci_metadata": {
            "method": CI_METHOD,
            "unit": "source_work",
            "seed": 1,
            "replicates": 1000,
            "scorer_sha256": CI_SCORER_SHA256,
        },
        "analyzer_binding": dict(FIXTURE_ANALYZER_BINDING),
        "held_out_corpus": {
            "corpus_manifest": _evaluation_evidence(directory, "corpus-manifest.json"),
            "held_out_manifest": _evaluation_evidence(
                directory,
                "held-out-manifest.json",
                {"schema_version": 1, "item_ids": test_items},
            ),
            "split_manifest": _evaluation_evidence(
                directory,
                "split-manifest.json",
                {"schema_version": 1, "items": split_items},
            ),
            "source_work_ids": _evaluation_evidence(
                directory,
                "source-work-ids.json",
                {"schema_version": 1, "ids": test_work_ids},
            ),
            "annotation_manifest": _evaluation_evidence(
                directory,
                "annotation-manifest.json",
                {"schema_version": 3, "items": annotation_rows},
            ),
            "adjudicated_labels": _evaluation_evidence(
                directory,
                "adjudicated-labels.json",
                {"schema_version": 3, "items": adjudication_rows},
            ),
            "source_work_count": 2,
            "source_edition_count": 2,
            "sample_count": 2,
            "languages": ["hebrew", "aramaic"],
            "split_dimensions": ["source_work", "author", "historical_period"],
            "used_for_model_prompt_or_threshold_selection": False,
        },
        "run_profile": {
            "output_protocol_version": 3,
            "decoder_settings": _evaluation_evidence(directory, "decoder-settings.json"),
            "raw_output_manifest": _evaluation_evidence(
                directory, "raw-output-manifest.json", {"schema_version": 1, "runs": runs}
            ),
            "hardware_profile": _evaluation_evidence(directory, "hardware-profile.json"),
            "repeated_run_count": 2,
            "source_work_cluster_sizes": [2, 2],
            "compared_item_count": 2,
            "stable_item_count": 2,
        },
        "task_results": [
            {
                "task_id": task_id,
                "sample_count": 4,
                "true_positive": 4,
                "false_positive": 0,
                "false_negative": 0,
                "exact_match_count": 4,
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
                    "summary": "TEST FIXTURE ONLY; no evaluation or analyzer run occurred.",
                    "report": _evaluation_evidence(
                        directory,
                        f"reports/{task_id}.json",
                        {"schema_version": 1, "task_id": task_id, "items": []},
                    ),
                },
            }
            for task_id in EVALUATION_TASK_IDS
        ],
        "review": {
            "decision": "approved",
            "date": "2026-12-22",
            "rationale": "TEST FIXTURE ONLY; this synthetic record exists to exercise feed validation, not to claim an analyzer evaluation.",
            "reviewers": [],
        },
    }
    review_subject = {key: value for key, value in record.items() if key != "review"}
    subject_digest = hashlib.sha256(canonical_payload_bytes(review_subject)).hexdigest()
    record["review"]["reviewers"] = [
        _sign_test_document(
            {
                "schema_version": 3,
                "reviewer_id": reviewer_id,
                "actor_type": "human",
                "role": role,
                "qualification": f"TEST FIXTURE ONLY; synthetic {role} qualification.",
                "qualification_attestation": "self_attested",
                "model_evidence_exposure": "none",
                "date": "2026-12-22",
                "decision": "approved",
                "evaluation_subject_sha256": subject_digest,
                "rationale": record["review"]["rationale"],
            },
            reviewer_id,
        )
        for reviewer_id, role in (
            ("fixture-source-reviewer", SOURCE_ROLE),
            ("fixture-formal-reviewer", FORMAL_ROLE),
        )
    ]
    return record


def setUpModule():
    global _EVALUATION_TEMP, FIXTURE_EVALUATION_BYTES, FIXTURE_EVALUATION_SHA256
    global FIXTURE_TRUST_BUNDLE_PATH, FIXTURE_TRUST_BUNDLE_SHA256
    evaluations_root = REPO / "evaluations"
    evaluations_root.mkdir(parents=True, exist_ok=True)
    _EVALUATION_TEMP = tempfile.TemporaryDirectory(
        prefix="hsa-feed-evaluation-fixture-", dir=evaluations_root
    )
    record = _fixture_evaluation_record(Path(_EVALUATION_TEMP.name))
    FIXTURE_EVALUATION_BYTES = json.dumps(
        record, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    FIXTURE_EVALUATION_SHA256 = hashlib.sha256(FIXTURE_EVALUATION_BYTES).hexdigest()
    FIXTURE_TRUST_BUNDLE_PATH = Path(_EVALUATION_TEMP.name) / "human-evidence-trust.json"
    trust_bytes = json.dumps(
        _test_trust_bundle(), sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    FIXTURE_TRUST_BUNDLE_PATH.write_bytes(trust_bytes)
    FIXTURE_TRUST_BUNDLE_SHA256 = hashlib.sha256(trust_bytes).hexdigest()


def tearDownModule():
    if _EVALUATION_TEMP is not None:
        _EVALUATION_TEMP.cleanup()


_REAL_LOAD_APPROVED_ANALYZERS = build_feeds.load_approved_analyzers
_REAL_REQUIRE_APPROVED_ANALYZER = build_feeds.require_approved_analyzer


def _load_approved_analyzers_with_test_trust(*args, **kwargs):
    kwargs["trust_bundle_path"] = FIXTURE_TRUST_BUNDLE_PATH
    kwargs["trust_bundle_sha256"] = FIXTURE_TRUST_BUNDLE_SHA256
    return _REAL_LOAD_APPROVED_ANALYZERS(*args, **kwargs)


def _require_approved_analyzer_with_test_trust(*args, **kwargs):
    kwargs["trust_bundle_path"] = FIXTURE_TRUST_BUNDLE_PATH
    kwargs["trust_bundle_sha256"] = FIXTURE_TRUST_BUNDLE_SHA256
    return _REAL_REQUIRE_APPROVED_ANALYZER(*args, **kwargs)


def audited_item(lang, package, *, status="supported", first_issue=None):
    finding = {
        "id": CLAIM_ID,
        "status": status,
        "claim_type": "interpretive",
        "summary": {"en": "The test conclusion follows from its stated premises.", "he": "מסקנת הבדיקה נובעת מהנחות היסוד הרשומות."},
    }
    if first_issue:
        finding["first_issue_link_id"] = first_issue["id"]
        finding["first_issue_summary"] = first_issue["summary"]
    return {
        "id": "fixture-only-logic",
        "published_at": "2026-12-21T12:00:00Z",
        "title": {"en": "Fixture only: conditional rule", "he": "נתוני בדיקה בלבד: כלל מותנה"}[lang],
        "author": "Fixture data",
        "work": "Non-halakhic test fixture",
        "material_claim_inventory_complete": True,
        "coverage": {
            "work_id": "fixture-book",
            "work_title": {"en": "Fixture book", "he": "ספר בדיקה"},
            "inventory_complete": True,
            "inventory_source_ids": ["fixture-citation"],
            "current_unit_id": "chapter-two",
            "queue_ref": {"inventory_id": "fixture-book", "unit_id": "chapter-two"},
            "units": [
                {"id": "chapter-one", "kind": "whole_work", "title": {"en": "Fixture book", "he": "ספר בדיקה"}, "status": "queued", "source_id": "fixture-publisher-id", "boundary": {"kind": "whole_document", "description": {"en": "Synthetic complete unit boundary.", "he": "גבול יחידה שלמה סינתטי."}, "evidence_url": "https://example.invalid/contents?id=1", "state": "publisher_page_checked"}},
                {"id": "chapter-two", "kind": "self_contained_chapter", "title": {"en": "Chapter two", "he": "פרק שני"}, "status": "audited", "source_id": "fixture-publisher-id", "parent_id": "chapter-one", "boundary": {"kind": "section_heading", "description": {"en": "Synthetic complete unit boundary.", "he": "גבול יחידה שלמה סינתטי."}, "evidence_url": "https://example.invalid/contents?id=2", "state": "publisher_page_checked"}},
                {"id": "chapter-three", "kind": "self_contained_chapter", "title": {"en": "Chapter three", "he": "פרק שלישי"}, "status": "in_review", "source_id": "fixture-publisher-id", "parent_id": "chapter-one", "boundary": {"kind": "section_heading", "description": {"en": "Synthetic complete unit boundary.", "he": "גבול יחידה שלמה סינתטי."}, "evidence_url": "https://example.invalid/contents?id=3", "state": "publisher_page_checked"}},
            ],
        },
        "source_analysis": {
            "approval_id": FIXTURE_APPROVAL_ID,
            **FIXTURE_ANALYZER_BINDING,
            "evaluation_record_sha256": FIXTURE_EVALUATION_SHA256,
            "input_sha256": "d" * 64,
            "output_sha256": "e" * 64,
            "deterministic_decode": True,
            "temperature_milli": 0,
            "seed": 0,
            "completed_at": "2026-12-21T11:44:00Z",
        },
        "topics": ["test-only"],
        "summary": {"en": "Synthetic input for feed tests only.", "he": "קלט סינתטי לבדיקת עדכונים בלבד."}[lang],
        "source_notice": SOURCE_NOTICE,
        "findings": [finding],
        "sources": [{"id": "fixture-citation", "title": "Fixture citation", "url": "https://example.invalid/fixture?id=fixture-publisher-id", "queue_source_id": "fixture-publisher-id", "contributors": [
            {"name": "Fixture data", "role": "author", "entity_kind": "human", "evidence_url": "https://example.invalid/byline?id=fixture-publisher-id", "byline_evidence": "Synthetic publisher byline in the fixture.", "state": "publisher_page_checked"},
            {"name": "Fixture corpus provider", "role": "source_text_provider", "entity_kind": "institution", "evidence_url": "https://example.invalid/provider?id=fixture-publisher-id", "byline_evidence": "Synthetic fixture provider for the source text.", "state": "publisher_page_checked"},
        ]}],
        "package": package,
    }


def claim_document(finding, *, issue_link_id=None):
    status = finding["status"]
    first_issue_id = issue_link_id or (finding.get("first_issue_link_id") if status in build_feeds.ISSUE_STATUSES else None)
    claim_node_id = f"claim-{finding['id']}"
    step_reason = (
        finding["first_issue_summary"] if first_issue_id
        else {"en": "The listed premise supports this link.", "he": "ההנחה הרשומה תומכת בחוליה זו."}
    )
    if status in build_feeds.ISSUE_STATUSES:
        chain = [
            {"id": "source-link", "from": ["source-node"], "to": "step-node", "kind": "supports", "status": "supported", "reason": {"en": "The source statement is entered as a premise.", "he": "האמירה במקור נרשמת כהנחה."}},
            {"id": first_issue_id, "from": ["step-node"], "to": claim_node_id, "kind": "adds_premise", "status": status, "reason": step_reason},
        ]
    else:
        chain = [{"id": "final-link", "from": ["source-node"], "to": claim_node_id, "kind": "supports", "status": status, "reason": step_reason}]
    premises = [
        {"id": "source-node", "statement": {"en": "A listed fixture premise.", "he": "הנחת בדיקה רשומה."}, "formula": {"op": "truth"}, "source_ids": ["fixture-citation"], "source_mappings": [{"source_id": "fixture-citation", "locator": "fixture paragraph 1", "language": "english", "quoted_text": "A listed fixture premise.", "quoted_text_sha256": hashlib.sha256(b"A listed fixture premise.").hexdigest(), "assessment": "supported", "rationale": {"en": "The excerpt states the fixture premise.", "he": "הקטע מציין את הנחת הבדיקה."}, "uncertainty": []}], "role": "explicit_source_statement", "layer": "auditor_assumption"},
        {"id": "step-node", "statement": {"en": "A derived fixture step.", "he": "שלב בדיקה נגזר."}, "formula": {"op": "truth"}, "source_ids": ["fixture-citation"], "source_mappings": [{"source_id": "fixture-citation", "locator": "fixture paragraph 2", "language": "english", "quoted_text": "A derived fixture step.", "quoted_text_sha256": hashlib.sha256(b"A derived fixture step.").hexdigest(), "assessment": "supported", "rationale": {"en": "The excerpt states the derived fixture step.", "he": "הקטע מציין את שלב הבדיקה הנגזר."}, "uncertainty": []}], "role": "inference", "layer": "auditor_assumption"},
    ]
    return {
        "schema_version": 6,
        "id": claim_node_id,
        "finding_id": finding["id"],
        "proposition": {"en": "A synthetic test proposition.", "he": "טענה סינתטית לצורכי בדיקה."},
        "conclusion": {"op": "truth"},
        "proposition_formalization": {
            "assessment": "supported",
            "rationale": {"en": "The proposition is represented by the truth formula in this fixture.", "he": "הטענה מיוצגת באמצעות נוסחת אמת בנתוני הבדיקה."},
            "uncertainty": [],
        },
        "atom_formalizations": [],
        "premises": premises,
        "argument_chain": chain,
        "lean_check": {"solution_source": f"claims/{finding['id']}.lean"},
    }


def dataset(items=None):
    return {"schema_version": 2, "generated_at": "2026-12-21T18:44:00Z", "items": items or []}


def prepare_dist(root, en, he, *, claim_files=None, archive_extra=None, omit_integrity=False):
    dist = root / "dist"
    packages = dist / "packages"
    packages.mkdir(parents=True)
    claims = dist / "claims"
    claims.mkdir()
    archive = packages / "fixture-only-logic.zip"
    files = {"README.md": b"Synthetic package for contract tests only.\n"}
    package_audit = None
    package_claims = []
    if en["items"] and he["items"]:
            en_item = en["items"][0]
            he_item = he["items"][0]
            findings = []
            for en_finding, he_finding in zip(en_item["findings"], he_item["findings"], strict=True):
                finding = {key: value for key, value in en_finding.items() if key not in {"summary"}}
                finding["summary"] = {"en": en_finding["summary"]["en"], "he": he_finding["summary"]["he"]}
                if "first_issue_summary" in en_finding:
                    finding["first_issue_summary"] = {"en": en_finding["first_issue_summary"]["en"], "he": he_finding["first_issue_summary"]["he"]}
                findings.append(finding)
            package_audit = {
                "schema_version": build_feeds.AUDIT_SCHEMA_VERSION,
                "id": en_item["id"],
                "published_at": en_item["published_at"],
                "title": {"en": en_item["title"], "he": he_item["title"]},
                "author": en_item["author"],
                "work": en_item["work"],
                "material_claim_inventory_complete": en_item["material_claim_inventory_complete"],
                "coverage": en_item["coverage"],
                "source_analysis": dict(en_item["source_analysis"]),
                "topics": en_item["topics"],
                "summary": {"en": en_item["summary"], "he": he_item["summary"]},
                "findings": findings,
                "sources": en_item["sources"],
                "source_notice": en_item["source_notice"],
            }
    if claim_files is None:
        written_claims = set()
        for records in (en, he):
            for item in records["items"]:
                for finding in item["findings"]:
                    if finding["id"] in written_claims:
                        continue
                    written_claims.add(finding["id"])
                    claim = claim_document(finding)
                    package_claims.append(claim)
                    files[f"claims/{finding['id']}.json"] = json.dumps(claim, ensure_ascii=False).encode("utf-8")
                    files[f"claims/{finding['id']}.lean"] = b"theorem fixture : True := by trivial\n"
    else:
        files.update({name: content.encode("utf-8") if isinstance(content, str) else content for name, content in claim_files.items()})
        for name, content in claim_files.items():
            if name.startswith("claims/") and name.endswith(".json"):
                try:
                    package_claims.append(json.loads(content if isinstance(content, str) else content.decode("utf-8")))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    pass
    if package_audit is not None:
        if len(package_claims) == len(package_audit["findings"]):
            try:
                input_hash, output_hash = build_feeds.source_analysis_digests(package_audit, package_claims)
                package_audit["source_analysis"]["input_sha256"] = input_hash
                package_audit["source_analysis"]["output_sha256"] = output_hash
            except (KeyError, TypeError):
                pass
        for item in en["items"] + he["items"]:
            item["source_analysis"] = dict(package_audit["source_analysis"])
        files["audit.json"] = json.dumps(package_audit, ensure_ascii=False).encode("utf-8")
    files.update({name: content.encode("utf-8") if isinstance(content, str) else content for name, content in (archive_extra or {}).items()})
    integrity = {
        "schema_version": build_feeds.INTEGRITY_SCHEMA_VERSION,
        "algorithm": "sha256",
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
    }
    if not omit_integrity:
        files["integrity.json"] = json.dumps(integrity, sort_keys=True).encode("utf-8")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for name, content in files.items():
            package.writestr(name, content)
    package_record = {
        "url": "/packages/fixture-only-logic.zip",
        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "size_bytes": archive.stat().st_size,
    }
    for records, lang in ((en, "en"), (he, "he")):
        if records["items"]:
            records["items"][0]["package"] = dict(package_record)
            (dist / f"audits-{lang}.json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        else:
            (dist / f"audits-{lang}.json").write_text(json.dumps(records), encoding="utf-8")
    queue_issues = {}
    audit_by_unit = {}
    for item in en["items"]:
        reference = item["coverage"]["queue_ref"]
        audit_by_unit[(reference["inventory_id"], reference["unit_id"])] = item["id"]
    for item in en["items"]:
        coverage = item["coverage"]
        reference = coverage["queue_ref"]
        issue = queue_issues.setdefault(reference["inventory_id"], {
            "id": reference["inventory_id"],
            "title": {"en": "Fixture publication", "he": "פרסום בדיקה"},
            "publisher": {"en": "Fixture publisher", "he": "מו״ל בדיקה"},
            "issue_date_label": {"en": "Fixture date", "he": "תאריך בדיקה"},
            "gregorian_publication_date": None,
            "contents_url": "https://example.invalid/fixture-contents",
            "inventory_basis": {"en": "Synthetic test inventory.", "he": "מלאי בדיקה סינתטי."},
            "inventory_complete": True,
            "queue_notice": {"en": "Synthetic queue fixture.", "he": "תור בדיקה סינתטי."},
            "units": [],
        })
        for index, unit in enumerate(coverage["units"], start=1):
            queued = {
                "id": unit["id"],
                "source_id": unit["source_id"],
                "parent_id": unit.get("parent_id"),
                "kind": unit["kind"],
                "title": unit["title"],
                "contributors": json.loads(json.dumps(item["sources"][0]["contributors"])),
                "boundary": {
                    "kind": "whole_document" if unit["kind"] == "whole_work" else "section_heading",
                    "description": {"en": "Synthetic complete unit boundary.", "he": "גבול יחידה שלמה סינתטי."},
                    "evidence_url": f"https://example.invalid/contents?id={index}",
                    "state": "publisher_page_checked",
                },
                "source_url": f"https://example.invalid/fixture?id={unit['source_id']}",
                "status": unit["status"],
                "reason": {"en": "Synthetic test queue unit.", "he": "יחידת תור סינתטית לבדיקה."},
            }
            if queued["parent_id"] is None:
                del queued["parent_id"]
            if unit["status"] == "audited":
                queued["audit_id"] = audit_by_unit.get((reference["inventory_id"], unit["id"]))
            existing = next((candidate for candidate in issue["units"] if candidate["id"] == queued["id"]), None)
            if existing is None:
                issue["units"].append(queued)
            elif existing != queued:
                raise AssertionError("test work coverage produces inconsistent queue unit data")
    queue_data = {"schema_version": 2, "issues": list(queue_issues.values())}
    (dist / "review-queue.json").write_text(json.dumps(queue_data, ensure_ascii=False), encoding="utf-8")
    if en["items"]:
        item = en["items"][0]
        claims_by_finding = {
            claim.get("finding_id"): claim
            for claim in package_claims
            if isinstance(claim, dict) and isinstance(claim.get("finding_id"), str)
        }
        if set(claims_by_finding) == {finding["id"] for finding in item["findings"]}:
            try:
                issue_ids_by_finding = {
                    finding_id: [
                        link["id"]
                        for link in claim["argument_chain"]
                        if link["status"] in build_feeds.ISSUE_STATUSES
                    ]
                    for finding_id, claim in claims_by_finding.items()
                }
                fixture = make_valid_review_fixture(
                    audit_id=item["id"],
                    package_sha256=item["package"]["sha256"],
                    finding_ids=[finding["id"] for finding in item["findings"]],
                    issue_ids_by_finding=issue_ids_by_finding,
                )
            except (KeyError, TypeError, ValueError):
                fixture = None
            if fixture is not None:
                review_dir = dist / "reviews"
                review_dir.mkdir()
                registry_path = root / "trusted-reviewer-registry.json"
                registry_path.write_bytes(
                    json.dumps(
                        fixture["registry"],
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode("utf-8")
                )
                (review_dir / f"{item['id']}.json").write_text(
                    json.dumps(fixture["bundle"], ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8",
                )
                os.environ["HSA_REVIEWER_REGISTRY"] = str(registry_path)
                os.environ["HSA_REVIEWER_REGISTRY_SHA256"] = fixture[
                    "expected_registry_sha256"
                ]
    return dist


class FeedContractTests(unittest.TestCase):
    def setUp(self):
        original_review_registry = os.environ.get("HSA_REVIEWER_REGISTRY")
        original_review_registry_sha256 = os.environ.get("HSA_REVIEWER_REGISTRY_SHA256")

        def restore_review_registry_environment():
            if original_review_registry is None:
                os.environ.pop("HSA_REVIEWER_REGISTRY", None)
            else:
                os.environ["HSA_REVIEWER_REGISTRY"] = original_review_registry
            if original_review_registry_sha256 is None:
                os.environ.pop("HSA_REVIEWER_REGISTRY_SHA256", None)
            else:
                os.environ["HSA_REVIEWER_REGISTRY_SHA256"] = original_review_registry_sha256

        self.addCleanup(restore_review_registry_environment)
        local_tmp = REPO / "local" / "tmp"
        local_tmp.mkdir(parents=True, exist_ok=True)
        self.registry_temp = tempfile.TemporaryDirectory(
            prefix="hsa-test-analyzer-registry-", dir=local_tmp
        )
        self.addCleanup(self.registry_temp.cleanup)
        registry_root = Path(self.registry_temp.name)
        self.evaluation_record_path = Path(_EVALUATION_TEMP.name) / "evaluation-record.json"
        self.evaluation_record_path.write_bytes(FIXTURE_EVALUATION_BYTES)
        self.analyzer_registry_path = registry_root / "approved-analyzers.json"
        registry_entry = {
            "approval_id": FIXTURE_APPROVAL_ID,
            **FIXTURE_ANALYZER_BINDING,
            "evaluation_record": {
                "path": self.evaluation_record_path.relative_to(REPO).as_posix(),
                "sha256": FIXTURE_EVALUATION_SHA256,
            },
        }
        self.analyzer_registry_path.write_text(
            json.dumps(
                {"schema_version": 1, "approved_analyzers": [registry_entry]},
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        self.registry_patch = mock.patch.object(
            build_feeds, "ANALYZER_REGISTRY", self.analyzer_registry_path
        )
        self.registry_patch.start()
        self.addCleanup(self.registry_patch.stop)

        self.trust_loader_patch = mock.patch.object(
            build_feeds,
            "load_approved_analyzers",
            _load_approved_analyzers_with_test_trust,
        )
        self.trust_loader_patch.start()
        self.addCleanup(self.trust_loader_patch.stop)
        self.trust_requirement_patch = mock.patch.object(
            build_feeds,
            "require_approved_analyzer",
            _require_approved_analyzer_with_test_trust,
        )
        self.trust_requirement_patch.start()
        self.addCleanup(self.trust_requirement_patch.stop)

        self.formal_checker = mock.patch.object(
            build_feeds,
            "run_formal_verifier",
            side_effect=self.accept_synthetic_report,
        )
        self.formal_checker.start()
        self.addCleanup(self.formal_checker.stop)

    @staticmethod
    def accept_synthetic_report(
        archive_path,
        archive_sha256,
        item,
        claims,
        report_cache=None,
        expected_mm0_checks=0,
        expected_mm0_paths=None,
        require_verifier_provenance=False,
    ):
        links = sum(len(claim.get("argument_chain", [])) for claim in claims)
        mappings = sum(
            len(premise.get("source_mappings", []))
            for claim in claims
            for premise in claim.get("premises", [])
        )
        atom_formalizations = sum(
            len(claim.get("atom_formalizations", [])) for claim in claims
        )
        return {
            "schema_version": build_feeds.FORMAL_REPORT_SCHEMA_VERSION,
            "material_claim_inventory_complete": True,
            "audit_sha256": archive_sha256,
            "claims_checked": len(item["findings"]),
            "proposition_formalizations_checked": len(claims),
            "atom_formalizations_checked": atom_formalizations,
            "source_mappings_checked": mappings,
            "lean_checks": links,
            "solver_checks": links,
            "mm0_checks": expected_mm0_checks,
            "sandboxed": True,
            "tool_versions": {
                "lean": "test fixture",
                "lake": "test fixture",
                "cvc5": "test fixture",
                "cvc5_binary_sha256": build_feeds.CVC5_BINARY_SHA256,
                "bubblewrap": "test fixture",
                **(
                    {
                        "mm0_upstream_commit": "d2ba6e7d019bdd6134dd89b477becb7fc6e71e43",
                        "mm0_rs_binary_sha256": "a" * 64,
                        "mm0_c_binary_sha256": "b" * 64,
                        "mm0_provenance_sha256": "c" * 64,
                        "mm0_cargo_lock_sha256": "d" * 64,
                    }
                    if expected_mm0_checks
                    else {}
                ),
            },
            "findings": item["findings"],
        }

    def test_complete_unit_and_sibling_queue_are_visible_in_bilingual_feeds(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        with tempfile.TemporaryDirectory() as tmp:
            dist = prepare_dist(Path(tmp), dataset([en_item]), dataset([he_item]))
            english, hebrew = build_feeds.build(dist, BASE, require_verifier_provenance=False)
        en_description = ET.fromstring(english).find("./channel/item/description").text
        he_description = ET.fromstring(hebrew).find("./channel/item/description").text
        self.assertIn("Fixture book · Self-contained chapter: Chapter two", en_description)
        self.assertIn("Editor-supplied work map and unit statuses; inventory completeness is an editorial decision, and formal checks cover only claims submitted in this package: 1/3 units marked audited; 1 queued; 1 in review; 0 excluded", en_description)
        self.assertIn("Material-claim inventory: editor attested complete. The verifier checks submitted claims only and cannot prove that none were omitted.", en_description)
        self.assertIn("ספר בדיקה · פרק עצמאי: פרק שני", he_description)
        self.assertIn("מפת החיבור ומצבי היחידות נמסרו בידי העורך; שלמות המלאי היא החלטה עריכתית, והבדיקה הפורמלית חלה רק על הטענות שנכללו בחבילה: 1/3 יחידות סומנו כנבדקות; 1 בתור; 1 בבדיקה; 0 הוחרגו", he_description)

    def test_rss_counts_excluded_work_units(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        en_item["coverage"]["units"][2]["status"] = "excluded"
        he_item["coverage"]["units"][2]["status"] = "excluded"
        with tempfile.TemporaryDirectory() as tmp:
            dist = prepare_dist(Path(tmp), dataset([en_item]), dataset([he_item]))
            english, _ = build_feeds.build(dist, BASE, require_verifier_provenance=False)
        description = ET.fromstring(english).find("./channel/item/description").text
        self.assertIn("1/3 units marked audited; 1 queued; 0 in review; 1 excluded", description)

    def test_repeated_work_id_requires_one_shared_unit_map(self):
        first = audited_item("en", {})
        first["coverage"]["units"][0]["status"] = "audited"
        second = audited_item("en", {})
        second["id"] = "fixture-second-unit"
        second["coverage"]["current_unit_id"] = "chapter-one"
        second["coverage"]["units"][0]["status"] = "audited"
        build_feeds.validate_work_coverage_consistency([first, second], "audits-en.json")
        second["coverage"]["units"][2]["title"]["en"] = "Renamed chapter"
        with self.assertRaisesRegex(ValueError, "coverage map differs between audit entries"):
            build_feeds.validate_work_coverage_consistency([first, second], "audits-en.json")

    def test_premise_requires_a_known_public_source(self):
        finding = audited_item("en", {})["findings"][0]
        claim = claim_document(finding)
        claim["premises"][0]["source_ids"] = ["missing-citation"]
        with self.assertRaisesRegex(ValueError, "premise without valid listed source references"):
            build_feeds.validate_claim_document(json.dumps(claim).encode(), finding, {"fixture-citation"})

    def test_publication_requires_pinned_deterministic_source_analysis(self):
        item = audited_item("en", {})
        analysis = item["source_analysis"]
        analysis["deterministic_decode"] = False
        with self.assertRaisesRegex(ValueError, "deterministic decoding"):
            build_feeds.validate_source_analysis(analysis, item["id"], build_feeds.parse_time(item["published_at"]))
        analysis["deterministic_decode"] = True
        analysis["temperature_milli"] = 1
        with self.assertRaisesRegex(ValueError, "zero temperature"):
            build_feeds.validate_source_analysis(analysis, item["id"], build_feeds.parse_time(item["published_at"]))
        analysis["temperature_milli"] = 0
        analysis["completed_at"] = "2026-12-21T12:00:01Z"
        with self.assertRaisesRegex(ValueError, "cannot complete after publication"):
            build_feeds.validate_source_analysis(analysis, item["id"], build_feeds.parse_time(item["published_at"]))

    def test_material_claim_inventory_requires_an_editor_attestation(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        en_item["material_claim_inventory_complete"] = False
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset([en_item]), dataset([he_item]))
            with self.assertRaisesRegex(ValueError, "needs an explicit editor attestation"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_source_analysis_must_match_downloadable_audit_record(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset([en_item]), dataset([he_item]))
            for lang in ("en", "he"):
                path = dist / f"audits-{lang}.json"
                record = json.loads(path.read_text(encoding="utf-8"))
                record["items"][0]["source_analysis"]["model_id"] = "someone-else"
                path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "audit.json source_analysis differs from the published record"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_package_requires_integrity_manifest_and_rejects_unapproved_files(self):
        for options, error in (
            ({"omit_integrity": True}, "missing integrity.json"),
            ({"archive_extra": {"private-notes.txt": "not for publication"}}, "exactly the approved audit and claim files"),
        ):
            en_item = audited_item("en", {})
            he_item = audited_item("he", {})
            with self.subTest(options=options), tempfile.TemporaryDirectory() as tmp:
                dist = prepare_dist(Path(tmp), dataset([en_item]), dataset([he_item]), **options)
                with self.assertRaisesRegex(ValueError, error):
                    build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_coverage_requires_unique_units_and_an_audited_current_unit(self):
        item = audited_item("en", {})
        coverage = item["coverage"]
        duplicate = dict(coverage["units"][0])
        coverage["units"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "duplicate coverage unit"):
            build_feeds.validate_coverage(coverage, item["id"], {"fixture-citation"})
        coverage["units"].pop()
        coverage["units"][1]["status"] = "queued"
        with self.assertRaisesRegex(ValueError, "current coverage unit must have audited status"):
            build_feeds.validate_coverage(coverage, item["id"], {"fixture-citation"})

    def test_public_coverage_requires_exact_queue_unit_reference(self):
        item = audited_item("en", {})
        coverage = item["coverage"]
        coverage.pop("queue_ref")
        with self.assertRaisesRegex(ValueError, "needs a queue inventory reference"):
            build_feeds.validate_coverage(coverage, item["id"], {"fixture-citation"})

        coverage["queue_ref"] = {"inventory_id": "fixture-book", "unit_id": "chapter-three"}
        with self.assertRaisesRegex(ValueError, "must identify the current coverage unit"):
            build_feeds.validate_coverage(coverage, item["id"], {"fixture-citation"})

    def test_standalone_essay_coverage_requires_checked_boundary(self):
        item = audited_item("en", {})
        coverage = item["coverage"]
        current = next(unit for unit in coverage["units"] if unit["id"] == coverage["current_unit_id"])
        current["kind"] = "standalone_essay"
        current.pop("boundary")
        with self.assertRaisesRegex(ValueError, "complete coverage unit needs a checked boundary"):
            build_feeds.validate_coverage(coverage, item["id"], {"fixture-citation"})

    def test_coverage_maps_must_match_across_languages(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        he_item["coverage"]["units"][0]["status"] = "excluded"
        with self.assertRaisesRegex(ValueError, "coverage differs across languages"):
            build_feeds.parity(dataset([en_item]), dataset([he_item]))

    def test_published_coverage_must_match_downloadable_audit_record(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset([en_item]), dataset([he_item]))
            for lang in ("en", "he"):
                path = dist / f"audits-{lang}.json"
                record = json.loads(path.read_text(encoding="utf-8"))
                record["items"][0]["coverage"]["units"][0]["status"] = "excluded"
                path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "audit.json coverage differs from the published record"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_site_links_to_proof_library_and_meqorist_guidance(self):
        index = (Path(__file__).resolve().parents[1] / "dist" / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="https://github.com/bayfitt/halacha-verifier" data-en>Proof library</a>', index)
        self.assertIn('href="https://github.com/bayfitt/halacha-verifier" data-he lang="he" hidden>ספריית ההוכחות</a>', index)
        self.assertIn('href="https://github.com/bayfitt/halacha" data-en>Meqorist research guide</a>', index)
        self.assertIn('href="https://github.com/bayfitt/halacha" data-he lang="he" hidden>הנחיות המחקר של Meqorist</a>', index)
        self.assertIn("A checked audit package comes first.", index)
        self.assertIn("This project checks arguments and evidence. It does not issue practical halachic rulings (psak).", index)
        self.assertIn("הפרויקט בודק טיעונים ומקורות, ואינו פוסק הלכה למעשה.", index)

    def test_site_offers_only_a_digest_pinned_synthetic_proof_bundle(self):
        dist = Path(__file__).resolve().parents[1] / "dist"
        archive = dist / "packages" / "library-gap-demo-synthetic-v1.zip"
        index = (dist / "index.html").read_text(encoding="utf-8")
        self.assertTrue(archive.is_file())
        archive_bytes = archive.read_bytes()
        self.assertEqual(len(archive_bytes), 7483)
        self.assertEqual(
            hashlib.sha256(archive_bytes).hexdigest(),
            "8b8939dfbe70c2dc1bb0996712ac2e513d867b3d7c0add76754a055c87e70a02",
        )
        self.assertIn('href="./packages/library-gap-demo-synthetic-v1.zip" download', index)
        self.assertIn("8b8939dfbe70c2dc1bb0996712ac2e513d867b3d7c0add76754a055c87e70a02", index)
        self.assertIn("7,483 bytes", index)
        self.assertIn("This is a fictional library-hours example", index)
        self.assertIn("זוהי דוגמה בדיונית על שעות פתיחה של ספרייה", index)
        self.assertIn("Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.", index)

    def test_formal_gate_fixture_preserves_bilingual_findings_and_notice(self):
        audit = json.loads((REPO / "examples" / "library-gap" / "audit.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "fixture.zip"
            package.write_bytes(b"synthetic package digest input")
            item = formal_gate.make_item(audit, "en", package)
        self.assertEqual(item["findings"][0]["summary"], audit["findings"][0]["summary"])
        self.assertEqual(item["source_notice"], build_feeds.SOURCE_NOTICE)

    def test_empty_seed_renders_valid_empty_feeds(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset(), dataset())
            left, right = build_feeds.build(dist, BASE, require_verifier_provenance=False)
            self.assertEqual(len(ET.fromstring(left).findall("./channel/item")), 0)
            self.assertEqual(len(ET.fromstring(right).findall("./channel/item")), 0)

    def test_nonempty_public_feed_requires_external_review_registry_pin(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with mock.patch.dict(os.environ):
                os.environ.pop("HSA_REVIEWER_REGISTRY", None)
                os.environ.pop("HSA_REVIEWER_REGISTRY_SHA256", None)
                with self.assertRaisesRegex(ValueError, "external reviewer registry"):
                    build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_tampered_signed_review_blocks_nonempty_feed_build(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            review_path = dist / "reviews" / f"{en['items'][0]['id']}.json"
            bundle = json.loads(review_path.read_text(encoding="utf-8"))
            bundle["submissions"][0]["signature"] = "A" * 88
            review_path.write_text(json.dumps(bundle), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "authenticated review gate failed"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_check_mode_does_not_mutate_downloadable_package(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        local_tmp = REPO / "local" / "tmp"
        with tempfile.TemporaryDirectory(dir=local_tmp) as directory:
            dist = prepare_dist(Path(directory), en, he)
            (english, hebrew), _, review_manifest = build_feeds._build_verified(
                dist, BASE, require_verifier_provenance=False
            )
            (dist / "feed.xml").write_bytes(english)
            (dist / "feed-he.xml").write_bytes(hebrew)
            (dist / build_feeds.REVIEW_MANIFEST_NAME).write_bytes(review_manifest)
            # --check now verifies the deterministic visualization manifest
            # too, so give this fixture the same generated baseline as a built
            # Site distribution before checking that the package stays intact.
            build_feeds.build_visualizations(en["items"], dist)

            archive = dist / "packages" / "fixture-only-logic.zip"
            before_bytes = archive.read_bytes()
            before_stat = archive.stat()
            with mock.patch.object(
                sys,
                "argv",
                [
                    "build_feeds.py",
                    "--base-url",
                    BASE,
                    "--dist",
                    str(dist),
                    "--check",
                ],
            ):
                self.assertEqual(build_feeds.main(), 0)

            after_stat = archive.stat()
            self.assertEqual(archive.read_bytes(), before_bytes)
            self.assertEqual(after_stat.st_ino, before_stat.st_ino)
            self.assertEqual(after_stat.st_mtime_ns, before_stat.st_mtime_ns)
            self.assertEqual(after_stat.st_size, before_stat.st_size)

    def test_empty_default_analyzer_registry_blocks_self_consistent_public_feed(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        with tempfile.TemporaryDirectory(dir=REPO / "local" / "tmp") as directory:
            dist = prepare_dist(Path(directory), dataset([en_item]), dataset([he_item]))
            archive = dist / "packages" / "fixture-only-logic.zip"
            with zipfile.ZipFile(archive) as package:
                audit = json.loads(package.read("audit.json"))
                claims = [
                    json.loads(package.read(name))
                    for name in package.namelist()
                    if name.startswith("claims/") and name.endswith(".json")
                ]
            input_digest, output_digest = build_feeds.source_analysis_digests(audit, claims)
            self.assertEqual(audit["source_analysis"]["input_sha256"], input_digest)
            self.assertEqual(audit["source_analysis"]["output_sha256"], output_digest)

            with mock.patch.object(
                build_feeds, "ANALYZER_REGISTRY", REPO / "config" / "approved-analyzers.json"
            ), self.assertRaisesRegex(ValueError, "source analyzer is not approved for public publication"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_exact_test_only_analyzer_approval_passes_internal_validation(self):
        item = audited_item("en", {})
        self.assertIsNone(
            build_feeds.validate_source_analysis(
                item["source_analysis"],
                item["id"],
                build_feeds.parse_time(item["published_at"]),
            )
        )

    def test_tampered_analyzer_evaluation_record_blocks_validation(self):
        item = audited_item("en", {})
        self.evaluation_record_path.write_text(
            '{"fixture":"changed after approval"}\n', encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, "evaluation_record SHA-256 does not match its file"):
            build_feeds.validate_source_analysis(
                item["source_analysis"],
                item["id"],
                build_feeds.parse_time(item["published_at"]),
            )

    def test_hebrew_personal_database_notice_keeps_letter_match_caveat(self):
        notice = build_feeds.SOURCE_NOTICE["he"]
        self.assertEqual(
            notice,
            "הציטוטים לקוחים ממסד הנתונים האישי שלי. קישורים לספריא מובאים לעיון. איני יכול להבטיח התאמה של כל אות ואות.",
        )
        self.assertIn(notice, (SITE_DIST / "index.html").read_text(encoding="utf-8"))
        self.assertIn(notice, (SITE_DIST / "app.js").read_text(encoding="utf-8"))

    def test_chabad_manual_review_scope_is_bounded_and_disclosed_in_both_languages(self):
        site_html = (SITE_DIST / "index.html").read_text(encoding="utf-8")
        archive_url = "https://www.chabad.org/library/article_cdo/aid/6016915/jewish/Halachah-for-Life.htm"
        self.assertIn(archive_url, site_html)
        self.assertIn("listed for manual review only", site_html)
        self.assertIn("received HTTP 403", site_html)
        self.assertIn("does not scan this archive or extract candidates", site_html)
        self.assertIn("asks application builders to contact them", site_html)
        self.assertIn("הארכיון הציבורי של", site_html)
        self.assertIn("רשום לבדיקה ידנית בלבד", site_html)
        self.assertIn("קיבלה HTTP 403", site_html)
        self.assertIn("המערכת אינה סורקת את הארכיון", site_html)
        self.assertIn("הפרויקט אינו אוסף את הזנת ה־RSS", site_html)

    def test_published_audit_must_match_an_audited_queue_unit(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            queue_path = dist / "review-queue.json"
            queue = json.loads(queue_path.read_text(encoding="utf-8"))
            queue["issues"][0]["units"][1]["audit_id"] = "another-audit"
            queue_path.write_text(json.dumps(queue), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "queue unit must be marked audited"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_published_coverage_must_match_every_queue_unit(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            queue = json.loads((dist / "review-queue.json").read_text(encoding="utf-8"))
            build_feeds.validate_queue_reconciliation(en, queue)

            mutations = (
                lambda units: units[0].update(status="excluded"),
                lambda units: units[0]["title"].update(en="Renamed sibling chapter"),
                lambda units: units[0].update(kind="research_essay"),
                lambda units: units.pop(0),
                lambda units: units.reverse(),
            )
            for mutate in mutations:
                with self.subTest(mutate=mutate), self.assertRaisesRegex(ValueError, "coverage unit|queue parent"):
                    changed = json.loads(json.dumps(queue))
                    mutate(changed["issues"][0]["units"])
                    build_feeds.validate_queue_reconciliation(en, changed)

    def test_coverage_boundary_must_match_queue_exactly(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset([en_item]), dataset([he_item]))
            queue_path = dist / "review-queue.json"
            queue = json.loads(queue_path.read_text(encoding="utf-8"))
            queue["issues"][0]["units"][1]["boundary"]["description"]["en"] = "Changed boundary text."
            queue_path.write_text(json.dumps(queue), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "boundary does not match queue inventory"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_coverage_source_id_joins_through_citation_queue_source_id(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset([en_item]), dataset([he_item]))
            for lang in ("en", "he"):
                path = dist / f"audits-{lang}.json"
                record = json.loads(path.read_text(encoding="utf-8"))
                record["items"][0]["sources"][0]["queue_source_id"] = "different-publisher-id"
                path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "coverage source ID does not resolve to a source citation queue_source_id"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_queue_source_id_must_match_exactly_one_citation(self):
        item = audited_item("en", {})
        queue_item = audited_item("he", {})
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset([item]), dataset([queue_item]))
            queue = json.loads((dist / "review-queue.json").read_text(encoding="utf-8"))
            duplicate = json.loads(json.dumps(item["sources"][0]))
            duplicate["id"] = "fixture-second-citation"
            english = dataset([item])
            english["items"][0]["sources"].append(duplicate)
            with self.assertRaisesRegex(ValueError, "must resolve to exactly one audit citation"):
                build_feeds.validate_queue_reconciliation(english, queue)

    def test_source_text_provider_role_is_checked_and_rendered_bilingually(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            english, hebrew = build_feeds.build(dist, BASE, require_verifier_provenance=False)
        en_description = ET.fromstring(english).findtext("./channel/item/description")
        he_description = ET.fromstring(hebrew).findtext("./channel/item/description")
        self.assertIn("source-text provider", en_description)
        self.assertIn("ספק הטקסט המקורי", he_description)

    def test_browser_search_matches_all_terms_in_any_order(self):
        script = Path(__file__).with_name("test_search_contract.js")
        completed = subprocess.run(["node", str(script)], capture_output=True, text=True, check=False)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def test_typed_citation_contributors_must_match_queue_evidence(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            queue_path = dist / "review-queue.json"
            queue = json.loads(queue_path.read_text(encoding="utf-8"))
            queue["issues"][0]["units"][1]["contributors"][0]["byline_evidence"] = "Different publisher evidence."
            queue_path.write_text(json.dumps(queue), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "typed citation contributors do not match queue evidence"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_audited_queue_unit_must_resolve_to_a_public_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset(), dataset())
            queue = {
                "schema_version": 2,
                "issues": [{
                    "id": "fixture-book",
                    "title": {"en": "Fixture publication", "he": "פרסום בדיקה"},
                    "publisher": {"en": "Fixture publisher", "he": "מו״ל בדיקה"},
                    "issue_date_label": {"en": "Fixture date", "he": "תאריך בדיקה"},
                    "gregorian_publication_date": None,
                    "contents_url": "https://example.invalid/fixture-contents",
                    "inventory_basis": {"en": "Synthetic test inventory.", "he": "מלאי בדיקה סינתטי."},
                    "inventory_complete": True,
                    "queue_notice": {"en": "Synthetic queue fixture.", "he": "תור בדיקה סינתטי."},
                    "units": [{
                        "id": "chapter-two",
                        "source_id": "fixture-publisher-id",
                        "kind": "self_contained_chapter",
                        "title": {"en": "Chapter two", "he": "פרק שני"},
                        "contributors": [{"name": "Fixture data", "role": "author", "entity_kind": "human", "evidence_url": "https://example.invalid/byline", "byline_evidence": "Synthetic publisher byline.", "state": "publisher_page_checked"}],
                        "boundary": {"kind": "section_heading", "description": {"en": "Synthetic boundary.", "he": "גבול סינתטי."}, "evidence_url": "https://example.invalid/contents", "state": "publisher_page_checked"},
                        "source_url": "https://example.invalid/fixture?id=fixture-publisher-id",
                        "status": "audited",
                        "reason": {"en": "Synthetic test unit.", "he": "יחידת בדיקה סינתטית."},
                        "audit_id": "missing-audit",
                    }],
                }],
            }
            (dist / "review-queue.json").write_text(json.dumps(queue), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "has no published audit record"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_formal_checker_failure_blocks_feed_publication(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with mock.patch.object(
                build_feeds,
                "run_formal_verifier",
                side_effect=ValueError("formal proof checker rejected the package: Lean error"),
            ):
                with self.assertRaisesRegex(ValueError, "formal proof checker rejected the package"):
                    build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_formal_report_rejects_duplicate_malformed_or_extra_findings(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        expected_finding = {"id": CLAIM_ID, "status": "supported"}
        base_report = {
            "schema_version": build_feeds.FORMAL_REPORT_SCHEMA_VERSION,
            "material_claim_inventory_complete": True,
            "audit_sha256": "a" * 64,
            "claims_checked": 1,
            "proposition_formalizations_checked": 1,
            "atom_formalizations_checked": 0,
            "source_mappings_checked": 2,
            "lean_checks": 1,
            "solver_checks": 1,
            "mm0_checks": 0,
            "sandboxed": True,
            "tool_versions": {
                "lean": "Lean version 4.37.1",
                "lake": "Lake version 5.0.0",
                "cvc5": "cvc5 1.5.0",
                "cvc5_binary_sha256": build_feeds.CVC5_BINARY_SHA256,
                "bubblewrap": "bubblewrap 0.12.0",
            },
            "findings": [expected_finding],
        }
        invalid_rows = (
            [expected_finding, expected_finding],
            [expected_finding, None],
            [expected_finding, {"id": "unpublished-claim", "status": "supported"}],
        )
        for rows in invalid_rows:
            report = dict(base_report, findings=rows)
            completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
            with self.subTest(findings=rows), mock.patch.object(
                build_feeds.subprocess, "run", return_value=completed
            ):
                with self.assertRaisesRegex(
                    ValueError, "formal proof report findings do not match"
                ):
                    real_run_formal_verifier(
                        Path("package.zip"), "a" * 64, item, [claim],
                        require_verifier_provenance=False,
                    )

    def test_formal_report_rejects_boolean_claim_count(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        report = {
            "schema_version": build_feeds.FORMAL_REPORT_SCHEMA_VERSION,
            "material_claim_inventory_complete": True,
            "audit_sha256": "a" * 64,
            "claims_checked": True,
            "proposition_formalizations_checked": 1,
            "atom_formalizations_checked": 0,
            "source_mappings_checked": 2,
            "lean_checks": 1,
            "solver_checks": 1,
            "mm0_checks": 0,
            "sandboxed": True,
            "tool_versions": {
                "lean": "Lean version 4.37.1",
                "lake": "Lake version 5.0.0",
                "cvc5": "cvc5 1.5.0",
                "cvc5_binary_sha256": build_feeds.CVC5_BINARY_SHA256,
                "bubblewrap": "bubblewrap 0.12.0",
            },
            "findings": [{"id": CLAIM_ID, "status": "supported"}],
        }
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        with mock.patch.object(build_feeds.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "does not cover every published claim"):
                real_run_formal_verifier(Path("package.zip"), "a" * 64, item, [claim], require_verifier_provenance=False)

    def test_formal_report_rejects_a_substituted_cvc5_binary(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        report = self.accept_synthetic_report(
            Path("package.zip"), "a" * 64, item, [claim]
        )
        report["tool_versions"]["cvc5_binary_sha256"] = "0" * 64
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        with mock.patch.object(build_feeds.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "does not identify the pinned cvc5 binary"):
                real_run_formal_verifier(Path("package.zip"), "a" * 64, item, [claim], require_verifier_provenance=False)

    def test_formal_report_must_count_every_proposition_mapping(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        report = self.accept_synthetic_report(
            Path("package.zip"), "a" * 64, item, [claim]
        )
        report["proposition_formalizations_checked"] = 0
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        with mock.patch.object(build_feeds.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "does not cover every proposition-to-formula mapping"):
                real_run_formal_verifier(Path("package.zip"), "a" * 64, item, [claim], require_verifier_provenance=False)

    def test_formal_report_must_count_every_atom_formalization(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        claim["conclusion"] = {"op": "atom", "id": 4, "modality": "factual"}
        claim["atom_formalizations"] = [{
            "id": 4,
            "modality": "factual",
            "meaning": {"en": "The claim holds.", "he": "הטענה נכונה."},
            "assessment": "supported",
            "rationale": {"en": "This is the stated claim atom.", "he": "זהו האטום של הטענה הרשומה."},
            "uncertainty": [],
        }]
        report = self.accept_synthetic_report(Path("package.zip"), "a" * 64, item, [claim])
        report["atom_formalizations_checked"] = 0
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        with mock.patch.object(build_feeds.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "does not cover every formal atom meaning"):
                real_run_formal_verifier(Path("package.zip"), "a" * 64, item, [claim], require_verifier_provenance=False)

    def test_proposition_formalization_is_required_and_cannot_be_unresolved(self):
        finding = audited_item("en", {})["findings"][0]
        claim = claim_document(finding)
        for bad_formalization in (
            None,
            {"assessment": "ambiguous", "rationale": {"en": "Unclear", "he": "לא ברור"}, "uncertainty": []},
            {"assessment": "supported", "rationale": {"en": "Reason", "he": "נימוק"}, "uncertainty": [{"en": "Unclear", "he": "לא ברור"}]},
        ):
            candidate = dict(claim)
            candidate["proposition_formalization"] = bad_formalization
            with self.subTest(formalization=bad_formalization), self.assertRaisesRegex(
                ValueError, "proposition-to-formula mapping"
            ):
                build_feeds.validate_claim_document(
                    json.dumps(candidate, ensure_ascii=False).encode("utf-8"),
                    finding,
                    {"fixture-citation"},
                )

    def test_source_analysis_digests_bind_proposition_and_mapping_reason(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        audit = {"sources": item["sources"]}
        input_before, output_before = build_feeds.source_analysis_digests(audit, [claim])
        changed_proposition = dict(claim)
        changed_proposition["proposition"] = {"en": "Different claim.", "he": "טענה אחרת."}
        changed_input, changed_output = build_feeds.source_analysis_digests(audit, [changed_proposition])
        self.assertNotEqual(input_before, changed_input)
        self.assertEqual(output_before, changed_output)
        changed_reason = dict(claim)
        changed_reason["proposition_formalization"] = dict(claim["proposition_formalization"])
        changed_reason["proposition_formalization"]["rationale"] = {"en": "A different reason.", "he": "נימוק אחר."}
        reason_input, reason_output = build_feeds.source_analysis_digests(audit, [changed_reason])
        self.assertEqual(input_before, reason_input)
        self.assertNotEqual(output_before, reason_output)

    def test_source_analysis_input_digest_binds_queue_source_mapping(self):
        audit = {"sources": audited_item("en", {})["sources"]}
        claim = claim_document(audited_item("en", {})["findings"][0])
        input_before, output_before = build_feeds.source_analysis_digests(audit, [claim])
        changed_audit = json.loads(json.dumps(audit))
        changed_audit["sources"][0]["queue_source_id"] = "another-publisher-id"
        input_after, output_after = build_feeds.source_analysis_digests(changed_audit, [claim])
        self.assertNotEqual(input_before, input_after)
        self.assertEqual(output_before, output_after)

    def test_atom_glosses_must_cover_and_bind_formula_occurrences(self):
        item = audited_item("en", {})
        finding = item["findings"][0]
        claim = claim_document(finding)
        atom = {"op": "atom", "id": 4, "modality": "factual"}
        claim["premises"][0]["formula"] = atom
        claim["conclusion"] = atom
        claim["atom_formalizations"] = [{
            "id": 4,
            "modality": "factual",
            "meaning": {"en": "The claim holds.", "he": "הטענה נכונה."},
            "assessment": "supported",
            "rationale": {"en": "The premise maps this symbol to the source statement.", "he": "ההנחה ממפה את הסמל לאמירה שבמקור."},
            "uncertainty": [],
        }]
        claim_bytes = json.dumps(claim, ensure_ascii=False).encode("utf-8")
        self.assertEqual(
            build_feeds.validate_claim_document(claim_bytes, finding, {"fixture-citation"}),
            claim,
        )
        audit = {"sources": item["sources"]}
        input_before, output_before = build_feeds.source_analysis_digests(audit, [claim])
        changed_meaning = json.loads(json.dumps(claim))
        changed_meaning["atom_formalizations"][0]["meaning"]["en"] = "The claim is false."
        changed_input, changed_output = build_feeds.source_analysis_digests(audit, [changed_meaning])
        self.assertNotEqual(input_before, changed_input)
        self.assertEqual(output_before, changed_output)
        missing = json.loads(json.dumps(claim))
        missing["atom_formalizations"] = []
        with self.assertRaisesRegex(ValueError, "do not cover exactly"):
            build_feeds.validate_claim_document(
                json.dumps(missing, ensure_ascii=False).encode("utf-8"),
                finding,
                {"fixture-citation"},
            )

    def test_mm0_report_rows_bind_the_exact_attachment_pair(self):
        claim = claim_document(audited_item("en", {})["findings"][0])
        claim_path = f"claims/{claim['finding_id']}.json"
        mm0_path = f"mm0/{claim['id']}/final-link.mm0"
        mm1_path = mm0_path[:-4] + ".mm1"
        files = {
            claim_path: json.dumps(claim, sort_keys=True).encode("utf-8"),
            mm0_path: b"synthetic MM0 source",
            mm1_path: b"synthetic MM1 proof",
        }
        row = {
            "claim_id": claim["id"],
            "step_id": "final-link",
            "checker": "mm0-c-pinned-reference-checker-sandboxed",
            "inputs": {
                claim_path: hashlib.sha256(files[claim_path]).hexdigest(),
                mm0_path: hashlib.sha256(files[mm0_path]).hexdigest(),
                mm1_path: hashlib.sha256(files[mm1_path]).hexdigest(),
                "ordered_link_binding_sha256": "a" * 64,
                "mm0_upstream_commit": "d2ba6e7d019bdd6134dd89b477becb7fc6e71e43",
                "generated/mmb_sha256": "b" * 64,
            },
            "result": "accepted",
            "output_sha256": "c" * 64,
            "sandboxed": True,
        }
        with tempfile.TemporaryDirectory() as directory:
            archive_path = Path(directory) / "fixture.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                for path, content in files.items():
                    archive.writestr(path, content)
            expected_paths = {mm0_path, mm1_path}
            build_feeds.validate_mm0_check_results(
                {"check_results": [row]}, archive_path, [claim], expected_paths, 1
            )
            changed = dict(row, step_id="unrelated-link")
            with self.assertRaisesRegex(ValueError, "exact claim/link pairs"):
                build_feeds.validate_mm0_check_results(
                    {"check_results": [changed]}, archive_path, [claim], expected_paths, 1
                )
            with self.assertRaisesRegex(ValueError, "inconsistent MM0 attachment inventory"):
                build_feeds.validate_mm0_check_results(
                    {"check_results": [row]}, archive_path, [claim], {mm0_path}, 1
                )

    def test_identical_package_digest_reuses_one_checker_run_across_languages(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        report = {
            "schema_version": build_feeds.FORMAL_REPORT_SCHEMA_VERSION,
            "material_claim_inventory_complete": True,
            "audit_sha256": "a" * 64,
            "claims_checked": 1,
            "proposition_formalizations_checked": 1,
            "atom_formalizations_checked": 0,
            "source_mappings_checked": 2,
            "lean_checks": 1,
            "solver_checks": 1,
            "mm0_checks": 0,
            "sandboxed": True,
            "tool_versions": {
                "lean": "Lean version 4.37.1",
                "lake": "Lake version 5.0.0",
                "cvc5": "cvc5 1.5.0",
                "cvc5_binary_sha256": build_feeds.CVC5_BINARY_SHA256,
                "bubblewrap": "bubblewrap 0.12.0",
            },
            "findings": [{"id": CLAIM_ID, "status": "supported"}],
        }
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        cache = {}
        with mock.patch.object(
            build_feeds.subprocess, "run", return_value=completed
        ) as checker:
            first = real_run_formal_verifier(
                Path("package.zip"), "a" * 64, item, [claim], cache,
                require_verifier_provenance=False,
            )
            second = real_run_formal_verifier(
                Path("package.zip"), "a" * 64, item, [claim], cache,
                require_verifier_provenance=False,
            )
        self.assertEqual(first, second)
        self.assertEqual({key: value for key, value in first.items() if key != "_verified_checker_sha256"}, report)
        self.assertRegex(first["_verified_checker_sha256"], r"^[a-f0-9]{64}$")
        checker.assert_called_once()

    def test_checked_record_has_same_claim_and_attachment_in_both_feeds(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            left, right = build_feeds.build(dist, BASE, require_verifier_provenance=False)
            expected_size = str((dist / "packages/fixture-only-logic.zip").stat().st_size)
            for feed, lang, type_label in ((left, "en", "Interpretive"), (right, "he", "פרשני")):
                item = ET.fromstring(feed).find("./channel/item")
                enclosure = item.find("enclosure")
                self.assertEqual(enclosure.attrib, {
                    "url": BASE + "/packages/fixture-only-logic.zip",
                    "length": expected_size,
                    "type": "application/zip",
                })
                self.assertIn(f"[{type_label} · {CLAIM_ID}]", item.findtext("description"))
                self.assertIn(SOURCE_NOTICE[lang], item.findtext("description"))
                self.assertIn(en["items"][0]["package"]["sha256"], item.findtext("description"))
                self.assertEqual(item.findtext("{http://purl.org/dc/elements/1.1/}creator"), "Fixture data")
                self.assertIn("cvc5", item.findtext("description"))

    def test_issue_label_id_and_summary_are_in_bilingual_feeds(self):
        en = dataset([audited_item("en", {}, status="logical_gap", first_issue=FIRST_ISSUE)])
        he = dataset([audited_item("he", {}, status="logical_gap", first_issue=FIRST_ISSUE)])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            left, right = build_feeds.build(dist, BASE, require_verifier_provenance=False)
        english = ET.fromstring(left).findtext("./channel/item/description")
        hebrew = ET.fromstring(right).findtext("./channel/item/description")
        self.assertIn("[First logical gap · gap-link] This step adds a premise", english)
        self.assertIn("[הפער הלוגי הראשון · gap-link] בשלב זה מתווספת הנחה", hebrew)

    def test_unresolved_finding_is_rejected(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        en["items"][0]["findings"][0]["status"] = "unresolved"
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with self.assertRaisesRegex(ValueError, "unsupported finding status"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_claim_type_is_required_and_restricted(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        en["items"][0]["findings"][0]["claim_type"] = "opinion"
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with self.assertRaisesRegex(ValueError, "unsupported claim type"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_issue_status_requires_link_id_and_bilingual_summary(self):
        en = dataset([audited_item("en", {}, status="contradiction", first_issue=FIRST_ISSUE)])
        he = dataset([audited_item("he", {}, status="contradiction", first_issue=FIRST_ISSUE)])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            path = dist / "audits-en.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            del record["items"][0]["findings"][0]["first_issue_summary"]
            path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "bilingual first_issue_summary"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_first_issue_link_id_uses_link_slug_format(self):
        invalid_issue = {"id": "1not-a-link", "summary": FIRST_ISSUE["summary"]}
        en = dataset([audited_item("en", {}, status="logical_gap", first_issue=invalid_issue)])
        he = dataset([audited_item("he", {}, status="logical_gap", first_issue=invalid_issue)])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with self.assertRaisesRegex(ValueError, "valid first_issue_link_id"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_supported_or_conditional_finding_rejects_first_issue_fields(self):
        for status in ("supported", "conditional"):
            with self.subTest(status=status):
                en = dataset([audited_item("en", {}, status=status)])
                he = dataset([audited_item("he", {}, status=status)])
                en["items"][0]["findings"][0]["first_issue_link_id"] = "gap-link"
                with tempfile.TemporaryDirectory() as directory:
                    dist = prepare_dist(Path(directory), en, he)
                    with self.assertRaisesRegex(ValueError, "must not name a first issue"):
                        build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_first_issue_must_match_earliest_package_link(self):
        en = dataset([audited_item("en", {}, status="logical_gap", first_issue=FIRST_ISSUE)])
        he = dataset([audited_item("he", {}, status="logical_gap", first_issue=FIRST_ISSUE)])
        finding = en["items"][0]["findings"][0]
        claim = claim_document(finding)
        claim["argument_chain"][1]["to"] = "later-step"
        claim["premises"].append({
            "id": "later-step",
            "statement": {"en": "A later test step.", "he": "שלב בדיקה מאוחר יותר."},
            "formula": {"op": "truth"},
            "source_ids": ["fixture-citation"],
            "source_mappings": [{
                "source_id": "fixture-citation",
                "locator": "fixture paragraph 3",
                "language": "english",
                "quoted_text": "A later test step.",
                "quoted_text_sha256": hashlib.sha256(b"A later test step.").hexdigest(),
                "assessment": "supported",
                "rationale": {"en": "The test excerpt states this step.", "he": "קטע הבדיקה מציין שלב זה."},
                "uncertainty": [],
            }],
            "role": "inference",
            "layer": "auditor_assumption",
        })
        claim["argument_chain"].append({"id": "later-conflict", "from": ["later-step"], "to": claim["id"], "kind": "challenges", "status": "contradiction", "reason": {"en": "A later contradiction.", "he": "סתירה מאוחרת יותר."}})
        claim_files = {
            f"claims/{CLAIM_ID}.json": json.dumps(claim, ensure_ascii=False),
            f"claims/{CLAIM_ID}.lean": "theorem fixture : True := by trivial\n",
        }
        for records in (en, he):
            records["items"][0]["findings"][0]["first_issue_link_id"] = "later-conflict"
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he, claim_files=claim_files)
            with self.assertRaisesRegex(ValueError, "does not match the earliest issue"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_package_requires_both_json_claim_and_lean_source(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he, claim_files={f"claims/{CLAIM_ID}.lean": "theorem fixture : True := by trivial"})
            with self.assertRaisesRegex(ValueError, "missing claims/toy-if-a-then-b.json"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he, claim_files={f"claims/{CLAIM_ID}.json": json.dumps(claim_document(en["items"][0]["findings"][0]))})
            with self.assertRaisesRegex(ValueError, "missing claims/toy-if-a-then-b.lean"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_archive_digest_and_size_are_checked_against_the_file(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with (dist / "packages/fixture-only-logic.zip").open("ab") as archive:
                archive.write(b"changed after digest")
            with self.assertRaisesRegex(ValueError, "size or SHA-256"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_localized_package_digests_must_match(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        he["items"][0]["package"] = {"url": "/packages/other.zip", "sha256": "1" * 64, "size_bytes": 123}
        with self.assertRaisesRegex(ValueError, "package differs"):
            build_feeds.parity(en, he)

    def test_bilingual_feeds_must_share_build_timestamp(self):
        en = dataset()
        he = dataset()
        he["generated_at"] = "2026-12-21T17:44:00Z"
        with self.assertRaisesRegex(ValueError, "different build timestamps"):
            build_feeds.parity(en, he)

    def test_item_publication_time_cannot_follow_feed_build_time(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        for record in (en, he):
            record["generated_at"] = "2026-12-21T11:00:00Z"
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with self.assertRaisesRegex(ValueError, "publication time is later than the feed build time"):
                build_feeds.build(dist, BASE, require_verifier_provenance=False)

    def test_site_origin_must_use_clean_https_origin(self):
        with self.assertRaisesRegex(ValueError, "site-root HTTPS"):
            build_feeds.build(Path("."), "http://not-https.example.site", require_verifier_provenance=False)


if __name__ == "__main__":
    unittest.main()
