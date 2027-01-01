#!/usr/bin/env python3
"""Exercise the optimized CLI through package, replay, and deterministic graph export."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
GRAPH_SCHEMA_PATH = REPO / "schema" / "claim-graph-v1.schema.json"
SMOKE_HELPERS_PATH = REPO / "scripts" / "test_graph_export_cli.py"
EXPECTED_AUDIT_ID = "synthetic-library-tuesday"
EXPECTED_CLAIM_ID = "library-opens-both-days"


class ReleaseSmokeError(RuntimeError):
    """An assertion about the optimized CLI or its output failed."""


def load_graph_smoke_helpers():
    spec = importlib.util.spec_from_file_location("hsa_release_graph_helpers", SMOKE_HELPERS_PATH)
    if spec is None or spec.loader is None:
        raise ReleaseSmokeError("could not load graph smoke helpers")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(binary: Path, *arguments: str) -> str:
    completed = subprocess.run(
        [str(binary), *arguments],
        cwd=REPO,
        text=True,
        capture_output=True,
        check=False,
        timeout=300,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise ReleaseSmokeError(
            f"optimized CLI command failed ({completed.returncode}): {arguments[0]}: {detail}"
        )
    return completed.stdout


def artifact_bytes(directory: Path) -> dict[str, bytes]:
    artifacts: dict[str, bytes] = {}
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ReleaseSmokeError(f"graph export contains a symbolic link: {path}")
        if path.is_file():
            artifacts[path.relative_to(directory).as_posix()] = path.read_bytes()
    return artifacts


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print(f"usage: {Path(sys.argv[0]).name} target/release/halacha-verifier", file=sys.stderr)
        return 2

    try:
        binary_argument = Path(arguments[0])
        if binary_argument.is_symlink() or not binary_argument.is_file():
            raise ReleaseSmokeError("optimized CLI must be a regular, non-symlink file")
        binary = binary_argument.resolve(strict=True)
        expected_binary = REPO / "target" / "release" / "halacha-verifier"
        if binary != expected_binary:
            raise ReleaseSmokeError(
                "optimized CLI must be the repository target/release/halacha-verifier"
            )

        helpers = load_graph_smoke_helpers()
        doctor = helpers.load_json_bytes(run(binary, "doctor", "--json").encode(), "doctor report")
        if not isinstance(doctor, dict) or not all(
            isinstance(doctor.get(key), str) for key in ("bubblewrap", "cvc5", "lake", "lean")
        ):
            raise ReleaseSmokeError("optimized CLI doctor report is incomplete")

        graph_schema = helpers.load_schema_validator(GRAPH_SCHEMA_PATH)
        with tempfile.TemporaryDirectory(prefix="hsa-release-cli-smoke-") as temporary:
            root = Path(temporary)
            package = root / "library-gap.zip"
            package_report_bytes = run(
                binary,
                "package",
                "examples/library-gap",
                "--output",
                str(package),
                "--json",
            ).encode()
            package_report = helpers.load_json_bytes(package_report_bytes, "package report")
            if not isinstance(package_report, dict):
                raise ReleaseSmokeError("optimized CLI package report root must be an object")
            if not package.is_file() or package.is_symlink():
                raise ReleaseSmokeError("optimized CLI did not create a regular verified ZIP")

            verified_report_bytes = run(binary, "verify", str(package), "--json").encode()
            verified_report = helpers.load_json_bytes(verified_report_bytes, "verification report")
            if not isinstance(verified_report, dict):
                raise ReleaseSmokeError("optimized CLI verification report root must be an object")
            if package_report != verified_report:
                raise ReleaseSmokeError("package and verify reports differ for the same ZIP")

            audit, claims = helpers.parse_fixture(package)
            if audit.get("id") != EXPECTED_AUDIT_ID or set(claims) != {EXPECTED_CLAIM_ID}:
                raise ReleaseSmokeError("optimized CLI packaged an unexpected synthetic fixture")
            package_sha256 = hashlib.sha256(package.read_bytes()).hexdigest()
            if verified_report.get("audit_sha256") != package_sha256:
                raise ReleaseSmokeError("verification report does not bind the exact packaged ZIP")
            report_sha256 = hashlib.sha256(
                json.dumps(
                    verified_report,
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()

            exports: list[dict[str, bytes]] = []
            for name in ("first", "second"):
                output_directory = root / f"graphs-{name}"
                command_output = run(
                    binary,
                    "graph-export-all",
                    str(package),
                    "--output-dir",
                    str(output_directory),
                )
                if (
                    "1 claim(s)" not in command_output
                    or "no halakhic ruling is produced" not in command_output
                ):
                    raise ReleaseSmokeError(
                        "optimized graph export omitted its claim count or authority boundary"
                    )
                exports.append(artifact_bytes(output_directory))

            if exports[0] != exports[1]:
                raise ReleaseSmokeError("optimized CLI graph exports are not byte-for-byte deterministic")
            expected_paths = {
                f"{EXPECTED_CLAIM_ID}/graph.json",
                f"{EXPECTED_CLAIM_ID}/graph.mmd",
            }
            if set(exports[0]) != expected_paths:
                raise ReleaseSmokeError("optimized CLI graph export has missing or unexpected files")

            projection = helpers.validate_graph_json(
                exports[0][f"{EXPECTED_CLAIM_ID}/graph.json"],
                package_sha256=package_sha256,
                report_sha256=report_sha256,
                claim_id=EXPECTED_CLAIM_ID,
                finding_id=claims[EXPECTED_CLAIM_ID]["id"],
                validator=graph_schema,
                site_builder=helpers.load_site_builder(),
            )
            if projection["graph_sha256"] != helpers.canonical_graph_sha256(projection):
                raise ReleaseSmokeError(
                    "optimized graph self-hash differs from the independent digest"
                )
            helpers.validate_mermaid(exports[0][f"{EXPECTED_CLAIM_ID}/graph.mmd"])

    except (OSError, UnicodeError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        if isinstance(error, ReleaseSmokeError):
            raise
        raise ReleaseSmokeError(str(error)) from error

    print(
        "optimized CLI smoke passed: doctor, package, exact-ZIP replay, graph schema and bindings, "
        "repeat-byte graph export, and authority boundary"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ReleaseSmokeError as error:
        print(f"optimized CLI smoke failed: {error}", file=sys.stderr)
        raise SystemExit(1)
