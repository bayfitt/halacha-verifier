#!/usr/bin/env python3
"""Structural receipt-consumer tests using the checked-in synthetic ZIP.

The receipt below is a synthetic structural fixture. It does not represent an
Rattle execution and is never treated as execution-authentication evidence.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
import zipfile


REPO = Path(__file__).resolve().parents[1]
PACKAGE = REPO / "sites/human-slop-audit/dist/packages/library-gap-demo-synthetic-v1.zip"
SOURCE = (REPO / "src/rattle_receipt.rs").read_text(encoding="utf-8")
DEFAULT_BINARY = REPO / "target/debug/halacha-verifier"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_sha256(value: object) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def rust_string(name: str) -> str:
    match = re.search(
        rf"const {re.escape(name)}: &str\s*=\s*\"([^\"]*)\";", SOURCE, re.MULTILINE
    )
    if match is None:
        raise AssertionError(f"could not read pinned string {name} from receipt adapter")
    return match.group(1)


def rust_string_array(name: str) -> list[str]:
    match = re.search(
        rf"const {re.escape(name)}: \[&str;[^\]]+\]\s*=\s*\[(.*?)\];",
        SOURCE,
        re.DOTALL,
    )
    if match is None:
        raise AssertionError(f"could not read pinned string array {name} from receipt adapter")
    return re.findall(r'"([^\"]*)"', match.group(1))


def rust_root_names() -> list[str]:
    return rust_string_array("EXPECTED_LOGIC_ROOT_NAMES")


def source_digest(path: str, digest: str) -> dict[str, str]:
    return {"path": path, "sha256": digest}


def source_tree_fixture() -> list[dict[str, str]]:
    pinned = {
        "formal/rattle/proofs/Lib.antt": rust_string("EXPECTED_ANTT_PROOF_SHA256"),
        "formal/rattle/src/library_gap.rt": rust_string("EXPECTED_RATTLE_SOURCE_SHA256"),
        "formal/rattle/verify.sh": rust_string("EXPECTED_RUNNER_SHA256"),
    }
    docs = {
        "formal/rattle/CHECKPOINT.md": REPO / "formal/rattle/CHECKPOINT.md",
        "formal/rattle/README.md": REPO / "formal/rattle/README.md",
    }
    result = [source_digest(path, digest) for path, digest in pinned.items()]
    result.extend(source_digest(path, sha256(file.read_bytes())) for path, file in docs.items())
    return sorted(result, key=lambda source: source["path"])


def checked_commands() -> list[dict[str, object]]:
    common = [
        "--crate-name",
        "gap",
        "--library-crates",
        "gap",
        "--threads",
        "1",
        "--logic-hashes",
        "$RATTLE_LOGIC_HASHES",
        "--logic <42 verified name=source-root mappings from RATTLE_ROOT>",
    ]
    checked = common + ["--checked-logic", "$TMP/hsa-rattle.*/logic"]
    commands = [
        ("logic", ["logic"] + common + ["--output", "$TMP/hsa-rattle.*/logic"]),
        (
            "contracts",
            ["contracts"]
            + checked
            + ["--output", "$TMP/hsa-rattle.*/gap.contracts", "formal/rattle/src/library_gap.rt"],
        ),
        (
            "theorem",
            ["theorem"]
            + checked
            + [
                "--output",
                "$TMP/hsa-rattle.*/gap.theorem",
                "--contracts",
                "$TMP/hsa-rattle.*/gap.contracts",
                "--antt",
                "Lib.antt=formal/rattle/proofs/Lib.antt",
                "formal/rattle/src/library_gap.rt",
            ],
        ),
        (
            "typing",
            ["typing"]
            + checked
            + [
                "--output",
                "$TMP/hsa-rattle.*/gap.typing",
                "--contracts",
                "$TMP/hsa-rattle.*/gap.contracts",
                "$TMP/hsa-rattle.*/gap.theorem",
            ],
        ),
        (
            "verdict",
            ["verdict"]
            + checked
            + [
                "--output",
                "$TMP/hsa-rattle.*/gap.verdict",
                "$TMP/hsa-rattle.*/gap.theorem",
            ],
        ),
    ]
    return [{"stage": stage, "argv_template": argv} for stage, argv in commands]


def sandbox_template() -> list[str]:
    return [
        "--ro-bind / /",
        "--bind <RUN_DIR> <RUN_DIR>",
        "--dev /dev",
        "--proc /proc",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--setenv PATH /usr/local/bin:/usr/bin:/bin",
        "--setenv HOME /nonexistent",
        "--setenv TMPDIR <RUN_DIR>",
        "--setenv RATTLE_KEEP_OUTPUT 1",
        "--setenv RATTLE_BIN <pinned-executable-path>",
        "--setenv RATTLE_ROOT <reviewed-module-root>",
        "--setenv RATTLE_LOGIC_HASHES <42-root-manifest>",
        "--chdir <repository-root> -- /bin/bash formal/rattle/verify.sh",
    ]


def synthetic_receipt(package: Path) -> dict[str, object]:
    with zipfile.ZipFile(package) as archive:
        claim_bytes = archive.read("claims/monday-does-not-entail-tuesday.json")

    source_files = source_tree_fixture()
    names = rust_root_names()
    symlink_roots = set(rust_string_array("RATTLE_WORKSPACE_SYMLINK_ROOT_NAMES"))
    logic_roots = []
    for name in names:
        origin = (
            "generated_bazel_external"
            if name == "RattleCallTable"
            else "rattle_workspace_symlink"
            if name in symlink_roots
            else "rattle_source_tree"
        )
        logic_roots.append(
            {
                "name": name,
                "declared_sha256": sha256(("declared:" + name).encode()),
                "source_files": [f"synthetic/{name}.antt"],
                "source_origin": origin,
            }
        )

    source_commit = rust_string("REVIEWED_RATTLE_SOURCE_COMMIT")
    metadata_files = [
        source_digest("bazel/BUILD.bazel", sha256(b"fixture BUILD.bazel")),
        source_digest("bazel/logic.bzl", sha256(b"fixture logic.bzl")),
        source_digest("bazel/hash_library.sh", sha256(b"fixture hash_library.sh")),
    ]
    manifest_sha256 = sha256(b"synthetic logic manifest")
    edge_sha256 = rust_string("EXPECTED_EDGE_BINDING_SHA256")
    proof_statement = rust_string("EXPECTED_PROOF_THEOREM_STATEMENT")

    return {
        "schema_version": 1,
        "receipt_type": "hsa-rattle-synthetic-edge",
        "status": "checker_passed_for_research_only",
        "authority": "non_authoritative_research_only",
        "generated_at_unix_seconds": 1,
        "package": {"sha256": sha256(package.read_bytes())},
        "claim": {
            "path": "claims/monday-does-not-entail-tuesday.json",
            "sha256": sha256(claim_bytes),
            "claim_id": "library-opens-both-days",
            "finding_id": "monday-does-not-entail-tuesday",
            "link_id": "later-writer-adds-tuesday",
            "ordered_inputs": [
                {
                    "node_id": "earlier-rule-monday",
                    "formula": {"op": "atom", "id": 0, "modality": "factual"},
                }
            ],
            "target_node_id": "later-premise-tuesday",
            "target_formula": {"op": "atom", "id": 1, "modality": "factual"},
            "edge_binding_sha256": edge_sha256,
        },
        "rattle_source_files": source_files,
        "rattle_source_tree_sha256": json_sha256(source_files),
        "rattle_logic_inputs": {
            "root_env": "RATTLE_ROOT",
            "source_commit": source_commit,
            "root_metadata_files": metadata_files,
            "root_metadata_sha256": json_sha256([source_commit, metadata_files]),
            "logic_hashes_env": "RATTLE_LOGIC_HASHES",
            "logic_hashes_path": "bazel-bin/bazel/linux_logic.hashes",
            "logic_hashes_sha256": manifest_sha256,
            "logic_roots": logic_roots,
        },
        "proof_binding": {
            "path": "formal/rattle/proofs/Lib.antt",
            "sha256": rust_string("EXPECTED_ANTT_PROOF_SHA256"),
            "theorem_name": rust_string("EXPECTED_PROOF_THEOREM_NAME"),
            "theorem_statement": proof_statement,
            "contract_needs_module": rust_string("EXPECTED_PROOF_CONTRACT_NEEDS_MODULE"),
            "contract_needs_types": rust_string_array("EXPECTED_PROOF_CONTRACT_NEEDS_TYPES"),
            "contract_goal_names": rust_string_array("EXPECTED_PROOF_CONTRACT_GOAL_NAMES"),
            "edge_binding_sha256": edge_sha256,
        },
        "toolchain": {
            "reviewed_source_commit": source_commit,
            "compiler_source_commit": rust_string("REVIEWED_COMPILER_SOURCE_COMMIT"),
            "bootstrap_compiler_cache_key": rust_string("BOOTSTRAP_COMPILER_CACHE_KEY"),
            "build_id": rust_string("RATTLE_BUILD_ID"),
            "binary_sha256": rust_string("EXPECTED_RATTLE_BINARY_SHA256"),
            "identity_basis": rust_string("TOOLCHAIN_IDENTITY_BASIS"),
        },
        "checked_run": {
            "entrypoint": "formal/rattle/verify.sh",
            "entrypoint_sha256": rust_string("EXPECTED_RUNNER_SHA256"),
            "timeout_seconds": 1200,
            "commands": checked_commands(),
            "sandbox": {
                "program": "bubblewrap",
                "binary_sha256": rust_string("EXPECTED_BWRAP_BINARY_SHA256"),
                "version": "synthetic fixture only",
                "argv_template": sandbox_template(),
            },
            "checker_output": {
                "exit_code": 0,
                "pass_marker": "RATTLE_RESULT=PASS",
                "logic_root_count": 42,
                "logic_hashes_sha256": manifest_sha256,
                "stdout_sha256": sha256(b"synthetic stdout digest placeholder"),
                "stderr_sha256": sha256(b"synthetic stderr digest placeholder"),
                "verdict_sha256": sha256(b"synthetic verdict digest placeholder"),
            },
        },
        "limitations": rust_string_array("RECEIPT_LIMITATIONS"),
    }


def write_receipt(path: Path, receipt: dict[str, object]) -> None:
    path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def rewrite_with_zip_comment(source: Path, destination: Path) -> None:
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED
    ) as rewritten:
        for name in original.namelist():
            rewritten.writestr(name, original.read(name))
        rewritten.comment = b"tampered archive bytes; same package members"


class RattleReceiptSchemaPathTests(unittest.TestCase):
    def test_schema_matches_runtime_timestamp_and_toolchain_pins(self) -> None:
        schema = json.loads(
            (REPO / "schema/rattle-receipt-v1.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            schema["properties"]["generated_at_unix_seconds"]["minimum"],
            1,
        )
        toolchain = schema["properties"]["toolchain"]["properties"]
        self.assertEqual(
            toolchain["reviewed_source_commit"]["const"],
            rust_string("REVIEWED_RATTLE_SOURCE_COMMIT"),
        )
        self.assertEqual(
            toolchain["compiler_source_commit"]["const"],
            rust_string("REVIEWED_COMPILER_SOURCE_COMMIT"),
        )
        self.assertEqual(
            toolchain["bootstrap_compiler_cache_key"]["const"],
            rust_string("BOOTSTRAP_COMPILER_CACHE_KEY"),
        )
        self.assertEqual(toolchain["build_id"]["const"], rust_string("RATTLE_BUILD_ID"))
        self.assertEqual(
            toolchain["binary_sha256"]["const"],
            rust_string("EXPECTED_RATTLE_BINARY_SHA256"),
        )
        self.assertEqual(
            toolchain["identity_basis"]["const"], rust_string("TOOLCHAIN_IDENTITY_BASIS")
        )

    def test_source_inventory_schema_rejects_ambiguous_relative_paths(self) -> None:
        schema = json.loads(
            (REPO / "schema/rattle-receipt-v1.schema.json").read_text(encoding="utf-8")
        )
        path_schema = schema["properties"]["rattle_source_files"]["items"]["properties"]["path"]
        pattern = path_schema["pattern"]
        forbidden_path_pattern = path_schema["not"]["pattern"]

        def accepts(value: str) -> bool:
            return re.fullmatch(pattern, value) is not None and re.search(
                forbidden_path_pattern, value
            ) is None

        self.assertTrue(accepts("formal/rattle/src/library_gap.rt"))
        self.assertFalse(accepts("formal/rattle//README.md"))
        self.assertFalse(accepts(r"formal/rattle\README.md"))
        self.assertFalse(accepts("formal/rattle/../README.md"))


class RattleReceiptAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        binary_value = os.environ.get("HALACHA_VERIFIER_BIN")
        cls.binary = Path(binary_value) if binary_value else DEFAULT_BINARY
        if cls.binary.is_symlink() or not cls.binary.is_file():
            raise unittest.SkipTest(f"CLI binary is unavailable: {cls.binary}")
        help_result = subprocess.run(
            [str(cls.binary), "rattle-receipt-audit", "--help"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        if help_result.returncode != 0 or "receipt" not in help_result.stdout:
            raise unittest.SkipTest(
                "available CLI predates rattle-receipt-audit; rebuild after the implementation"
            )
        if not PACKAGE.is_file():
            raise unittest.SkipTest(f"checked-in synthetic package is unavailable: {PACKAGE}")

    def run_audit(self, package: Path, receipt: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.binary), "rattle-receipt-audit", str(package), str(receipt)],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )

    def test_valid_synthetic_receipt_reports_structural_only(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-rattle-receipt-audit-") as temporary:
            receipt_path = Path(temporary) / "receipt.json"
            write_receipt(receipt_path, synthetic_receipt(PACKAGE))

            result = self.run_audit(PACKAGE, receipt_path)

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertIn("Receipt structural consistency: PASS", result.stdout)
            self.assertIn("Execution authentication: NOT ESTABLISHED", result.stdout)
            self.assertIn("stdout, stderr, and verdict bytes are not retained", result.stdout)
            self.assertIn("Signature: NONE", result.stdout)
            self.assertIn("Halachic authority: NONE", result.stdout)

    def test_changed_zip_bytes_reject_receipt_even_when_members_match(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-rattle-receipt-audit-") as temporary:
            root = Path(temporary)
            changed_package = root / "changed.zip"
            receipt_path = root / "receipt.json"
            rewrite_with_zip_comment(PACKAGE, changed_package)
            write_receipt(receipt_path, synthetic_receipt(PACKAGE))

            result = self.run_audit(changed_package, receipt_path)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("exact supplied ZIP bytes", result.stderr)

    def test_unknown_field_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-rattle-receipt-audit-") as temporary:
            receipt_path = Path(temporary) / "receipt.json"
            receipt = synthetic_receipt(PACKAGE)
            receipt["unrecognized_field"] = "reject me"
            write_receipt(receipt_path, receipt)

            result = self.run_audit(PACKAGE, receipt_path)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("unknown field", result.stderr)

    def test_invalid_run_invariant_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-rattle-receipt-audit-") as temporary:
            receipt_path = Path(temporary) / "receipt.json"
            receipt = synthetic_receipt(PACKAGE)
            checked_run = receipt["checked_run"]
            assert isinstance(checked_run, dict)
            checked_run["timeout_seconds"] = 1199
            write_receipt(receipt_path, receipt)

            result = self.run_audit(PACKAGE, receipt_path)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("checked-run", result.stderr)

    def test_source_inventory_rejects_parent_path_even_with_recomputed_digest(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-rattle-receipt-audit-") as temporary:
            receipt_path = Path(temporary) / "receipt.json"
            receipt = synthetic_receipt(PACKAGE)
            source_files = receipt["rattle_source_files"]
            assert isinstance(source_files, list)
            docs = next(source for source in source_files if source["path"].endswith("README.md"))
            docs["path"] = "formal/rattle/../README.md"
            source_files.sort(key=lambda source: source["path"])
            receipt["rattle_source_tree_sha256"] = json_sha256(source_files)
            write_receipt(receipt_path, receipt)

            result = self.run_audit(PACKAGE, receipt_path)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("source inventory", result.stderr)

    def test_symlink_receipt_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-rattle-receipt-audit-") as temporary:
            root = Path(temporary)
            target = root / "target.json"
            receipt_path = root / "receipt.json"
            write_receipt(target, synthetic_receipt(PACKAGE))
            receipt_path.symlink_to(target)

            result = self.run_audit(PACKAGE, receipt_path)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("regular file", result.stderr)

    def test_receipt_over_one_mib_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="hsa-rattle-receipt-audit-") as temporary:
            receipt_path = Path(temporary) / "receipt.json"
            receipt_path.write_bytes(b" " * (1024 * 1024 + 1))

            result = self.run_audit(PACKAGE, receipt_path)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("1 MiB", result.stderr)


if __name__ == "__main__":
    unittest.main()
