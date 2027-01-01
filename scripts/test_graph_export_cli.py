#!/usr/bin/env python3
"""Smoke-test real graph export through the Site builder against a synthetic ZIP."""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

from jsonschema import Draft202012Validator


REPO = Path(__file__).resolve().parents[1]
SITE_BUILDER_PATH = REPO / "sites" / "human-slop-audit" / "build_feeds.py"
GRAPH_SCHEMA_PATH = REPO / "schema" / "claim-graph-v1.schema.json"
MANIFEST_SCHEMA_PATH = REPO / "schema" / "visualizations-v1.schema.json"
EXPECTED_AUDIT_ID = "synthetic-library-tuesday"
EXPECTED_CLAIM_ID = "library-opens-both-days"
EXPECTED_FINDING_ID = "monday-does-not-entail-tuesday"
EXPECTED_PACKAGE_NAME = "library-gap-verified.zip"


class SmokeError(RuntimeError):
    """An assertion about the CLI, Site builder, or generated output failed."""


def load_site_builder():
    spec = importlib.util.spec_from_file_location("hsa_graph_cli_smoke_builder", SITE_BUILDER_PATH)
    if spec is None or spec.loader is None:
        raise SmokeError("could not load the Site feed builder")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise SmokeError(f"JSON contains duplicate object key {key!r}")
        result[key] = value
    return result


def load_json_bytes(data: bytes, label: str) -> object:
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=reject_duplicate_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SmokeError(f"{label} is not valid UTF-8 JSON: {error}") from error


