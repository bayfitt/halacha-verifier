from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock


REPO = Path(__file__).resolve().parents[3]
BUILDER_PATH = REPO / "sites" / "human-slop-audit" / "build_feeds.py"
SPEC = importlib.util.spec_from_file_location("hsa_build_feeds_graph_contract", BUILDER_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load the Human Slop Audit feed builder")
build_feeds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_feeds)


class GraphFeedContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="hsa-graph-feed-contract-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.dist = self.root / "dist"
        packages = self.dist / "packages"
        packages.mkdir(parents=True)
        self.package_path = packages / "fixture.zip"
        self.findings = [
            {"id": "finding-a", "status": "supported"},
            {"id": "finding-b", "status": "conditional"},
        ]
        with zipfile.ZipFile(self.package_path, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("audit.json", json.dumps({"id": "audit-one"}))
            for index, finding in enumerate(self.findings):
                claim_id = f"claim-{index}"
                archive.writestr(
                    f"claims/{finding['id']}.json",
                    json.dumps({"id": claim_id, "finding_id": finding["id"]}),
                )
        self.package_sha256 = hashlib.sha256(self.package_path.read_bytes()).hexdigest()
        self.trusted_report = {
            "schema_version": 6,
            "audit_sha256": self.package_sha256,
            "claims_checked": len(self.findings),
        }
        self.report_sha256 = hashlib.sha256(
            json.dumps(
                self.trusted_report, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        self.item = {
            "id": "audit-one",
            "findings": self.findings,
            "package": {
                "sha256": self.package_sha256,
                "_href": "https://example.test/packages/fixture.zip",
            },
            "_formal_verification": {
                **self.trusted_report,
                "_verified_checker_sha256": "c" * 64,
            },
        }
        self.mode = {
            "bad_package_claim": None,
            "report_by_claim": {},
            "fail_claim": None,
            "too_many_nodes": False,
            "invalid_graph_shape": False,
            "duplicate_node_id": False,
            "duplicate_edge_id": False,
            "bad_projection_id": False,
            "self_loop": False,
            "wrong_endpoint_kind": None,
            "duplicate_claim_node": False,
            "missing_inference": False,
            "too_many_edge_sources": False,
            "too_many_edge_references": False,
            "oversized_label": False,
            "too_many_label_bytes": False,
            "oversized_canonical_ref_utf8": False,
            "oversized_passage_locator_utf8": False,
        }
        self.export_calls = 0

    def graph_projection(self, claim_id: str, *, report_sha256: str | None = None) -> dict:
        finding_id = "finding-a" if claim_id == "claim-0" else "finding-b"
        finding_status = next(finding["status"] for finding in self.findings if finding["id"] == finding_id)
        report_digest = report_sha256 or self.report_sha256
        projection_id_contents = [
            1,
            "audit-one",
            claim_id,
            finding_id,
            self.package_sha256,
            report_digest,
        ]
        projection_id = "g_" + hashlib.sha256(
            json.dumps(
                projection_id_contents,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        claim_node_id = "n_" + "1" * 64
        finding_node_id = "n_" + "2" * 64
        premise_node_id = "n_" + "3" * 64
        projection = {
            "schema_version": 1,
            "projection_id": projection_id,
            "audit_id": "audit-one",
            "claim_id": claim_id,
            "finding_id": finding_id,
            "source_package_sha256": self.package_sha256,
            "verifier_report_sha256": report_digest,
            "nodes": [
                {
                    "id": claim_node_id,
                    "kind": "claim",
                    "label": {"en": "Claim", "he": "טענה"},
                    "canonical_ref": f"claims/{finding_id}.json#/proposition",
                },
                {
                    "id": finding_node_id,
                    "kind": "finding",
                    "label": {"en": "Finding", "he": "ממצא"},
                    "canonical_ref": f"audit.json#/findings/{finding_id}",
                    "finding_status": finding_status,
                },
                {
                    "id": premise_node_id,
                    "kind": "premise",
                    "label": {"en": "Premise", "he": "הנחה"},
                    "canonical_ref": f"claims/{finding_id}.json#/premises/0",
                },
            ],
            "edges": [
                {
                    "id": "e_" + "1" * 64,
                    "kind": "finding_for_claim",
                    "from": [claim_node_id],
                    "to": finding_node_id,
                    "canonical_ref": f"audit.json#/findings/{finding_id}",
                },
                {
                    "id": "e_" + "2" * 64,
                    "kind": "inference",
                    "from": [premise_node_id],
                    "to": claim_node_id,
                    "relation": "supports",
                    "status": finding_status,
                    "label": {"en": "Premise supports claim", "he": "ההנחה תומכת בטענה"},
                    "canonical_ref": f"claims/{finding_id}.json#/argument_chain/0",
                },
            ],
            "graph_sha256": "0" * 64,
        }
        if self.mode["bad_package_claim"] == claim_id:
            projection["source_package_sha256"] = "e" * 64
        if self.mode["too_many_nodes"]:
            projection["nodes"] = [{} for _ in range(build_feeds.GRAPH_MAX_RECORDS + 1)]
        if self.mode["invalid_graph_shape"]:
            projection["nodes"][0]["unexpected"] = "reject this unknown node field"
        if self.mode["duplicate_node_id"]:
            projection["nodes"][1]["id"] = projection["nodes"][0]["id"]
        if self.mode["duplicate_edge_id"]:
            projection["edges"][1]["id"] = projection["edges"][0]["id"]
        if self.mode["bad_projection_id"]:
            projection["projection_id"] = "g_" + "0" * 64
        if self.mode["self_loop"]:
            projection["edges"][1]["to"] = projection["edges"][1]["from"][0]
        if self.mode["wrong_endpoint_kind"] == "finding_for_claim":
            projection["edges"][0]["from"] = [finding_node_id]
            projection["edges"][0]["to"] = claim_node_id
        elif self.mode["wrong_endpoint_kind"] == "passage_supports_premise":
            projection["edges"].append(
                {
                    "id": "e_" + "3" * 64,
                    "kind": "passage_supports_premise",
                    "from": [claim_node_id],
                    "to": finding_node_id,
                    "source_assessment": "supported",
                    "label": {"en": "Rationale", "he": "נימוק"},
                    "canonical_ref": "claims/finding-a.json#/source_mappings/0",
                }
            )
        elif self.mode["wrong_endpoint_kind"] == "formula_uses_atom":
            projection["edges"].append(
                {
                    "id": "e_" + "3" * 64,
                    "kind": "formula_uses_atom",
                    "from": [claim_node_id],
                    "to": finding_node_id,
                    "canonical_ref": "claims/finding-a.json#/conclusion",
                }
            )
        elif self.mode["wrong_endpoint_kind"] == "inference_source":
            projection["edges"][1]["from"] = [finding_node_id]
        elif self.mode["wrong_endpoint_kind"] == "inference_target":
            projection["edges"][1]["to"] = finding_node_id
        if self.mode["duplicate_claim_node"]:
            projection["nodes"].append(
                {
                    "id": "n_" + "4" * 64,
                    "kind": "claim",
                    "label": {"en": "Extra claim", "he": "טענה נוספת"},
                    "canonical_ref": f"claims/{finding_id}.json#/proposition",
                }
            )
        if self.mode["missing_inference"]:
            projection["edges"] = [
                edge for edge in projection["edges"] if edge["kind"] != "inference"
            ]
        if self.mode["too_many_edge_sources"]:
            projection["edges"][1]["from"] = [
                "n_" + f"{index:064x}" for index in range(build_feeds.GRAPH_MAX_SOURCES_PER_EDGE + 1)
            ]
        if self.mode["too_many_edge_references"]:
            sources = ["n_" + f"{index:064x}" for index in range(build_feeds.GRAPH_MAX_SOURCES_PER_EDGE)]
            projection["edges"] = [projection["edges"][0]] + [
                {
                    "id": "e_" + f"{index + 3:064x}",
                    "kind": "inference",
                    "from": sources,
                    "to": claim_node_id,
                    "relation": "supports",
                    "status": finding_status,
                    "label": {"en": "Reason", "he": "נימוק"},
                    "canonical_ref": f"claims/{finding_id}.json#/argument_chain/{index}",
                }
                for index in range(
                    build_feeds.GRAPH_MAX_EDGE_SOURCE_REFERENCES
                    // build_feeds.GRAPH_MAX_SOURCES_PER_EDGE
                    + 1
                )
            ]
        if self.mode["oversized_label"]:
            projection["nodes"][0]["label"]["en"] = "🙂" * 1025
        if self.mode["too_many_label_bytes"]:
            projection["nodes"].extend(
                {
                    "id": "n_" + f"{index + 10:064x}",
                    "kind": "premise",
                    "label": {"en": "x" * 4096, "he": "y" * 4096},
                    "canonical_ref": f"claims/{finding_id}.json#/premises/{index}",
                }
                for index in range(
                    build_feeds.GRAPH_MAX_TOTAL_LABEL_BYTES
                    // (2 * build_feeds.GRAPH_MAX_LABEL_FIELD_BYTES)
                    + 1
                )
            )
        if self.mode["oversized_canonical_ref_utf8"]:
            projection["nodes"][0]["canonical_ref"] = "א" * 257
        if self.mode["oversized_passage_locator_utf8"]:
            passage_node_id = "n_" + "4" * 64
            projection["nodes"].append(
                {
                    "id": passage_node_id,
                    "kind": "passage",
                    "label": {"en": "Passage", "he": "מובאה"},
                    "canonical_ref": f"claims/{finding_id}.json#/premises/0/source_mappings/0",
                    "passage": {
                        "claim_id": claim_id,
                        "premise_id": "premise-a",
                        "source_id": "source-a",
                        "locator": "א" * 2049,
                        "language": "hebrew",
                        "excerpt_sha256": "d" * 64,
                    },
                }
            )
            projection["edges"].append(
                {
                    "id": "e_" + "3" * 64,
                    "kind": "passage_supports_premise",
                    "from": [passage_node_id],
                    "to": premise_node_id,
                    "source_assessment": "supported",
                    "label": {"en": "Supports", "he": "תומכת"},
                    "canonical_ref": f"claims/{finding_id}.json#/premises/0/source_mappings/0",
                }
            )
        projection["graph_sha256"] = build_feeds._graph_projection_digest(projection)
        return projection

    def graph_export_command(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        self.export_calls += 1
        self.assertEqual(command[1], "graph-export-all")
        output_dir = Path(command[4])
        output_dir.mkdir()
        for index, finding in enumerate(self.findings):
            claim_id = f"claim-{index}"
            if self.mode["fail_claim"] == claim_id:
                return subprocess.CompletedProcess(command, 1, "", "synthetic graph rejection")
            claim_dir = output_dir / claim_id
            claim_dir.mkdir()
            projection = self.graph_projection(
                claim_id,
                report_sha256=self.mode["report_by_claim"].get(claim_id),
            )
            (claim_dir / "graph.json").write_text(
                json.dumps(projection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            (claim_dir / "graph.mmd").write_text(
                f"flowchart TD\n  {claim_id}[synthetic fixture]\n", encoding="utf-8"
            )
        return subprocess.CompletedProcess(command, 0, "exported", "")

    def trusted_verifier_snapshot(self, *, require_provenance: bool) -> tuple[int, str]:
        self.assertTrue(require_provenance)
        path = self.root / "trusted-verifier"
        path.write_bytes(b"synthetic trusted verifier image")
        return os.open(path, os.O_RDONLY), "c" * 64

    def run_builder(self, *, check: bool = False) -> None:
        with (
            mock.patch.object(build_feeds, "verifier_snapshot", side_effect=self.trusted_verifier_snapshot),
            mock.patch.object(build_feeds.subprocess, "run", side_effect=self.graph_export_command),
        ):
            build_feeds.build_visualizations([self.item], self.dist, check=check)

    def test_one_batch_export_per_package_keeps_all_bindings_and_is_deterministic(self) -> None:
        self.run_builder()
        self.assertEqual(self.export_calls, 1)
        manifest_path = self.dist / "visualizations.json"
        first_bytes = manifest_path.read_bytes()
        manifest = json.loads(first_bytes)
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual([row["claim_id"] for row in manifest["graphs"]], ["claim-0", "claim-1"])
        self.assertEqual(
            [(row["claim_id"], row["finding_id"]) for row in manifest["graphs"]],
            [("claim-0", "finding-a"), ("claim-1", "finding-b")],
        )
        expected_fields = {
            "audit_id", "claim_id", "finding_id", "source_package_sha256",
            "verifier_report_sha256", "graph_sha256", "graph_json_url",
            "graph_json_sha256", "graph_mermaid_url", "graph_mermaid_sha256",
        }
        for row in manifest["graphs"]:
            self.assertEqual(set(row), expected_fields)
            self.assertEqual(row["audit_id"], "audit-one")
            self.assertEqual(row["source_package_sha256"], self.package_sha256)
            self.assertEqual(row["verifier_report_sha256"], self.report_sha256)
            prefix = f"/graphs/audit-one/{self.package_sha256}/{row['claim_id']}"
            self.assertEqual(row["graph_json_url"], prefix + "/graph.json")
            self.assertEqual(row["graph_mermaid_url"], prefix + "/graph.mmd")
            projection = json.loads(
                (self.dist / row["graph_json_url"].lstrip("/")).read_bytes()
            )
            self.assertEqual(projection["audit_id"], row["audit_id"])
            self.assertEqual(projection["claim_id"], row["claim_id"])
            self.assertEqual(projection["finding_id"], row["finding_id"])
            self.assertEqual(projection["source_package_sha256"], row["source_package_sha256"])
            self.assertEqual(projection["verifier_report_sha256"], row["verifier_report_sha256"])
            self.assertEqual(projection["graph_sha256"], row["graph_sha256"])
            self.assertEqual(
                hashlib.sha256((self.dist / row["graph_json_url"].lstrip("/")).read_bytes()).hexdigest(),
                row["graph_json_sha256"],
            )
            self.assertEqual(
                hashlib.sha256((self.dist / row["graph_mermaid_url"].lstrip("/")).read_bytes()).hexdigest(),
                row["graph_mermaid_sha256"],
            )
        self.run_builder()
        self.assertEqual(self.export_calls, 2)
        self.assertEqual(manifest_path.read_bytes(), first_bytes)

    def test_graph_package_mismatch_suppresses_only_optional_graph_output(self) -> None:
        self.mode["bad_package_claim"] = "claim-1"
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("graph artifacts suppressed for audit-one", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_graph_report_mismatch_suppresses_package_graphs(self) -> None:
        self.mode["report_by_claim"]["claim-1"] = "f" * 64
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("graph artifacts suppressed for audit-one", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_consistent_graph_report_must_match_trusted_feed_verification(self) -> None:
        self.mode["report_by_claim"] = {"claim-0": "f" * 64, "claim-1": "f" * 64}
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("report digest differs from trusted verification", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_failed_graph_export_leaves_audit_feed_available_without_partial_graphs(self) -> None:
        self.mode["fail_claim"] = "claim-1"
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("graph artifacts suppressed for audit-one", stderr.getvalue())
        self.assertIn("graph exporter rejected package audit-one", stderr.getvalue())
        self.assertEqual(self.export_calls, 1)
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_graph_record_limit_suppresses_oversized_projection(self) -> None:
        self.mode["too_many_nodes"] = True
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("exceeded the record limit", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_graph_source_reference_limits_suppress_oversized_projection(self) -> None:
        for mode, message in (
            ("too_many_edge_sources", "violates schema"),
            ("too_many_edge_references", "edge source reference limit"),
        ):
            with self.subTest(mode=mode):
                self.mode[mode] = True
                with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                    self.run_builder()
                self.assertIn(message, stderr.getvalue())
                self.assertEqual(
                    json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
                    {"graphs": [], "schema_version": 1},
                )
                self.assertFalse((self.dist / "graphs").exists())
                self.mode[mode] = False

    def test_graph_label_utf8_and_aggregate_limits_suppress_oversized_projection(self) -> None:
        for mode, message in (
            ("oversized_label", "label exceeds"),
            ("too_many_label_bytes", "total limit"),
            ("oversized_canonical_ref_utf8", "canonical reference"),
            ("oversized_passage_locator_utf8", "passage locator"),
        ):
            with self.subTest(mode=mode):
                self.mode[mode] = True
                with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                    self.run_builder()
                self.assertIn(message, stderr.getvalue())
                self.assertEqual(
                    json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
                    {"graphs": [], "schema_version": 1},
                )
                self.assertFalse((self.dist / "graphs").exists())
                self.mode[mode] = False

    def test_self_hashed_projection_with_invalid_node_shape_is_suppressed(self) -> None:
        self.mode["invalid_graph_shape"] = True
        projection = self.graph_projection("claim-0")
        self.assertEqual(
            projection["graph_sha256"], build_feeds._graph_projection_digest(projection)
        )
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("violates schema", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_self_hashed_projection_with_duplicate_node_ids_is_suppressed(self) -> None:
        self.mode["duplicate_node_id"] = True
        projection = self.graph_projection("claim-0")
        self.assertEqual(
            projection["graph_sha256"], build_feeds._graph_projection_digest(projection)
        )
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("duplicate node IDs", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_self_hashed_projection_with_unbound_projection_id_is_suppressed(self) -> None:
        self.mode["bad_projection_id"] = True
        projection = self.graph_projection("claim-0")
        self.assertEqual(
            projection["graph_sha256"], build_feeds._graph_projection_digest(projection)
        )
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("projection ID does not bind", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_self_hashed_projection_with_duplicate_edge_ids_is_suppressed(self) -> None:
        self.mode["duplicate_edge_id"] = True
        projection = self.graph_projection("claim-0")
        self.assertEqual(
            projection["graph_sha256"], build_feeds._graph_projection_digest(projection)
        )
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("duplicate edge IDs", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_self_hashed_projection_with_self_loop_is_suppressed(self) -> None:
        self.mode["self_loop"] = True
        projection = self.graph_projection("claim-0")
        self.assertEqual(
            projection["graph_sha256"], build_feeds._graph_projection_digest(projection)
        )
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("edge self-loop", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_self_hashed_projection_with_wrong_endpoint_kinds_is_suppressed(self) -> None:
        for edge_kind in (
            "finding_for_claim",
            "passage_supports_premise",
            "formula_uses_atom",
            "inference_source",
            "inference_target",
        ):
            self.mode["wrong_endpoint_kind"] = edge_kind
            projection = self.graph_projection("claim-0")
            self.assertEqual(
                list(build_feeds.GRAPH_PROJECTION_VALIDATOR.iter_errors(projection)),
                [],
            )
            self.assertEqual(
                projection["graph_sha256"], build_feeds._graph_projection_digest(projection)
            )
            with self.subTest(edge_kind=edge_kind):
                with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
                    self.run_builder()
                self.assertIn("invalid endpoint kinds", stderr.getvalue())
                self.assertEqual(
                    json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
                    {"graphs": [], "schema_version": 1},
                )
                self.assertFalse((self.dist / "graphs").exists())

    def test_self_hashed_projection_with_duplicate_claim_node_is_suppressed(self) -> None:
        self.mode["duplicate_claim_node"] = True
        projection = self.graph_projection("claim-0")
        self.assertEqual(
            projection["graph_sha256"], build_feeds._graph_projection_digest(projection)
        )
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("violates schema", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_self_hashed_projection_without_inference_is_suppressed(self) -> None:
        self.mode["missing_inference"] = True
        projection = self.graph_projection("claim-0")
        self.assertEqual(
            projection["graph_sha256"], build_feeds._graph_projection_digest(projection)
        )
        with mock.patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.run_builder()
        self.assertIn("violates schema", stderr.getvalue())
        self.assertEqual(
            json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8")),
            {"graphs": [], "schema_version": 1},
        )
        self.assertFalse((self.dist / "graphs").exists())

    def test_runtime_semantic_gate_repeats_core_schema_constraints(self) -> None:
        duplicate_claim = self.graph_projection("claim-0")
        duplicate_claim["nodes"].append(
            {
                "id": "n_" + "4" * 64,
                "kind": "claim",
                "label": {"en": "Extra claim", "he": "טענה נוספת"},
                "canonical_ref": "claims/finding-a.json#/proposition",
            }
        )
        duplicate_claim["graph_sha256"] = build_feeds._graph_projection_digest(duplicate_claim)

        missing_inference = self.graph_projection("claim-0")
        missing_inference["edges"] = [
            edge for edge in missing_inference["edges"] if edge["kind"] != "inference"
        ]
        missing_inference["graph_sha256"] = build_feeds._graph_projection_digest(missing_inference)

        validator = mock.Mock()
        validator.iter_errors.return_value = []
        for label, projection in (
            ("duplicate claim", duplicate_claim),
            ("missing inference", missing_inference),
        ):
            with self.subTest(label=label):
                with mock.patch.object(build_feeds, "GRAPH_PROJECTION_VALIDATOR", validator):
                    with self.assertRaisesRegex(
                        ValueError, "incomplete claim/finding/inference projection"
                    ):
                        build_feeds._validate_graph_projection(projection, "claim-0")

    def test_check_compares_manifest_and_each_graph_artifact(self) -> None:
        self.run_builder()
        self.run_builder(check=True)
        manifest = json.loads((self.dist / "visualizations.json").read_text(encoding="utf-8"))
        graph_path = self.dist / manifest["graphs"][0]["graph_mermaid_url"].lstrip("/")
        original = graph_path.read_bytes()
        graph_path.write_bytes(original + b"tampered")
        with self.assertRaisesRegex(ValueError, "differs from the deterministic verified graph output"):
            self.run_builder(check=True)


if __name__ == "__main__":
    unittest.main()
