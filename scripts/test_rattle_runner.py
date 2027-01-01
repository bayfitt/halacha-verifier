"""Synthetic regression tests for the fail-closed Rattle input runner.

These tests exercise snapshot plumbing with a fake Rattle executable. They do
not validate the Rattle compiler or the HSA AnTT proof.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
RUNNER = REPO_ROOT / "formal/rattle/verify.sh"


FAKE_RATTLE = r"""#!/usr/bin/env python3
import hashlib
import json
import os
from pathlib import Path
import sys

stage = sys.argv[1]
args = sys.argv[2:]

def need(condition, message):
    if not condition:
        raise SystemExit(message)

def row_hash(root, paths):
    digest = hashlib.sha256()
    digest.update((len(paths) + sum((root / path).stat().st_size for path in paths)).to_bytes(8, "little"))
    for path in paths:
        digest.update((root / path).read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()

manifest_arg = args[args.index("--logic-hashes") + 1]
need("--untracked" not in args, "Rattle was asked to skip input provenance")
manifest_path = Path(manifest_arg)
live_manifest = Path(os.environ["FAKE_LIVE_MANIFEST"])
need(manifest_path != live_manifest, "Rattle got the live manifest path")
manifest_bytes = manifest_path.read_bytes()
rows = [line.split(" ") for line in manifest_bytes.decode().splitlines()]
logic_args = [args[index + 1] for index, value in enumerate(args[:-1]) if value == "--logic"]
need(len(rows) == 42 and len(logic_args) == 42, "Rattle did not receive all 42 logic roots")
need([row[0] for row in rows] == [value.split("=", 1)[0] for value in logic_args], "logic root order changed")
for row, value in zip(rows, logic_args):
    name, expected, *paths = row
    observed_name, observed_root = value.split("=", 1)
    need(name == observed_name, "logic root name mismatch")
    root = Path(observed_root)
    need(root.is_dir(), f"logic snapshot missing for {name}")
    need(all(not (root / path).is_symlink() for path in paths), f"Rattle received a symlinked source snapshot for {name}")
    need(row_hash(root, paths) == expected, f"logic snapshot hash mismatch for {name}")

if stage in ("contracts", "theorem"):
    rattle_source = Path(args[-1])
    need(rattle_source.parent.name == "hsa-inputs", "Rattle got a live .rt source path")
    need(hashlib.sha256(rattle_source.read_bytes()).hexdigest() == os.environ["FAKE_RATTLE_SOURCE_SHA256"], "Rattle .rt snapshot hash mismatch")
if stage == "theorem":
    antt_arg = args[args.index("--antt") + 1]
    _, antt_path = antt_arg.split("=", 1)
    antt_source = Path(antt_path)
    need(antt_source.parent.name == "hsa-inputs", "Rattle got a live .antt proof path")
    need(hashlib.sha256(antt_source.read_bytes()).hexdigest() == os.environ["FAKE_ANTT_PROOF_SHA256"], "Rattle .antt snapshot hash mismatch")

with Path(os.environ["FAKE_CALL_LOG"]).open("a", encoding="utf-8") as log:
    log.write(json.dumps({"stage": stage, "logic_hashes": str(manifest_path), "proof_path": args[-1] if stage in ("contracts", "theorem") else None}) + "\n")

if os.environ.get("FAKE_FAIL_STAGE") == stage:
    raise SystemExit(f"injected fake failure at {stage}")

if os.environ.get("FAKE_SKIP_OUTPUT_STAGE") == stage:
    raise SystemExit(0)

if stage == "logic":
    live_manifest.write_bytes(live_manifest.read_bytes() + b"tampered\n")
    live_root = Path(os.environ["FAKE_LIVE_ROOT"])
    live_root.write_bytes(live_root.read_bytes() + b"tampered\n")
    for relative in ("formal/rattle/src/library_gap.rt", "formal/rattle/proofs/Lib.antt"):
        source = Path(os.environ["FAKE_PROJECT_ROOT"]) / relative
        source.write_bytes(source.read_bytes() + b"\n// tampered after snapshot\n")

output = Path(args[args.index("--output") + 1])
if stage == "logic":
    output.mkdir()
    (output / "libraries").write_text("fake checked libraries\n", encoding="utf-8")
else:
    output.write_text(f"fake {stage} output\n", encoding="utf-8")
"""


def runner_constants() -> tuple[list[tuple[str, str]], dict[str, str]]:
    source = RUNNER.read_text(encoding="utf-8")
    roots_match = re.search(
        r"^EXPECTED = (\[.*?^\])\s*$", source, re.MULTILINE | re.DOTALL
    )
    pins_match = re.search(
        r"^EXPECTED_HSA_INPUTS = (\{.*?^\})\s*$",
        source,
        re.MULTILINE | re.DOTALL,
    )
    if roots_match is None or pins_match is None:
        raise AssertionError("runner mapping or HSA input pins could not be parsed")
    roots = ast.literal_eval(roots_match.group(1))
    pins = ast.literal_eval(pins_match.group(1))
    if len(roots) != 42 or len(pins) != 2:
        raise AssertionError("runner no longer declares the reviewed fixture shape")
    return roots, pins


def runner_binary_pin() -> str:
    source = RUNNER.read_text(encoding="utf-8")
    match = re.search(
        r"^EXPECTED_RATTLE_BINARY_SHA256='([0-9a-f]{64})'$", source, re.MULTILINE
    )
    if match is None:
        raise AssertionError("runner Rattle binary pin could not be parsed")
    return match.group(1)


def manifest_row(root: Path, name: str, relative_path: str) -> str:
    data = (root / relative_path).read_bytes()
    digest = hashlib.sha256()
    digest.update((1 + len(data)).to_bytes(8, "little"))
    digest.update(data)
    digest.update(b"\0")
    return f"{name} {digest.hexdigest()} {relative_path}\n"


class RattleRunnerFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="hsa-rattle-fixture-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.roots, self.pins = runner_constants()

    def build_fixture(
        self,
        label: str,
        corrupt_input: str | None = None,
        min_tmp_free_bytes: int | None = None,
    ) -> dict[str, Path]:
        project = self.base / label / "project"
        hsa = project / "formal/rattle"
        (hsa / "src").mkdir(parents=True)
        (hsa / "proofs").mkdir()
        shutil.copy2(RUNNER, hsa / "verify.sh")
        shutil.copy2(REPO_ROOT / "formal/rattle/src/library_gap.rt", hsa / "src/library_gap.rt")
        shutil.copy2(REPO_ROOT / "formal/rattle/proofs/Lib.antt", hsa / "proofs/Lib.antt")
        if corrupt_input is not None:
            input_path = hsa / ("src" if corrupt_input.endswith(".rt") else "proofs") / corrupt_input
            with input_path.open("ab") as source:
                source.write(b"\n// wrong reviewed pin\n")

        rattle_root = self.base / label / "rattle"
        (rattle_root / "bazel").mkdir(parents=True)
        (rattle_root / "logic/linux/table").mkdir(parents=True)
        (rattle_root / "bazel/BUILD.bazel").write_text("# fixture\n", encoding="utf-8")
        (rattle_root / "MODULE.bazel").write_text("module(name = \"fixture\")\n", encoding="utf-8")
        (rattle_root / "logic/linux/table/call_table.bzl").write_text("# fixture\n", encoding="utf-8")

        call_table = rattle_root / "bazel-rattle/external/fixture_call_table"
        call_table.mkdir(parents=True)
        (call_table / "BUILD.bazel").write_text(
            'antt_library(name = "table", folder = "src")\nproject = "project.json"\n',
            encoding="utf-8",
        )
        (call_table / "project.json").write_text("{}\n", encoding="utf-8")

        rows: list[str] = []
        live_roots: dict[str, Path] = {}
        for name, root_spec in self.roots:
            if root_spec == "@call_table":
                source_root = call_table / "src"
            else:
                source_root = rattle_root / root_spec
            source_root.mkdir(parents=True, exist_ok=True)
            relative_path = f"{name}.antt"
            (source_root / relative_path).write_text(f"-- fixture root {name}\n", encoding="utf-8")
            rows.append(manifest_row(source_root, name, relative_path))
            live_roots[name] = source_root / relative_path

        manifest = rattle_root / "bazel-bin/bazel/linux_logic.hashes"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("".join(rows), encoding="utf-8")

        fake_rattle = self.base / label / "fake-rattle"
        fake_rattle.parent.mkdir(parents=True, exist_ok=True)
        fake_rattle.write_text(textwrap.dedent(FAKE_RATTLE), encoding="utf-8")
        fake_rattle.chmod(0o755)
        runner_copy = hsa / "verify.sh"
        runner_source = runner_copy.read_text(encoding="utf-8")
        fake_rattle_sha256 = hashlib.sha256(fake_rattle.read_bytes()).hexdigest()
        runner_source, pin_replacements = re.subn(
            r"^EXPECTED_RATTLE_BINARY_SHA256='[0-9a-f]{64}'$",
            f"EXPECTED_RATTLE_BINARY_SHA256='{fake_rattle_sha256}'",
            runner_source,
            count=1,
            flags=re.MULTILINE,
        )
        if pin_replacements != 1:
            raise AssertionError("fixture runner did not contain one reviewed Rattle pin")
        if min_tmp_free_bytes is not None:
            runner_source, free_space_replacements = re.subn(
                r"^RATTLE_MIN_TMP_FREE_BYTES=\d+$",
                f"RATTLE_MIN_TMP_FREE_BYTES={min_tmp_free_bytes}",
                runner_source,
                count=1,
                flags=re.MULTILINE,
            )
            if free_space_replacements != 1:
                raise AssertionError("fixture runner did not contain one temp-space threshold")
        runner_copy.write_text(runner_source, encoding="utf-8")
        return {
            "project": project,
            "rattle_root": rattle_root,
            "manifest": manifest,
            "live_root": live_roots[self.roots[0][0]],
            "fake_rattle": fake_rattle,
            "hsa": hsa,
        }

    def run_fixture(
        self,
        fixture: dict[str, Path],
        label: str,
        fail_stage: str | None = None,
        skip_output_stage: str | None = None,
        rattle_bin: str | Path | None = None,
        keep_output: bool = False,
    ) -> tuple[subprocess.CompletedProcess[str], Path]:
        calls = self.base / label / "calls.jsonl"
        temporary = self.base / label / "tmp"
        temporary.mkdir(parents=True)
        environment = os.environ.copy()
        environment.update(
            {
                "TMPDIR": str(temporary),
                "RATTLE_ROOT": str(fixture["rattle_root"]),
                "RATTLE_LOGIC_HASHES": str(fixture["manifest"]),
                "RATTLE_BIN": str(rattle_bin or fixture["fake_rattle"]),
                "FAKE_CALL_LOG": str(calls),
                "FAKE_PROJECT_ROOT": str(fixture["project"]),
                "FAKE_LIVE_MANIFEST": str(fixture["manifest"]),
                "FAKE_LIVE_ROOT": str(fixture["live_root"]),
                "FAKE_RATTLE_SOURCE_SHA256": self.pins["library_gap.rt"],
                "FAKE_ANTT_PROOF_SHA256": self.pins["Lib.antt"],
                "RATTLE_KEEP_OUTPUT": "1" if keep_output else "0",
            }
        )
        environment["PATH"] = (
            f"{fixture['fake_rattle'].parent}{os.pathsep}{environment.get('PATH', '')}"
        )
        if fail_stage is not None:
            environment["FAKE_FAIL_STAGE"] = fail_stage
        if skip_output_stage is not None:
            environment["FAKE_SKIP_OUTPUT_STAGE"] = skip_output_stage
        result = subprocess.run(
            ["bash", str(fixture["hsa"] / "verify.sh")],
            cwd=fixture["project"],
            env=environment,
            text=True,
            capture_output=True,
            timeout=60,
            check=False,
        )
        return result, calls

    def assert_scratch_removed(self, label: str) -> None:
        temporary = self.base / label / "tmp"
        self.assertFalse(
            any(temporary.glob("hsa-rattle.*")),
            "the runner must remove its private scratch tree unless retention was requested",
        )

    def test_rattle_binary_pin_matches_receipt_adapter_and_schema(self) -> None:
        shell_pin = runner_binary_pin()
        rust_source = (REPO_ROOT / "src/rattle_receipt.rs").read_text(encoding="utf-8")
        rust_match = re.search(
            r'const EXPECTED_RATTLE_BINARY_SHA256: &str =\s*"([0-9a-f]{64})";',
            rust_source,
        )
        self.assertIsNotNone(rust_match, "receipt adapter Rattle pin could not be parsed")
        assert rust_match is not None
        self.assertEqual(shell_pin, rust_match.group(1))

        schema = json.loads(
            (REPO_ROOT / "schema/rattle-receipt-v1.schema.json").read_text(
                encoding="utf-8"
            )
        )
        schema_pin = schema["properties"]["toolchain"]["properties"]["binary_sha256"][
            "const"
        ]
        self.assertEqual(shell_pin, schema_pin)

    def test_runner_byte_pin_matches_receipt_adapter_and_schema(self) -> None:
        actual_runner_sha256 = hashlib.sha256(RUNNER.read_bytes()).hexdigest()
        rust_source = (REPO_ROOT / "src/rattle_receipt.rs").read_text(encoding="utf-8")
        rust_match = re.search(
            r'const EXPECTED_RUNNER_SHA256: &str =\s*"([0-9a-f]{64})";', rust_source
        )
        self.assertIsNotNone(rust_match, "receipt adapter runner pin could not be parsed")
        assert rust_match is not None
        self.assertEqual(actual_runner_sha256, rust_match.group(1))

        schema = json.loads(
            (REPO_ROOT / "schema/rattle-receipt-v1.schema.json").read_text(
                encoding="utf-8"
            )
        )
        runner_schema_entry = next(
            row["contains"]
            for row in schema["properties"]["rattle_source_files"]["allOf"]
            if row["contains"]["properties"]["path"].get("const")
            == "formal/rattle/verify.sh"
        )
        schema_pin = runner_schema_entry["properties"]["sha256"]["const"]
        self.assertEqual(actual_runner_sha256, schema_pin)

    def test_bare_rattle_name_resolves_through_path(self) -> None:
        fixture = self.build_fixture("bare-rattle-name")

        result, calls = self.run_fixture(
            fixture, "bare-rattle-name", rattle_bin=fixture["fake_rattle"].name
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RATTLE_RESULT=PASS", result.stdout)
        self.assertRegex(result.stdout, r"RATTLE_VERDICT_SHA256=[0-9a-f]{64}")
        self.assertEqual(len(calls.read_text(encoding="utf-8").splitlines()), 5)
        self.assert_scratch_removed("bare-rattle-name")

    def test_requested_output_retention_keeps_verdict_for_receipt_consumer(self) -> None:
        fixture = self.build_fixture("keep-output")

        result, _calls = self.run_fixture(fixture, "keep-output", keep_output=True)

        self.assertEqual(result.returncode, 0, result.stderr)
        verdict_lines = [
            line.removeprefix("RATTLE_VERDICT=")
            for line in result.stdout.splitlines()
            if line.startswith("RATTLE_VERDICT=")
        ]
        self.assertEqual(len(verdict_lines), 1)
        verdict = Path(verdict_lines[0])
        self.assertTrue(verdict.is_file())
        self.assertTrue(verdict.stat().st_size > 0)

    def test_wrong_rattle_binary_fails_before_any_stage(self) -> None:
        fixture = self.build_fixture("wrong-rattle-binary")
        wrong_rattle = fixture["fake_rattle"].parent / "wrong-rattle"
        wrong_rattle.write_text("#!/bin/sh\necho should-not-run\n", encoding="utf-8")
        wrong_rattle.chmod(0o755)

        result, calls = self.run_fixture(
            fixture, "wrong-rattle-binary", rattle_bin=wrong_rattle
        )

        self.assertEqual(result.returncode, 2)
        self.assertIn("RATTLE_INPUT_ERROR=Rattle executable SHA-256 mismatch", result.stderr)
        self.assertNotIn("RATTLE_RESULT=PASS", result.stdout)
        self.assertFalse(calls.exists(), "a mismatched compiler must fail before any stage runs")

    def test_insufficient_temp_space_fails_before_any_rattle_stage(self) -> None:
        fixture = self.build_fixture(
            "insufficient-temp-space", min_tmp_free_bytes=999_999_999_999
        )

        result, calls = self.run_fixture(fixture, "insufficient-temp-space")

        self.assertEqual(result.returncode, 2)
        self.assertIn("RATTLE_INPUT_ERROR=temporary space preflight failed", result.stderr)
        self.assertFalse(calls.exists(), "the temp-space preflight must run before Rattle")
        self.assert_scratch_removed("insufficient-temp-space")

    def test_snapshots_survive_mutation_of_live_inputs_across_all_stages(self) -> None:
        fixture = self.build_fixture("success")
        result, calls = self.run_fixture(fixture, "success")

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("RATTLE_RESULT=PASS", result.stdout)
        observed = [json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([call["stage"] for call in observed], ["logic", "contracts", "theorem", "typing", "verdict"])
        self.assertEqual(len({call["logic_hashes"] for call in observed}), 1)
        self.assertTrue(all("/hsa-inputs/" in (call["proof_path"] or "") for call in observed if call["proof_path"]))
        self.assertIn(b"tampered", fixture["manifest"].read_bytes())
        self.assertIn(b"tampered", fixture["live_root"].read_bytes())
        self.assertIn(b"tampered", (fixture["hsa"] / "src/library_gap.rt").read_bytes())
        self.assertIn(b"tampered", (fixture["hsa"] / "proofs/Lib.antt").read_bytes())

    def test_wrong_hsa_source_or_proof_pin_fails_before_rattle_runs(self) -> None:
        for index, input_name in enumerate(("library_gap.rt", "Lib.antt")):
            with self.subTest(input=input_name):
                label = f"wrong-pin-{index}"
                fixture = self.build_fixture(label, corrupt_input=input_name)
                result, calls = self.run_fixture(fixture, label)

                self.assertNotEqual(result.returncode, 0)
                self.assertIn("HSA Rattle input does not match its reviewed SHA-256", result.stderr)
                self.assertFalse(calls.exists(), "fake Rattle must not run after a wrong HSA input pin")

    def test_changed_live_logic_root_fails_preflight_before_rattle_runs(self) -> None:
        fixture = self.build_fixture("changed-root")
        with fixture["live_root"].open("ab") as source:
            source.write(b"mutated after manifest generation\n")

        result, calls = self.run_fixture(fixture, "changed-root")

        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("RATTLE_RESULT=PASS", result.stdout)
        self.assertFalse(calls.exists(), "fake Rattle must not run after a stale root hash")

    def test_in_tree_logic_module_symlink_is_materialized_before_rattle(self) -> None:
        fixture = self.build_fixture("safe-antt-symlink")
        name, root_spec = self.roots[0]
        link = fixture["rattle_root"] / root_spec / f"{name}.antt"
        target = fixture["rattle_root"].parent / "antt/third_party" / f"{name}.antt"
        target.parent.mkdir(parents=True)
        target.write_text("-- reviewed in-tree logic dependency\n", encoding="utf-8")
        link.unlink()
        link.symlink_to(target)
        manifest_lines = fixture["manifest"].read_text(encoding="utf-8").splitlines(keepends=True)
        manifest_lines[0] = manifest_row(link.parent, name, link.name)
        fixture["manifest"].write_text("".join(manifest_lines), encoding="utf-8")

        result, calls = self.run_fixture(fixture, "safe-antt-symlink")

        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("RATTLE_RESULT=PASS", result.stdout)
        self.assertEqual(len(calls.read_text(encoding="utf-8").splitlines()), 5)

    def test_logic_module_symlink_escaping_checkout_fails_before_rattle(self) -> None:
        fixture = self.build_fixture("escaping-antt-symlink")
        name, root_spec = self.roots[0]
        link = fixture["rattle_root"] / root_spec / f"{name}.antt"
        target = fixture["rattle_root"].parent.parent / "outside-antt" / f"{name}.antt"
        target.parent.mkdir()
        target.write_text("-- outside the AnTT checkout\n", encoding="utf-8")
        link.unlink()
        link.symlink_to(target)
        manifest_lines = fixture["manifest"].read_text(encoding="utf-8").splitlines(keepends=True)
        manifest_lines[0] = manifest_row(link.parent, name, link.name)
        fixture["manifest"].write_text("".join(manifest_lines), encoding="utf-8")

        result, calls = self.run_fixture(fixture, "escaping-antt-symlink")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("logic source symlink escapes the Rattle workspace checkout", result.stderr)
        self.assertFalse(calls.exists(), "fake Rattle must not run for an escaping source symlink")

    def test_mapped_root_symlink_escaping_checkout_fails_before_rattle(self) -> None:
        fixture = self.build_fixture("escaping-root-symlink")
        name, root_spec = self.roots[0]
        mapped_root = fixture["rattle_root"] / root_spec
        target = fixture["rattle_root"].parent.parent / "outside-logic-root"
        shutil.rmtree(mapped_root)
        target.mkdir()
        (target / f"{name}.antt").write_text("-- outside the Rattle checkout\n", encoding="utf-8")
        mapped_root.symlink_to(target, target_is_directory=True)
        manifest_lines = fixture["manifest"].read_text(encoding="utf-8").splitlines(keepends=True)
        manifest_lines[0] = manifest_row(target, name, f"{name}.antt")
        fixture["manifest"].write_text("".join(manifest_lines), encoding="utf-8")

        result, calls = self.run_fixture(fixture, "escaping-root-symlink")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("mapped root escapes the Rattle workspace checkout", result.stderr)
        self.assertFalse(calls.exists(), "fake Rattle must not run for an escaping mapped-root symlink")

    def test_generated_call_table_repository_symlink_escape_fails_before_rattle(self) -> None:
        fixture = self.build_fixture("escaping-call-table-repository")
        call_table = fixture["rattle_root"] / "bazel-rattle/external/fixture_call_table"
        target = fixture["rattle_root"].parent.parent / "outside-call-table"
        shutil.move(call_table, target)
        call_table.symlink_to(target, target_is_directory=True)

        result, calls = self.run_fixture(fixture, "escaping-call-table-repository")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("generated @call_table repository escapes Bazel's external repository roots", result.stderr)
        self.assertFalse(calls.exists(), "fake Rattle must not run for an escaping generated repository symlink")

    def test_generated_call_table_repository_in_bazel_output_base_is_accepted(self) -> None:
        fixture = self.build_fixture("bazel-output-base-call-table")
        bazel_workspace = fixture["rattle_root"] / "bazel-rattle"
        workspace_target = fixture["rattle_root"].parent / "bazel-output" / "execroot" / "_main"
        workspace_target.parent.mkdir(parents=True)
        shutil.move(bazel_workspace, workspace_target)
        bazel_workspace.symlink_to(workspace_target, target_is_directory=True)

        call_table = workspace_target / "external/fixture_call_table"
        output_base_external = workspace_target.parent.parent / "external"
        output_base_external.mkdir(parents=True)
        canonical_call_table = output_base_external / "fixture_call_table"
        shutil.move(call_table, canonical_call_table)
        call_table.symlink_to(canonical_call_table, target_is_directory=True)

        result, calls = self.run_fixture(fixture, "bazel-output-base-call-table")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RATTLE_RESULT=PASS", result.stdout)
        self.assertEqual(len(calls.read_text(encoding="utf-8").splitlines()), 5)

    def test_external_tree_symlink_escape_fails_before_rattle(self) -> None:
        fixture = self.build_fixture("escaping-external-tree")
        external = fixture["rattle_root"] / "bazel-rattle/external"
        target = fixture["rattle_root"].parent.parent / "outside-external-tree"
        shutil.move(external, target)
        external.symlink_to(target, target_is_directory=True)

        result, calls = self.run_fixture(fixture, "escaping-external-tree")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Bazel external repository tree escapes its Bazel workspace", result.stderr)
        self.assertFalse(calls.exists(), "fake Rattle must not run for an escaping external tree symlink")

    def test_bazel_output_workspace_symlink_is_accepted(self) -> None:
        fixture = self.build_fixture("bazel-output-workspace-symlink")
        bazel_workspace = fixture["rattle_root"] / "bazel-rattle"
        target = fixture["rattle_root"].parent / "bazel-output" / "execroot" / "_main"
        target.parent.mkdir(parents=True)
        shutil.move(bazel_workspace, target)
        bazel_workspace.symlink_to(target, target_is_directory=True)

        result, calls = self.run_fixture(fixture, "bazel-output-workspace-symlink")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RATTLE_RESULT=PASS", result.stdout)
        self.assertEqual(len(calls.read_text(encoding="utf-8").splitlines()), 5)

    def test_reordered_manifest_fails_preflight_before_rattle_runs(self) -> None:
        fixture = self.build_fixture("reordered-manifest")
        lines = fixture["manifest"].read_text(encoding="utf-8").splitlines(keepends=True)
        lines[0], lines[1] = lines[1], lines[0]
        fixture["manifest"].write_text("".join(lines), encoding="utf-8")

        result, calls = self.run_fixture(fixture, "reordered-manifest")

        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("RATTLE_RESULT=PASS", result.stdout)
        self.assertFalse(calls.exists(), "fake Rattle must not run for a reordered root manifest")

    def test_rattle_stage_failure_stops_the_pipeline_without_pass(self) -> None:
        fixture = self.build_fixture("stage-failure")
        result, calls = self.run_fixture(fixture, "stage-failure", fail_stage="theorem")

        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("RATTLE_RESULT=PASS", result.stdout)
        observed = [json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([call["stage"] for call in observed], ["logic", "contracts", "theorem"])
        self.assert_scratch_removed("stage-failure")

    def test_success_exit_without_stage_artifact_fails_closed(self) -> None:
        stages = ("logic", "contracts", "theorem", "typing", "verdict")
        for index, stage in enumerate(stages):
            with self.subTest(stage=stage):
                label = f"missing-{stage}-output"
                fixture = self.build_fixture(label)
                result, calls = self.run_fixture(
                    fixture, label, skip_output_stage=stage
                )

                self.assertNotEqual(result.returncode, 0)
                self.assertIn(
                    f"RATTLE_OUTPUT_ERROR={stage} did not produce a nonempty regular artifact",
                    result.stderr,
                )
                self.assertNotIn("RATTLE_RESULT=PASS", result.stdout)
                observed = [
                    json.loads(line)
                    for line in calls.read_text(encoding="utf-8").splitlines()
                ]
                self.assertEqual(
                    [call["stage"] for call in observed], list(stages[: index + 1])
                )


if __name__ == "__main__":
    unittest.main()