def load_schema_validator(path: Path) -> Draft202012Validator:
    schema = load_json_bytes(path.read_bytes(), str(path))
    if not isinstance(schema, dict):
        raise SmokeError(f"schema root is not an object: {path}")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_graph_sha256(projection: dict) -> str:
    """Independently implement the documented graph self-hash contract."""
    fields = (
        "schema_version",
        "projection_id",
        "audit_id",
        "claim_id",
        "finding_id",
        "source_package_sha256",
        "verifier_report_sha256",
        "nodes",
        "edges",
    )
    contents = {field: projection[field] for field in fields}
    encoded = json.dumps(
        contents, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    return sha256_bytes(encoded)


def canonical_projection_id(projection: dict) -> str:
    """Independently implement the documented stable projection-ID contract."""
    contents = [
        projection["schema_version"],
        projection["audit_id"],
        projection["claim_id"],
        projection["finding_id"],
        projection["source_package_sha256"],
        projection["verifier_report_sha256"],
    ]
    encoded = json.dumps(
        contents, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    return "g_" + sha256_bytes(encoded)


def parse_fixture(package: Path) -> tuple[dict, dict[str, dict]]:
    try:
        with zipfile.ZipFile(package) as archive:
            audit = load_json_bytes(archive.read("audit.json"), "synthetic audit.json")
            if not isinstance(audit, dict):
                raise SmokeError("synthetic audit.json root must be an object")
            claims: dict[str, dict] = {}
            for finding in audit.get("findings", []):
                if not isinstance(finding, dict) or not isinstance(finding.get("id"), str):
                    raise SmokeError("synthetic package has an invalid finding record")
                claim = load_json_bytes(
                    archive.read(f"claims/{finding['id']}.json"),
                    f"synthetic claim {finding['id']}",
                )
                if not isinstance(claim, dict) or claim.get("finding_id") != finding["id"]:
                    raise SmokeError(f"synthetic claim does not bind finding {finding['id']}")
                claims[claim["id"]] = finding
    except (OSError, KeyError, zipfile.BadZipFile) as error:
        raise SmokeError(f"could not read the verified synthetic package: {error}") from error
    if audit.get("id") != EXPECTED_AUDIT_ID:
        raise SmokeError("synthetic ZIP audit ID does not match the graph smoke fixture")
    if set(claims) != {EXPECTED_CLAIM_ID}:
        raise SmokeError("synthetic ZIP must contain exactly the expected graph claim")
    if claims[EXPECTED_CLAIM_ID].get("id") != EXPECTED_FINDING_ID:
        raise SmokeError("synthetic ZIP finding ID does not match the graph smoke fixture")
    return audit, claims


def validate_graph_json(
    graph_bytes: bytes,
    *,
    package_sha256: str,
    report_sha256: str,
    claim_id: str,
    finding_id: str,
    validator: Draft202012Validator,
    site_builder,
) -> dict:
    projection = load_json_bytes(graph_bytes, "graph.json")
    if not isinstance(projection, dict):
        raise SmokeError("graph.json root must be an object")
    errors = list(validator.iter_errors(projection))
    if errors:
        error = min(errors, key=lambda entry: tuple(str(part) for part in entry.absolute_path))
        pointer = "/" + "/".join(str(part) for part in error.absolute_path)
        raise SmokeError(f"graph.json violates its schema at {pointer or '<root>'}: {error.message}")

    try:
        site_builder._validate_graph_projection(projection, claim_id)
    except (KeyError, TypeError, ValueError) as error:
        raise SmokeError(f"graph.json failed the Site semantic gate: {error}") from error

    expected_fields = {
        "audit_id": EXPECTED_AUDIT_ID,
        "claim_id": claim_id,
        "finding_id": finding_id,
        "source_package_sha256": package_sha256,
        "verifier_report_sha256": report_sha256,
    }
    if any(projection.get(field) != expected for field, expected in expected_fields.items()):
        raise SmokeError("graph.json does not bind the expected audit, claim, package, and verifier report")
    if projection.get("projection_id") != canonical_projection_id(projection):
        raise SmokeError("graph.json projection_id does not bind its root fields")
    if projection.get("graph_sha256") != canonical_graph_sha256(projection):
        raise SmokeError("graph.json graph_sha256 does not match its canonical projection")
    return projection


def validate_mermaid(data: bytes) -> None:
    try:
        mermaid = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise SmokeError(f"graph.mmd is not valid UTF-8: {error}") from error
    if not mermaid.strip() or "flowchart TD" not in mermaid.splitlines():
        raise SmokeError("graph.mmd must contain a nonempty flowchart TD document")


def assert_tampering_is_suppressed(site_builder, item: dict, package: Path) -> None:
    package_bytes = package.read_bytes()
    with tempfile.TemporaryDirectory(prefix="hsa-graph-tamper-smoke-") as temporary:
        dist = Path(temporary) / "dist"
        package_dir = dist / "packages"
        package_dir.mkdir(parents=True)
        tampered = package_dir / "tampered.zip"
        tampered.write_bytes(package_bytes + b"tampered")
        tampered_item = copy.deepcopy(item)
        tampered_item["package"]["_href"] = "/packages/tampered.zip"
        artifacts = site_builder._render_visualization_artifacts([tampered_item], dist)
    manifest = load_json_bytes(artifacts["visualizations.json"], "tamper-check manifest")
    if manifest != {"schema_version": 1, "graphs": []} or set(artifacts) != {"visualizations.json"}:
        raise SmokeError("a modified package did not suppress the optional graph output")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run the actual graph-export-all command through the Site artifact builder twice, "
            "validate graph and manifest bindings, compare output bytes, and check tamper suppression."
        )
    )
    parser.add_argument("binary", type=Path, help="built halacha-verifier executable")
    parser.add_argument("verified_zip", type=Path, help="verified synthetic package ZIP")
    parser.add_argument("verification_report", type=Path, help="JSON report from CLI verify --json")
    args = parser.parse_args(argv)

    try:
        binary = args.binary.resolve(strict=True)
        package = args.verified_zip.resolve(strict=True)
        report_path = args.verification_report.resolve(strict=True)
        if not binary.is_file() or not package.is_file() or not report_path.is_file():
            raise SmokeError("binary, verified ZIP, and verifier report must be regular files")

        site_builder = load_site_builder()
        expected_binary = site_builder.repo_regular_file(
            site_builder.VERIFIER_RELATIVE_PATH,
            "formal verifier",
        )
        if binary != expected_binary:
            raise SmokeError("CLI path does not match the fixed verifier used by the Site builder")
        checker_sha256 = sha256_bytes(binary.read_bytes())
        receipt = site_builder.repo_regular_file(
            site_builder.VERIFIER_DIGEST_RELATIVE_PATH,
            "formal verifier digest receipt",
        )
        if receipt.read_text(encoding="ascii").rstrip("\n") != checker_sha256:
            raise SmokeError("built verifier bytes do not match the Site digest receipt")

        report = load_json_bytes(report_path.read_bytes(), "verification report")
        if not isinstance(report, dict):
            raise SmokeError("verification report root must be an object")
        package_sha256 = sha256_bytes(package.read_bytes())
        if report.get("audit_sha256") != package_sha256:
            raise SmokeError("verification report does not bind the exact synthetic ZIP")
        audit, claims = parse_fixture(package)
        item = {
            "id": audit["id"],
            "findings": audit["findings"],
            "package": {
                "sha256": package_sha256,
                "_href": f"/packages/{EXPECTED_PACKAGE_NAME}",
            },
            "_formal_verification": {
                **report,
                "_verified_checker_sha256": checker_sha256,
            },
        }
        graph_validator = load_schema_validator(GRAPH_SCHEMA_PATH)
        manifest_validator = load_schema_validator(MANIFEST_SCHEMA_PATH)

        with tempfile.TemporaryDirectory(prefix="hsa-graph-export-smoke-") as temporary:
            dist = Path(temporary) / "dist"
            package_dir = dist / "packages"
            package_dir.mkdir(parents=True)
            shutil.copyfile(package, package_dir / EXPECTED_PACKAGE_NAME)

            first = site_builder._render_visualization_artifacts([item], dist)
            second = site_builder._render_visualization_artifacts([item], dist)

        if first != second:
            differing = sorted(
                path for path in set(first) | set(second) if first.get(path) != second.get(path)
            )
            raise SmokeError("repeat Site graph exports differ: " + ", ".join(differing))
        if "visualizations.json" not in first:
            raise SmokeError("Site graph export omitted visualizations.json")

        manifest = load_json_bytes(first["visualizations.json"], "visualizations.json")
        errors = list(manifest_validator.iter_errors(manifest))
        if errors:
            raise SmokeError(f"visualizations.json violates its schema: {errors[0].message}")
        rows = manifest["graphs"]
        if len(rows) != 1:
            raise SmokeError("Site graph manifest must contain exactly one synthetic claim")
        row = rows[0]
        claim_id = EXPECTED_CLAIM_ID
        finding_id = claims[claim_id]["id"]
        if any(
            row.get(field) != expected
            for field, expected in {
                "audit_id": EXPECTED_AUDIT_ID,
                "claim_id": claim_id,
                "finding_id": finding_id,
                "source_package_sha256": package_sha256,
            }.items()
        ):
            raise SmokeError("visualizations.json does not identify the synthetic claim and package")
        report_sha256 = site_builder._trusted_verifier_report_sha256(item["_formal_verification"])
        if row.get("verifier_report_sha256") != report_sha256:
            raise SmokeError("visualizations.json verifier-report digest differs from the trusted report")

        json_path = row["graph_json_url"].lstrip("/")
        mermaid_path = row["graph_mermaid_url"].lstrip("/")
        if set(first) != {"visualizations.json", json_path, mermaid_path}:
            raise SmokeError("Site graph export contains missing or unexpected artifact paths")
        if json_path not in first or mermaid_path not in first:
            raise SmokeError("visualizations.json references missing graph artifacts")
        graph_bytes = first[json_path]
        mermaid_bytes = first[mermaid_path]
        if sha256_bytes(graph_bytes) != row["graph_json_sha256"]:
            raise SmokeError("manifest graph JSON digest does not match the artifact bytes")
        if sha256_bytes(mermaid_bytes) != row["graph_mermaid_sha256"]:
            raise SmokeError("manifest Mermaid digest does not match the artifact bytes")
        projection = validate_graph_json(
            graph_bytes,
            package_sha256=package_sha256,
            report_sha256=report_sha256,
            claim_id=claim_id,
            finding_id=finding_id,
            validator=graph_validator,
            site_builder=site_builder,
        )
        if projection["graph_sha256"] != row["graph_sha256"]:
            raise SmokeError("manifest graph self-hash does not match graph.json")
        validate_mermaid(mermaid_bytes)
        assert_tampering_is_suppressed(site_builder, item, package)
    except (OSError, UnicodeError, ValueError, KeyError, zipfile.BadZipFile) as error:
        if isinstance(error, SmokeError):
            raise
        raise SmokeError(str(error)) from error

    print(
        "graph-export-all/Site smoke passed: real graph export, graph and manifest schemas, "
        "trusted bindings, repeat-byte determinism, and package-tamper suppression"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SmokeError as error:
        print(f"graph-export-all/Site smoke failed: {error}", file=sys.stderr)
        raise SystemExit(1)
