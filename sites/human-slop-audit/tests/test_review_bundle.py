from __future__ import annotations

import base64
import copy
import hashlib
import importlib.util
from pathlib import Path
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


MODULE_PATH = Path(__file__).resolve().parents[1] / "review_bundle.py"
SPEC = importlib.util.spec_from_file_location("hsa_review_bundle", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load the Human Slop Audit review bundle validator")
review_bundle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review_bundle)


def _sign(key: Ed25519PrivateKey, payload: dict) -> str:
    return base64.b64encode(key.sign(review_bundle.canonical_json_bytes(payload))).decode("ascii")


def _raw_public_key(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return raw.hex()


def _envelope_digest(envelope: dict) -> str:
    return hashlib.sha256(review_bundle.canonical_json_bytes(envelope)).hexdigest()


def make_valid_review_fixture(
    *,
    audit_id: str = "audit-test-1",
    package_sha256: str = "a" * 64,
    finding_ids: list[str] | None = None,
    issue_ids_by_finding: dict[str, list[str]] | None = None,
    raised_issue_ids_by_review: dict[tuple[str, str], list[str]] | None = None,
    resolution_status_by_issue: dict[str, str] | None = None,
    inactive_principals: set[str] | None = None,
) -> dict:
    """Return an ephemeral, signed integration fixture with in-memory keys.

    This helper is test-only. It creates no files and production code must not
    import it or use these fixture keys as a trust root.
    """

    findings = list(finding_ids or ["finding-1"])
    package_issues = {
        finding_id: list((issue_ids_by_finding or {}).get(finding_id, []))
        for finding_id in findings
    }
    raised_by_review = raised_issue_ids_by_review or {}
    statuses = resolution_status_by_issue or {}
    inactive = inactive_principals or set()

    coordinator = "test-coordinator"
    private_keys: dict[str, Ed25519PrivateKey] = {
        coordinator: Ed25519PrivateKey.generate()
    }
    principals: dict[str, dict] = {
        coordinator: {
            "public_key": _raw_public_key(private_keys[coordinator]),
            "roles": [review_bundle.COORDINATOR_ROLE],
            "active": coordinator not in inactive,
        }
    }
    assignments: list[dict] = []
    for finding_id in findings:
        for stage in review_bundle.STAGES:
            principal = f"reviewer-{finding_id}-{stage}"
            private_keys[principal] = Ed25519PrivateKey.generate()
            principals[principal] = {
                "public_key": _raw_public_key(private_keys[principal]),
                # Test principals are authorized for every reviewer stage so
                # assignments can be safely re-signed in independence attacks.
                "roles": list(review_bundle.STAGES),
                "active": principal not in inactive,
            }
            assignments.append(
                {
                    "assignment_id": f"assignment-{finding_id}-{stage}",
                    "finding_id": finding_id,
                    "stage": stage,
                    "role": stage,
                    "principal": principal,
                }
            )

    registry = {
        "schema_version": 1,
        "record_type": "reviewer_key_registry",
        "principals": principals,
    }
    registry_sha256 = _envelope_digest(registry)
    manifest_payload = {
        "schema_version": 1,
        "record_type": "assignment_manifest",
        "audit_id": audit_id,
        "package_sha256": package_sha256,
        "reviewer_registry_sha256": registry_sha256,
        "issued_at": "2026-01-01T00:00:00Z",
        "coordinator": coordinator,
        "assignments": assignments,
    }
    manifest_envelope = {
        "payload": manifest_payload,
        "signature": _sign(private_keys[coordinator], manifest_payload),
    }
    assignment_manifest_sha256 = _envelope_digest(manifest_envelope)

    submissions: list[dict] = []
    for finding_id in findings:
        stage_envelopes: dict[str, dict] = {}
        for stage in review_bundle.STAGES[:2]:
            assignment = next(
                item
                for item in assignments
                if item["finding_id"] == finding_id and item["stage"] == stage
            )
            principal = assignment["principal"]
            raised = list(raised_by_review.get((finding_id, stage), []))
            if stage == "source_review":
                decision = "partially_supported" if raised else "supported"
            else:
                decision = "challenge" if raised else "no_challenge"
            payload = {
                "schema_version": 1,
                "record_type": "review_submission",
                "submission_id": f"submission-{finding_id}-{stage}",
                "audit_id": audit_id,
                "finding_id": finding_id,
                "stage": stage,
                "role": stage,
                "principal": principal,
                "assignment_id": assignment["assignment_id"],
                "assignment_manifest_sha256": assignment_manifest_sha256,
                "package_sha256": package_sha256,
                "reviewer_registry_sha256": registry_sha256,
                "submitted_at": "2026-01-01T00:01:00Z",
                "decision": decision,
                "summary": f"Test {stage} review for {finding_id}.",
                "raised_issue_ids": raised,
                "issue_resolutions": [],
            }
            envelope = {"payload": payload, "signature": _sign(private_keys[principal], payload)}
            submissions.append(envelope)
            stage_envelopes[stage] = envelope

        raised_for_finding: set[str] = set()
        for stage in review_bundle.STAGES[:2]:
            raised_for_finding.update(raised_by_review.get((finding_id, stage), []))
        adjudicated_ids = set(package_issues[finding_id]) | raised_for_finding
        assignment = next(
            item
            for item in assignments
            if item["finding_id"] == finding_id and item["stage"] == "adjudication"
        )
        principal = assignment["principal"]
        issue_resolutions = [
            {
                "issue_id": issue_id,
                "status": statuses.get(issue_id, "accepted"),
                "reason": f"Test adjudication for {issue_id}.",
                "source_submission_sha256": _envelope_digest(stage_envelopes["source_review"]),
                "adversarial_submission_sha256": _envelope_digest(
                    stage_envelopes["adversarial_review"]
                ),
            }
            for issue_id in sorted(adjudicated_ids)
        ]
        payload = {
            "schema_version": 1,
            "record_type": "review_submission",
            "submission_id": f"submission-{finding_id}-adjudication",
            "audit_id": audit_id,
            "finding_id": finding_id,
            "stage": "adjudication",
            "role": "adjudication",
            "principal": principal,
            "assignment_id": assignment["assignment_id"],
            "assignment_manifest_sha256": assignment_manifest_sha256,
            "package_sha256": package_sha256,
            "reviewer_registry_sha256": registry_sha256,
            "submitted_at": "2026-01-01T00:02:00Z",
            "decision": "confirmed",
            "summary": f"Test adjudication for {finding_id}.",
            "raised_issue_ids": [],
            "issue_resolutions": issue_resolutions,
        }
        submissions.append({"payload": payload, "signature": _sign(private_keys[principal], payload)})

    bundle = {
        "schema_version": 1,
        "record_type": "claim_review_bundle",
        "reviewer_registry_sha256": registry_sha256,
        "assignment_manifest": manifest_envelope,
        "submissions": submissions,
    }
    return {
        "bundle": bundle,
        "registry": registry,
        "expected_registry_sha256": registry_sha256,
        "audit_id": audit_id,
        "package_sha256": package_sha256,
        "finding_ids": findings,
        "issue_ids_by_finding": package_issues,
        "private_keys": private_keys,
    }


def _resign_manifest_and_submissions(fixture: dict) -> None:
    bundle = fixture["bundle"]
    manifest_envelope = bundle["assignment_manifest"]
    manifest = manifest_envelope["payload"]
    coordinator = manifest["coordinator"]
    manifest_envelope["signature"] = _sign(fixture["private_keys"][coordinator], manifest)
    assignment_digest = _envelope_digest(manifest_envelope)
    assignment_by_slot = {
        (assignment["finding_id"], assignment["stage"]): assignment
        for assignment in manifest["assignments"]
    }
    for envelope in bundle["submissions"]:
        payload = envelope["payload"]
        assignment = assignment_by_slot.get((payload["finding_id"], payload["stage"]))
        if assignment is None:
            continue
        payload["principal"] = assignment["principal"]
        payload["role"] = assignment["role"]
        payload["assignment_id"] = assignment["assignment_id"]
        payload["assignment_manifest_sha256"] = assignment_digest
        envelope["signature"] = _sign(fixture["private_keys"][payload["principal"]], payload)

    envelope_by_slot = {
        (envelope["payload"]["finding_id"], envelope["payload"]["stage"]): envelope
        for envelope in bundle["submissions"]
    }
    for envelope in bundle["submissions"]:
        payload = envelope["payload"]
        if payload["stage"] != "adjudication":
            continue
        source = envelope_by_slot.get((payload["finding_id"], "source_review"))
        adversarial = envelope_by_slot.get((payload["finding_id"], "adversarial_review"))
        if source is None or adversarial is None:
            continue
        for resolution in payload["issue_resolutions"]:
            resolution["source_submission_sha256"] = _envelope_digest(source)
            resolution["adversarial_submission_sha256"] = _envelope_digest(adversarial)
        principal = payload["principal"]
        envelope["signature"] = _sign(fixture["private_keys"][principal], payload)


def _validate(fixture: dict, **overrides) -> None:
    arguments = {
        "expected_registry_sha256": fixture["expected_registry_sha256"],
        "audit_id": fixture["audit_id"],
        "package_sha256": fixture["package_sha256"],
        "finding_ids": fixture["finding_ids"],
        "issue_ids_by_finding": fixture["issue_ids_by_finding"],
    }
    arguments.update(overrides)
    review_bundle.validate_review_bundle(fixture["bundle"], fixture["registry"], **arguments)


class ReviewBundleTests(unittest.TestCase):
    def test_complete_signed_bundle_covers_package_and_raised_issues(self) -> None:
        fixture = make_valid_review_fixture(
            finding_ids=["finding-a", "finding-b"],
            issue_ids_by_finding={"finding-a": ["package-issue-a"], "finding-b": []},
            raised_issue_ids_by_review={
                ("finding-a", "source_review"): ["source-issue-a"],
                ("finding-b", "adversarial_review"): ["adversarial-issue-b"],
            },
        )
        _validate(fixture)

    def test_canonical_json_is_sorted_compact_utf8_and_rejects_nan(self) -> None:
        self.assertEqual(
            review_bundle.canonical_json_bytes({"z": "בדיקה", "a": 1}),
            '{"a":1,"z":"בדיקה"}'.encode("utf-8"),
        )
        with self.assertRaisesRegex(ValueError, "canonical JSON"):
            review_bundle.canonical_json_bytes({"bad": float("nan")})

    def test_registry_digest_is_required_and_pinned(self) -> None:
        fixture = make_valid_review_fixture()
        with self.assertRaisesRegex(ValueError, "digest is required"):
            _validate(fixture, expected_registry_sha256=None)
        with self.assertRaisesRegex(ValueError, "does not match"):
            _validate(fixture, expected_registry_sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "digest is required"):
            _validate(fixture, expected_registry_sha256="A" * 64)

    def test_schema_validation_and_registry_key_alias_rejection(self) -> None:
        fixture = make_valid_review_fixture()
        broken = copy.deepcopy(fixture["bundle"])
        broken["unexpected"] = True
        fixture["bundle"] = broken
        with self.assertRaisesRegex(ValueError, "does not match review schema"):
            _validate(fixture)

        fixture = make_valid_review_fixture()
        registry = copy.deepcopy(fixture["registry"])
        entries = list(registry["principals"].values())
        entries[1]["public_key"] = entries[0]["public_key"]
        fixture["registry"] = registry
        fixture["expected_registry_sha256"] = _envelope_digest(registry)
        with self.assertRaisesRegex(ValueError, "multiple principals"):
            _validate(fixture)

    def test_inactive_principal_is_rejected(self) -> None:
        fixture = make_valid_review_fixture(
            inactive_principals={"reviewer-finding-1-adjudication"}
        )
        with self.assertRaisesRegex(ValueError, "inactive"):
            _validate(fixture)

    def test_manifest_signature_and_exact_audit_package_binding_are_checked(self) -> None:
        fixture = make_valid_review_fixture()
        signature = bytearray(
            base64.b64decode(fixture["bundle"]["assignment_manifest"]["signature"])
        )
        signature[0] ^= 1
        fixture["bundle"]["assignment_manifest"]["signature"] = base64.b64encode(
            signature
        ).decode("ascii")
        with self.assertRaisesRegex(ValueError, "signature is invalid"):
            _validate(fixture)

        fixture = make_valid_review_fixture()
        with self.assertRaisesRegex(ValueError, "requested package"):
            _validate(fixture, package_sha256="b" * 64)
        with self.assertRaisesRegex(ValueError, "requested audit"):
            _validate(fixture, audit_id="other-audit")

    def test_assignment_rows_require_exact_stages_roles_and_distinct_reviewers(self) -> None:
        fixture = make_valid_review_fixture()
        fixture["bundle"]["assignment_manifest"]["payload"]["assignments"].pop()
        _resign_manifest_and_submissions(fixture)
        with self.assertRaisesRegex(ValueError, "exactly one reviewer"):
            _validate(fixture)

        fixture = make_valid_review_fixture()
        assignments = fixture["bundle"]["assignment_manifest"]["payload"]["assignments"]
        assignments.append(copy.deepcopy(assignments[0]))
        assignments[-1]["assignment_id"] = "assignment-duplicate"
        _resign_manifest_and_submissions(fixture)
        with self.assertRaisesRegex(ValueError, "more than one assignment"):
            _validate(fixture)

        fixture = make_valid_review_fixture()
        assignments = fixture["bundle"]["assignment_manifest"]["payload"]["assignments"]
        assignments[0]["role"] = "adversarial_review"
        _resign_manifest_and_submissions(fixture)
        with self.assertRaisesRegex(ValueError, "does not match review schema"):
            _validate(fixture)

        fixture = make_valid_review_fixture()
        assignments = fixture["bundle"]["assignment_manifest"]["payload"]["assignments"]
        source = next(item for item in assignments if item["stage"] == "source_review")
        adversarial = next(item for item in assignments if item["stage"] == "adversarial_review")
        source["principal"] = adversarial["principal"]
        _resign_manifest_and_submissions(fixture)
        with self.assertRaisesRegex(ValueError, "three distinct reviewer principals"):
            _validate(fixture)

    def test_coordinator_must_be_separate_from_assigned_reviewers(self) -> None:
        fixture = make_valid_review_fixture()
        registry = fixture["registry"]
        registry["principals"]["test-coordinator"]["roles"].append("source_review")
        fixture["expected_registry_sha256"] = _envelope_digest(registry)
        fixture["bundle"]["reviewer_registry_sha256"] = fixture["expected_registry_sha256"]
        manifest = fixture["bundle"]["assignment_manifest"]["payload"]
        manifest["reviewer_registry_sha256"] = fixture["expected_registry_sha256"]
        manifest["assignments"][0]["principal"] = "test-coordinator"
        fixture["private_keys"]["test-coordinator"] = fixture["private_keys"]["test-coordinator"]
        _resign_manifest_and_submissions(fixture)
        with self.assertRaisesRegex(ValueError, "coordinator principal must be independent"):
            _validate(fixture)

    def test_submission_binding_timestamp_and_signature_are_checked(self) -> None:
        fixture = make_valid_review_fixture()
        fixture["bundle"]["submissions"][0]["payload"]["assignment_manifest_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "bound to the signed assignment"):
            _validate(fixture)

        fixture = make_valid_review_fixture()
        fixture["bundle"]["submissions"][0]["payload"]["submitted_at"] = "2026-01-01T00:01:00"
        with self.assertRaisesRegex(ValueError, "does not match review schema"):
            _validate(fixture)

        fixture = make_valid_review_fixture()
        fixture["bundle"]["submissions"][0]["signature"] = "!" * 88
        with self.assertRaisesRegex(ValueError, "does not match review schema"):
            _validate(fixture)

    def test_exactly_one_submission_is_required_for_each_assignment(self) -> None:
        fixture = make_valid_review_fixture()
        fixture["bundle"]["submissions"].pop()
        with self.assertRaisesRegex(ValueError, "exactly one signed submission"):
            _validate(fixture)

        fixture = make_valid_review_fixture()
        duplicate = copy.deepcopy(fixture["bundle"]["submissions"][0])
        duplicate["payload"]["submission_id"] = "submission-duplicate"
        principal = duplicate["payload"]["principal"]
        duplicate["signature"] = _sign(fixture["private_keys"][principal], duplicate["payload"])
        fixture["bundle"]["submissions"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "more than one submission"):
            _validate(fixture)

    def test_every_package_or_raised_issue_needs_one_terminal_adjudication(self) -> None:
        fixture = make_valid_review_fixture(
            issue_ids_by_finding={"finding-1": ["package-issue"]},
            raised_issue_ids_by_review={
                ("finding-1", "source_review"): ["review-issue"],
                ("finding-1", "adversarial_review"): ["challenge-issue"],
            },
            resolution_status_by_issue={
                "package-issue": "accepted",
                "review-issue": "partially_accepted",
                "challenge-issue": "rejected",
            },
        )
        _validate(fixture)

        fixture = make_valid_review_fixture(
            issue_ids_by_finding={"finding-1": ["package-issue"]}
        )
        adjudication = next(
            item for item in fixture["bundle"]["submissions"]
            if item["payload"]["stage"] == "adjudication"
        )
        adjudication["payload"]["issue_resolutions"] = []
        principal = adjudication["payload"]["principal"]
        adjudication["signature"] = _sign(fixture["private_keys"][principal], adjudication["payload"])
        with self.assertRaisesRegex(ValueError, "explicitly resolve every package or raised issue"):
            _validate(fixture)

        fixture = make_valid_review_fixture(
            issue_ids_by_finding={"finding-1": ["package-issue"]},
            resolution_status_by_issue={"package-issue": "unresolved"},
        )
        with self.assertRaisesRegex(ValueError, "non-terminal issue disposition"):
            _validate(fixture)

        fixture = make_valid_review_fixture(
            issue_ids_by_finding={"finding-1": ["package-issue"]}
        )
        adjudication = next(
            item for item in fixture["bundle"]["submissions"]
            if item["payload"]["stage"] == "adjudication"
        )
        duplicate = copy.deepcopy(adjudication["payload"]["issue_resolutions"][0])
        duplicate["status"] = "rejected"
        adjudication["payload"]["issue_resolutions"].append(duplicate)
        principal = adjudication["payload"]["principal"]
        adjudication["signature"] = _sign(fixture["private_keys"][principal], adjudication["payload"])
        with self.assertRaisesRegex(ValueError, "duplicate issue ids"):
            _validate(fixture)


    def test_source_and_adversarial_cannot_raise_same_issue_id(self) -> None:
        fixture = make_valid_review_fixture(
            raised_issue_ids_by_review={
                ("finding-1", "source_review"): ["same-issue"],
                ("finding-1", "adversarial_review"): ["same-issue"],
            }
        )
        with self.assertRaisesRegex(ValueError, "raised by both source and adversarial"):
            _validate(fixture)

    def test_issue_resolutions_bind_exact_source_and_adversarial_envelopes(self) -> None:
        fixture = make_valid_review_fixture(
            issue_ids_by_finding={"finding-1": ["package-issue"]}
        )
        adjudication = next(
            item for item in fixture["bundle"]["submissions"]
            if item["payload"]["stage"] == "adjudication"
        )
        adjudication["payload"]["issue_resolutions"][0]["source_submission_sha256"] = "0" * 64
        principal = adjudication["payload"]["principal"]
        adjudication["signature"] = _sign(fixture["private_keys"][principal], adjudication["payload"])
        with self.assertRaisesRegex(ValueError, "exact source review submission"):
            _validate(fixture)

    def test_blocking_adjudication_decisions_fail_closed(self) -> None:
        for decision in ("not_confirmed", "unresolved", "escalated"):
            fixture = make_valid_review_fixture()
            adjudication = next(
                item for item in fixture["bundle"]["submissions"]
                if item["payload"]["stage"] == "adjudication"
            )
            adjudication["payload"]["decision"] = decision
            principal = adjudication["payload"]["principal"]
            adjudication["signature"] = _sign(fixture["private_keys"][principal], adjudication["payload"])
            with self.subTest(decision=decision), self.assertRaisesRegex(ValueError, "blocks release"):
                _validate(fixture)

    def test_caller_inventory_is_required_and_exact(self) -> None:
        fixture = make_valid_review_fixture()
        with self.assertRaisesRegex(ValueError, "exactly once"):
            _validate(fixture, issue_ids_by_finding={})
        with self.assertRaisesRegex(ValueError, "exactly one reviewer"):
            _validate(
                fixture,
                finding_ids=["finding-1", "finding-missing"],
                issue_ids_by_finding={"finding-1": [], "finding-missing": []},
            )


if __name__ == "__main__":
    unittest.main()
