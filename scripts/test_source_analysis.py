from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest


MODULE_PATH = Path(__file__).resolve().parent / "run_source_analysis.py"
SPEC = importlib.util.spec_from_file_location("run_source_analysis", MODULE_PATH)
source_analysis = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(source_analysis)


class SourceAnalysisTests(unittest.TestCase):
    def test_citation_requires_typed_contributor_evidence(self):
        base = {
            "id": "source-a",
            "title": "Fixture source",
            "url": "https://example.invalid/source",
        }
        with self.assertRaisesRegex(ValueError, "typed contributor evidence"):
            source_analysis.citation_for(base)

        untyped = {**base, "author": "Unknown account"}
        with self.assertRaisesRegex(ValueError, "typed contributors"):
            source_analysis.citation_for(untyped)

        contributor = {
            "name": "CMS account",
            "role": "unknown",
            "entity_kind": "system",
            "evidence_url": "https://example.invalid/source",
            "byline_evidence": "Observed only in the publisher's feed.",
            "state": "feed_observed",
        }
        normalized = source_analysis.citation_for({
            **base,
            "queue_source_id": "3065",
            "contributors": [contributor],
        })
        self.assertEqual(normalized["contributors"], [contributor])
        self.assertEqual(normalized["queue_source_id"], "3065")
        provider = {**contributor, "role": "source_text_provider"}
        self.assertEqual(
            source_analysis.citation_for({**base, "contributors": [provider]})["contributors"],
            [provider],
        )
        with self.assertRaisesRegex(ValueError, "stable queue source ID"):
            source_analysis.citation_for({
                **base,
                "queue_source_id": "not a source id",
                "contributors": [contributor],
            })
        with self.assertRaisesRegex(ValueError, "stable queue source ID"):
            source_analysis.citation_for({
                **base,
                "queue_source_id": None,
                "contributors": [contributor],
            })

    def test_json_readers_reject_duplicate_object_keys(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "duplicate.json"
            path.write_text('{"id":"first","id":"second"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "could not read valid JSON"):
                source_analysis.read_json(path)

        with self.assertRaisesRegex(ValueError, "duplicate JSON object key"):
            source_analysis.parse_json_without_duplicate_keys('{"id":"first","id":"second"}')

    def test_runner_rejects_traversal_finding_id_before_reading_or_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            root = parent / "audit"
            claims = root / "claims"
            claims.mkdir(parents=True)
            outside = parent / "outside.json"
            outside.write_text('{"id":"outside","finding_id":"outside"}', encoding="utf-8")
            (root / "audit.json").write_text(
                json.dumps({
                    "material_claim_inventory_complete": True,
                    "findings": [{"id": "../../outside"}],
                }),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "invalid canonical ID"):
                source_analysis.run(root, parent / "unused-adapter", None, [], 1)
            self.assertEqual(outside.read_text(encoding="utf-8"), '{"id":"outside","finding_id":"outside"}')

    def test_runner_rejects_symlinked_claim_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            root = parent / "audit"
            claims = root / "claims"
            claims.mkdir(parents=True)
            outside = parent / "claim.json"
            outside.write_text('{"id":"finding-a","finding_id":"finding-a"}', encoding="utf-8")
            (claims / "finding-a.json").symlink_to(outside)
            (root / "audit.json").write_text(
                json.dumps({
                    "material_claim_inventory_complete": True,
                    "findings": [{"id": "finding-a"}],
                }),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "claim file must not be a symbolic link"):
                source_analysis.run(root, parent / "unused-adapter", None, [], 1)

    def test_temperature_milli_must_be_an_integer_zero(self):
        digest = "a" * 64
        result = {
            "engine_id": "fixture",
            "engine_version": "1",
            "approval_id": "fixture-approval",
            "model_id": "fixture-model",
            "model_sha256": digest,
            "prompt_sha256": digest,
            "runtime_toolchain_sha256": digest,
            "evaluation_record_sha256": digest,
            "deterministic_decode": True,
            "temperature_milli": False,
            "seed": 0,
            "completed_at": "2026-12-22T10:00:00Z",
            "mappings": [],
            "formalizations": [],
            "atom_formalizations": [],
        }
        with self.assertRaisesRegex(ValueError, "zero temperature"):
            source_analysis.validate_adapter_result(result, [], [], [])

    def test_resource_limits_reject_boolean_integers(self):
        with self.assertRaisesRegex(ValueError, "timeout"):
            source_analysis.execute_adapter_snapshot(b"adapter", 0o755, [], b"", True)
        with self.assertRaisesRegex(ValueError, "output limit"):
            source_analysis.execute_adapter_snapshot(b"adapter", 0o755, [], b"", 1, max_output=False)

    def test_adapter_digest_must_match_and_snapshot_bytes_are_executed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adapter = root / "adapter.py"
            descriptor = root / "descriptor.json"
            adapter.write_bytes(b"#!/usr/bin/env python3\nprint('adapter')\n")
            descriptor.write_bytes(b'{"image":"sha256:fixture"}\n')

            with self.assertRaisesRegex(ValueError, "byte-identical"):
                source_analysis.snapshot_adapter(adapter, descriptor)

            snapshot, adapter_sha256 = source_analysis.snapshot_adapter(adapter, adapter)
            adapter.write_bytes(b"#!/usr/bin/env python3\nprint('tampered')\n")
            completed = source_analysis.execute_adapter_snapshot(
                snapshot,
                0o755,
                [],
                b"",
                10,
            )
            self.assertEqual(completed.returncode, 0)
            self.assertIn(b"adapter", completed.stdout)
            self.assertNotIn(b"tampered", completed.stdout)
            self.assertEqual(adapter_sha256, source_analysis.digest_bytes(snapshot))

    def test_adapter_cannot_mutate_its_sealed_execution_snapshot(self):
        with tempfile.TemporaryDirectory() as temporary:
            adapter = Path(temporary) / "adapter.py"
            adapter.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "fd = os.open(sys.argv[0], os.O_RDWR)\n"
                "try:\n"
                "    os.pwrite(fd, b'changed', 0)\n"
                "except OSError:\n"
                "    print('sealed')\n"
                "else:\n"
                "    print('mutable')\n"
                "    raise SystemExit(7)\n"
                "try:\n"
                "    os.ftruncate(fd, 0)\n"
                "except OSError:\n"
                "    pass\n"
                "else:\n"
                "    raise SystemExit(8)\n",
                encoding="utf-8",
            )
            adapter.chmod(0o755)
            snapshot, _ = source_analysis.snapshot_adapter(adapter, None)
            completed = source_analysis.execute_adapter_snapshot(
                snapshot,
                adapter.stat().st_mode,
                [],
                b"",
                10,
            )
            self.assertEqual(completed.returncode, 0)
            self.assertEqual(completed.stdout.strip(), b"sealed")

    def test_adapter_output_limit_is_enforced_while_streaming(self):
        with tempfile.TemporaryDirectory() as temporary:
            adapter = Path(temporary) / "adapter.py"
            adapter.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\n"
                "sys.stdout.write('x' * 4096)\n",
                encoding="utf-8",
            )
            adapter.chmod(0o755)
            snapshot, _ = source_analysis.snapshot_adapter(adapter, None)
            with self.assertRaisesRegex(ValueError, "exceeds the 1024-byte limit"):
                source_analysis.execute_adapter_snapshot(
                    snapshot,
                    adapter.stat().st_mode,
                    [],
                    b"",
                    10,
                    max_output=1024,
                )

    def test_adapter_timeout_kills_descendants_holding_output_pipe(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            adapter = root / "adapter.py"
            child_pid_path = root / "child.pid"
            adapter.write_text(
                "#!/usr/bin/env python3\n"
                "from pathlib import Path\n"
                "import subprocess, sys\n"
                "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                "Path(sys.argv[1]).write_text(str(child.pid), encoding='ascii')\n",
                encoding="utf-8",
            )
            adapter.chmod(0o755)
            snapshot, _ = source_analysis.snapshot_adapter(adapter, None)
            with self.assertRaisesRegex(ValueError, "timed out after 1 seconds"):
                source_analysis.execute_adapter_snapshot(
                    snapshot,
                    adapter.stat().st_mode,
                    [str(child_pid_path)],
                    b"",
                    1,
                )

            child_pid = int(child_pid_path.read_text(encoding="ascii"))
            for _ in range(50):
                try:
                    state = Path(f"/proc/{child_pid}/stat").read_text(encoding="ascii").rsplit(")", 1)[1].split()[0]
                except (FileNotFoundError, ProcessLookupError):
                    break
                if state == "Z":
                    break
                time.sleep(0.02)
            else:
                self.fail(f"adapter descendant {child_pid} remained running after timeout")

    def test_runner_binds_atom_meaning_occurrences_and_adapter_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            claims = root / "claims"
            claims.mkdir()
            quote = "The library opens on Monday."
            formula = {"op": "atom", "id": 0, "modality": "factual"}
            claim = {
                "schema_version": 6,
                "id": "library-claim",
                "finding_id": "library-finding",
                "proposition": {"en": "The library opens Monday.", "he": "הספרייה פתוחה ביום שני."},
                "conclusion": formula,
                "proposition_formalization": {
                    "assessment": "ambiguous",
                    "rationale": {"en": "Pending", "he": "טרם נבדק"},
                    "uncertainty": [{"en": "Pending", "he": "טרם נבדק"}],
                },
                "atom_formalizations": [{
                    "id": 0,
                    "modality": "factual",
                    "meaning": {"en": "The library opens Monday.", "he": "הספרייה פתוחה ביום שני."},
                    "assessment": "ambiguous",
                    "rationale": {"en": "Pending", "he": "טרם נבדק"},
                    "uncertainty": [{"en": "Pending", "he": "טרם נבדק"}],
                }],
                "premises": [{
                    "id": "source-premise",
                    "statement": {"en": "The source states Monday opening.", "he": "המקור מציין פתיחה ביום שני."},
                    "formula": formula,
                    "source_ids": ["source-a"],
                    "source_mappings": [{
                        "source_id": "source-a",
                        "locator": "paragraph 1",
                        "language": "english",
                        "quoted_text": quote,
                        "quoted_text_sha256": source_analysis.digest_bytes(quote.encode("utf-8")),
                        "assessment": "ambiguous",
                        "rationale": {"en": "Pending", "he": "טרם נבדק"},
                        "uncertainty": [{"en": "Pending", "he": "טרם נבדק"}],
                    }],
                    "role": "explicit_source_statement",
                    "layer": "auditor_assumption",
                }],
                "argument_chain": [],
                "lean_check": {"solution_source": "claims/library-finding.lean"},
            }
            audit = {
                "schema_version": 5,
                "id": "library-audit",
                "published_at": "2026-12-22T11:00:00Z",
                "material_claim_inventory_complete": True,
                "findings": [{"id": "library-finding"}],
                "sources": [{
                    "id": "source-a",
                    "title": "Fixture source",
                    "url": "https://example.invalid/source",
                    "queue_source_id": "3065",
                    "contributors": [{
                        "name": "Fixture institution",
                        "role": "author",
                        "entity_kind": "institution",
                        "evidence_url": "https://example.invalid/source",
                        "byline_evidence": "TEST FIXTURE ONLY; synthetic institution credit.",
                        "state": "unverified",
                    }],
                }],
            }
            (root / "audit.json").write_text(json.dumps(audit), encoding="utf-8")
            claim_path = claims / "library-finding.json"
            claim_path.write_text(json.dumps(claim), encoding="utf-8")
            expected_request = {
                "schema_version": 4,
                "mappings": source_analysis.build_request(audit, [claim]),
                "formalizations": source_analysis.build_formalization_request([claim]),
                "atom_formalizations": source_analysis.build_atom_formalization_request([claim]),
            }
            self.assertEqual(
                expected_request["mappings"][0]["source"]["contributors"],
                audit["sources"][0]["contributors"],
            )
            self.assertEqual(expected_request["mappings"][0]["source"]["queue_source_id"], "3065")
            changed_attribution = json.loads(json.dumps(audit))
            changed_attribution["sources"][0]["contributors"][0]["name"] = "Changed fixture credit"
            changed_request = {
                "schema_version": 4,
                "mappings": source_analysis.build_request(changed_attribution, [claim]),
                "formalizations": source_analysis.build_formalization_request([claim]),
                "atom_formalizations": source_analysis.build_atom_formalization_request([claim]),
            }
            self.assertNotEqual(
                source_analysis.canonical_digest(expected_request),
                source_analysis.canonical_digest(changed_request),
            )
            changed_queue_identity = json.loads(json.dumps(audit))
            changed_queue_identity["sources"][0]["queue_source_id"] = "3066"
            changed_queue_request = {
                "schema_version": 4,
                "mappings": source_analysis.build_request(changed_queue_identity, [claim]),
                "formalizations": source_analysis.build_formalization_request([claim]),
                "atom_formalizations": source_analysis.build_atom_formalization_request([claim]),
            }
            self.assertNotEqual(
                source_analysis.canonical_digest(expected_request),
                source_analysis.canonical_digest(changed_queue_request),
            )
            duplicate_queue_id = json.loads(json.dumps(audit))
            duplicate_source = json.loads(json.dumps(audit["sources"][0]))
            duplicate_source["id"] = "source-b"
            duplicate_queue_id["sources"].append(duplicate_source)
            with self.assertRaisesRegex(ValueError, "repeat a queue source ID"):
                source_analysis.build_request(duplicate_queue_id, [claim])

            adapter = root / "adapter.py"
            adapter.write_text(
                "#!/usr/bin/env python3\n"
                "import json, sys\n"
                "request = json.load(sys.stdin)\n"
                "reason = {'en': 'The mapped statement matches the formula atom.', 'he': 'האמירה שמופה מתאימה לאטום בנוסחה.'}\n"
                "ok = {'assessment': 'supported', 'rationale': reason, 'uncertainty': []}\n"
                "result = {'engine_id': 'fixture', 'engine_version': '1', 'approval_id': 'fixture-approval', 'model_id': 'no-model', 'model_sha256': '" + "a" * 64 + "', 'prompt_sha256': '" + "b" * 64 + "', 'runtime_toolchain_sha256': '" + "c" * 64 + "', 'evaluation_record_sha256': '" + "d" * 64 + "', 'deterministic_decode': True, 'temperature_milli': 0, 'seed': 0, 'completed_at': '2026-12-22T10:00:00Z',\n"
                "'mappings': [{k: row[k] for k in ('claim_id','premise_id','source_id','locator')} | ok for row in request['mappings']],\n"
                "'formalizations': [{'claim_id': row['claim_id']} | ok for row in request['formalizations']],\n"
                "'atom_formalizations': [{'claim_id': row['claim_id'], 'atom_id': row['atom_id'], 'modality': row['modality']} | ok for row in request['atom_formalizations']]}\n"
                "print(json.dumps(result, ensure_ascii=False))\n",
                encoding="utf-8",
            )
            adapter.chmod(0o755)

            source_analysis.run(root, adapter, adapter, [], 30)

            written_audit = source_analysis.read_json(root / "audit.json")
            written_claim = source_analysis.read_json(claim_path)
            self.assertEqual(written_audit["schema_version"], 6)
            self.assertEqual(written_audit["sources"][0]["contributors"][0]["role"], "author")
            self.assertEqual(written_audit["sources"][0]["queue_source_id"], "3065")
            self.assertEqual(written_claim["schema_version"], 6)
            self.assertEqual(written_claim["atom_formalizations"][0]["assessment"], "supported")
            self.assertEqual(written_claim["atom_formalizations"][0]["uncertainty"], [])
            self.assertEqual(
                written_audit["source_analysis"]["input_sha256"],
                source_analysis.canonical_digest(expected_request),
            )
            expected_output = {
                "schema_version": 4,
                "mappings": source_analysis.analysis_output_rows([written_claim]),
                "formalizations": source_analysis.formalization_output_rows([written_claim]),
                "atom_formalizations": source_analysis.atom_formalization_output_rows([written_claim]),
            }
            self.assertEqual(
                written_audit["source_analysis"]["output_sha256"],
                source_analysis.canonical_digest(expected_output),
            )
            request_rows = source_analysis.build_atom_formalization_request([written_claim])
            self.assertEqual(request_rows[0]["premise_ids"], ["source-premise"])
            self.assertTrue(request_rows[0]["occurs_in_conclusion"])

    def test_atom_request_rejects_missing_formula_definition(self):
        claim = {
            "id": "claim-a",
            "conclusion": {"op": "atom", "id": 4, "modality": "factual"},
            "premises": [],
            "atom_formalizations": [],
        }
        with self.assertRaisesRegex(ValueError, "do not cover exactly"):
            source_analysis.build_atom_formalization_request([claim])


if __name__ == "__main__":
    unittest.main()
