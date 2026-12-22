#!/usr/bin/env python3
"""Check audit-package ZIP integrity and declared source/claim bindings.

This is a lightweight independent download check. It does not replay Lean,
cvc5, or MM0 proofs and does not authenticate source text or its interpretation.
Use ``halacha-verifier verify`` for the complete formal proof replay.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import sys
from urllib.parse import urlsplit
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_ENTRY_BYTES = 64 * 1024 * 1024
MAX_ENTRIES = 4096
INTEGRITY_SCHEMA_VERSION = 2
ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
CONTRIBUTOR_ROLES = {
    "author",
    "publisher",
    "editor",
    "translator",
    "commentator",
    "source_text_author",
    "source_text_provider",
    "unknown",
}
CONTRIBUTOR_ENTITY_KINDS = {"human", "institution", "system", "unknown"}
CONTRIBUTOR_STATES = {"publisher_page_checked", "feed_observed", "unverified"}


class PackageError(ValueError):
    """The package is malformed, unsafe, or internally inconsistent."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _public_https_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and bool(parsed.netloc)
        and parsed.username is None
        and parsed.password is None
    )


def _reject_constant(value: str) -> None:
    raise PackageError(f"invalid JSON numeric constant {value}")


def _object_without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PackageError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def _json_bytes(data: bytes, label: str) -> Any:
    try:
        return json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_object_without_duplicates,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PackageError(f"{label} is not valid UTF-8 JSON: {error}") from error


def _safe_name(name: str, *, directory: bool = False) -> str:
    if not isinstance(name, str) or not name or "\x00" in name or "\\" in name:
        raise PackageError(f"unsafe package path {name!r}")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise PackageError(f"unsafe package path {name!r}")
    raw_parts = name[:-1].split("/") if directory and name.endswith("/") else name.split("/")
    if not raw_parts or any(part in ("", ".", "..") for part in raw_parts):
        raise PackageError(f"unsafe package path {name!r}")
    normalized = PurePosixPath(*raw_parts).as_posix()
    if normalized != "/".join(raw_parts):
        raise PackageError(f"non-canonical package path {name!r}")
    return normalized


def _read_directory(root: Path) -> dict[str, bytes]:
    if root.is_symlink() or not root.is_dir():
        raise PackageError("package directory must be a real directory, not a symlink")
    files: dict[str, bytes] = {}
    total = 0
    for current, directories, filenames in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        for dirname in directories:
            candidate = current_path / dirname
            mode = candidate.lstat().st_mode
            if stat.S_ISLNK(mode) or not stat.S_ISDIR(mode):
                raise PackageError(f"package contains an unsafe directory {candidate.relative_to(root)}")
        for filename in filenames:
            candidate = current_path / filename
            mode = candidate.lstat().st_mode
            if stat.S_ISLNK(mode) or not stat.S_ISREG(mode):
                raise PackageError(f"package contains a symlink or special file {candidate.relative_to(root)}")
            relative = _safe_name(candidate.relative_to(root).as_posix())
            size = candidate.stat().st_size
            if size > MAX_ENTRY_BYTES:
                raise PackageError(f"package file {relative!r} exceeds the 64 MiB limit")
            total += size
            if total > MAX_ARCHIVE_BYTES:
                raise PackageError("package expands beyond the 512 MiB limit")
            if len(files) >= MAX_ENTRIES:
                raise PackageError("package directory contains too many files")
            files[relative] = candidate.read_bytes()
    return files


def _read_zip(path: Path) -> tuple[dict[str, bytes], str]:
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError as error:
        raise PackageError(f"cannot open package ZIP without following links: {error}") from error
    with os.fdopen(descriptor, "rb") as stream:
        mode = os.fstat(stream.fileno()).st_mode
        if not stat.S_ISREG(mode):
            raise PackageError("package ZIP must be a regular file, not a symlink or special file")
        if os.fstat(stream.fileno()).st_size > MAX_ARCHIVE_BYTES:
            raise PackageError("package ZIP exceeds the 512 MiB compressed-size limit")
        archive_bytes = stream.read(MAX_ARCHIVE_BYTES + 1)
    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise PackageError("package ZIP exceeds the 512 MiB compressed-size limit")
    try:
        archive = zipfile.ZipFile(io.BytesIO(archive_bytes), "r")
    except (OSError, zipfile.BadZipFile) as error:
        raise PackageError(f"cannot read package ZIP: {error}") from error
    files: dict[str, bytes] = {}
    seen: set[str] = set()
    total = 0
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise PackageError("package ZIP contains too many entries")
        for info in infos:
            raw_name = getattr(info, "orig_filename", info.filename)
            if raw_name != info.filename:
                raise PackageError("package ZIP contains a filename changed by ZIP parsing")
            is_directory = info.is_dir()
            name = _safe_name(info.filename, directory=is_directory)
            if name in seen:
                raise PackageError(f"duplicate ZIP entry {name!r}")
            seen.add(name)
            mode = (info.external_attr >> 16) & 0xFFFF
            kind = stat.S_IFMT(mode)
            if kind == stat.S_IFLNK:
                raise PackageError(f"symbolic link entry {name!r} is not allowed")
            if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise PackageError(f"special entry {name!r} is not allowed")
            if is_directory:
                if kind not in (0, stat.S_IFDIR):
                    raise PackageError(f"invalid directory entry {name!r}")
                continue
            if kind == stat.S_IFDIR:
                raise PackageError(f"directory entry {name!r} has no trailing slash")
            if info.file_size > MAX_ENTRY_BYTES:
                raise PackageError(f"package file {name!r} exceeds the 64 MiB limit")
            total += info.file_size
            if total > MAX_ARCHIVE_BYTES:
                raise PackageError("package ZIP expands beyond the 512 MiB limit")
            chunks: list[bytes] = []
            observed_size = 0
            try:
                with archive.open(info, "r") as stream:
                    while True:
                        chunk = stream.read(min(1024 * 1024, info.file_size - observed_size + 1))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        observed_size += len(chunk)
                        if observed_size > info.file_size or observed_size > MAX_ENTRY_BYTES:
                            raise PackageError(f"ZIP entry {name!r} expands beyond its declared size")
            except PackageError:
                raise
            except (EOFError, OSError, RuntimeError, zipfile.BadZipFile) as error:
                raise PackageError(f"cannot read ZIP entry {name!r}: {error}") from error
            data = b"".join(chunks)
            if observed_size != info.file_size:
                raise PackageError(f"ZIP entry {name!r} has a size mismatch")
            files[name] = data
    file_names = set(files)
    for name in file_names:
        parts = name.split("/")
        if any("/".join(parts[:index]) in file_names for index in range(1, len(parts))):
            raise PackageError(f"a regular file is used as a parent directory for {name!r}")
    return files, _sha256(archive_bytes)


def _load_manifest(files: dict[str, bytes]) -> tuple[dict[str, str], bytes]:
    if "audit.json" not in files or "integrity.json" not in files:
        raise PackageError("package must contain audit.json and integrity.json at its root")
    manifest_bytes = files["integrity.json"]
    manifest = _json_bytes(manifest_bytes, "integrity.json")
    if not isinstance(manifest, dict) or set(manifest) != {"schema_version", "algorithm", "files"}:
        raise PackageError("integrity.json has unexpected fields")
    if type(manifest["schema_version"]) is not int or manifest["schema_version"] != INTEGRITY_SCHEMA_VERSION:
        raise PackageError("integrity.json must use schema version 2")
    if manifest["algorithm"] != "sha256":
        raise PackageError("integrity.json must use sha256")
    listed = manifest["files"]
    if not isinstance(listed, dict) or not listed or "audit.json" not in listed:
        raise PackageError("integrity.json must list at least audit.json")
    normalized: dict[str, str] = {}
    for name, digest in listed.items():
        canonical = _safe_name(name)
        if canonical != name:
            raise PackageError(f"non-canonical integrity path {name!r}")
        if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
            raise PackageError(f"invalid SHA-256 digest for {name!r}")
        normalized[name] = digest
    observed = set(files) - {"integrity.json"}
    if set(normalized) != observed:
        raise PackageError("integrity.json does not list exactly the package files other than itself")
    for name, expected in normalized.items():
        if _sha256(files[name]) != expected:
            raise PackageError(f"SHA-256 mismatch for {name!r}")
    return normalized, manifest_bytes


def _require_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise PackageError(f"{label} is not a valid stable ID")
    return value


def _verify_bindings(files: dict[str, bytes]) -> list[dict[str, Any]]:
    audit = _json_bytes(files["audit.json"], "audit.json")
    if not isinstance(audit, dict) or type(audit.get("schema_version")) is not int or audit["schema_version"] != 6:
        raise PackageError("audit.json must be an audit schema version 6 object")
    findings = audit.get("findings")
    sources = audit.get("sources")
    if not isinstance(findings, list) or not findings:
        raise PackageError("audit.json must declare at least one finding")
    if not isinstance(sources, list):
        raise PackageError("audit.json sources must be a list")
    finding_ids: list[str] = []
    for finding in findings:
        if not isinstance(finding, dict):
            raise PackageError("audit finding is not an object")
        finding_ids.append(_require_id(finding.get("id"), "finding ID"))
    if len(finding_ids) != len(set(finding_ids)):
        raise PackageError("audit.json contains duplicate finding IDs")
    source_ids: set[str] = set()
    queue_source_ids: set[str] = set()
    for source in sources:
        if not isinstance(source, dict):
            raise PackageError("audit source is not an object")
        source_id = _require_id(source.get("id"), "source ID")
        if source_id in source_ids:
            raise PackageError(f"audit.json contains duplicate source ID {source_id!r}")
        source_ids.add(source_id)
        if not _public_https_url(source.get("url")):
            raise PackageError(f"source {source_id!r} needs a public HTTPS URL")
        queue_source_id = source.get("queue_source_id")
        if queue_source_id is not None:
            if not isinstance(queue_source_id, str) or not SOURCE_ID_RE.fullmatch(queue_source_id):
                raise PackageError(f"source {source_id!r} has an invalid queue source ID")
            if queue_source_id in queue_source_ids:
                raise PackageError(f"audit.json repeats queue source ID {queue_source_id!r}")
            queue_source_ids.add(queue_source_id)
        contributors = source.get("contributors")
        if not isinstance(contributors, list) or not contributors:
            raise PackageError(f"source {source_id!r} must have typed contributor evidence")
        for index, contributor in enumerate(contributors):
            label = f"source {source_id!r} contributor {index}"
            expected = {"name", "role", "entity_kind", "evidence_url", "byline_evidence", "state"}
            if not isinstance(contributor, dict) or set(contributor) != expected:
                raise PackageError(f"{label} has missing or unexpected fields")
            if not isinstance(contributor.get("name"), str) or not contributor["name"].strip() or len(contributor["name"]) > 512:
                raise PackageError(f"{label} has an invalid name")
            if contributor.get("role") not in CONTRIBUTOR_ROLES:
                raise PackageError(f"{label} has an invalid role")
            if contributor.get("entity_kind") not in CONTRIBUTOR_ENTITY_KINDS:
                raise PackageError(f"{label} has an invalid entity kind")
            if contributor.get("state") not in CONTRIBUTOR_STATES:
                raise PackageError(f"{label} has an invalid evidence state")
            if not _public_https_url(contributor.get("evidence_url")):
                raise PackageError(f"{label} has an invalid HTTPS evidence URL")
            evidence = contributor.get("byline_evidence")
            if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 8192:
                raise PackageError(f"{label} needs nonempty byline evidence")

    declared_claim_json = {
        name for name in files if name.startswith("claims/") and name.endswith(".json")
    }
    expected_claim_json = {f"claims/{finding_id}.json" for finding_id in finding_ids}
    if declared_claim_json != expected_claim_json:
        raise PackageError("claim JSON files do not match the audit's finding IDs")

    result: list[dict[str, Any]] = []
    claim_ids: set[str] = set()
    for finding_id in finding_ids:
        claim_path = f"claims/{finding_id}.json"
        claim_bytes = files[claim_path]
        claim = _json_bytes(claim_bytes, claim_path)
        if not isinstance(claim, dict):
            raise PackageError(f"{claim_path} is not an object")
        claim_id = _require_id(claim.get("id"), f"{claim_path} claim ID")
        if claim_id in claim_ids:
            raise PackageError(f"duplicate claim ID {claim_id!r}")
        claim_ids.add(claim_id)
        if claim.get("finding_id") != finding_id:
            raise PackageError(f"{claim_path} points to a different audit finding")
        lean_check = claim.get("lean_check")
        expected_lean = f"claims/{finding_id}.lean"
        if not isinstance(lean_check, dict) or lean_check.get("solution_source") != expected_lean:
            raise PackageError(f"{claim_path} has an invalid Lean source binding")
        if expected_lean not in files:
            raise PackageError(f"{claim_path} references a missing Lean source")
        premises = claim.get("premises")
        if not isinstance(premises, list) or not premises:
            raise PackageError(f"{claim_path} must declare at least one premise")
        referenced_sources: set[str] = set()
        for premise in premises:
            if not isinstance(premise, dict):
                raise PackageError(f"{claim_path} contains a malformed premise")
            premise_sources = premise.get("source_ids")
            mappings = premise.get("source_mappings")
            if not isinstance(premise_sources, list) or not isinstance(mappings, list) or not mappings:
                raise PackageError(f"{claim_path} premise lacks source mappings")
            premise_sources = [
                _require_id(source_id, f"{claim_path} premise source ID")
                for source_id in premise_sources
            ]
            if len(premise_sources) != len(set(premise_sources)):
                raise PackageError(f"{claim_path} premise repeats a source ID")
            for source_id in premise_sources:
                if source_id not in source_ids:
                    raise PackageError(f"{claim_path} refers to unknown source {source_id!r}")
                referenced_sources.add(source_id)
            mapped_ids: set[str] = set()
            for mapping in mappings:
                if not isinstance(mapping, dict):
                    raise PackageError(f"{claim_path} contains a malformed source mapping")
                source_id = _require_id(mapping.get("source_id"), f"{claim_path} mapped source ID")
                if source_id not in source_ids or source_id not in premise_sources:
                    raise PackageError(f"{claim_path} mapping does not bind to a declared premise source")
                quote = mapping.get("quoted_text")
                digest = mapping.get("quoted_text_sha256")
                if not isinstance(quote, str) or not quote or not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
                    raise PackageError(f"{claim_path} has an invalid quoted-source digest")
                if _sha256(quote.encode("utf-8")) != digest:
                    raise PackageError(f"{claim_path} quoted-source digest does not match its text")
                mapped_ids.add(source_id)
            if mapped_ids != set(premise_sources):
                raise PackageError(f"{claim_path} premise source IDs and mappings differ")
        result.append(
            {
                "finding_id": finding_id,
                "claim_id": claim_id,
                "claim_path": claim_path,
                "claim_sha256": _sha256(claim_bytes),
                "source_ids": sorted(referenced_sources),
                "lean_source": expected_lean,
                "lean_source_sha256": _sha256(files[expected_lean]),
            }
        )
    return result


def verify_package(path: Path) -> dict[str, Any]:
    """Verify archive integrity and source/claim bindings without running code."""
    path = Path(path)
    if path.is_dir() and not path.is_symlink():
        files = _read_directory(path)
        artifact_kind = "directory"
        rows = [{"path": name, "sha256": _sha256(files[name])} for name in sorted(files)]
        artifact_sha256 = _sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    else:
        files, artifact_sha256 = _read_zip(path)
        artifact_kind = "zip"
    manifest_files, manifest_bytes = _load_manifest(files)
    bindings = _verify_bindings(files)
    return {
        "schema_version": 1,
        "status": "integrity_and_bindings_verified",
        "artifact_kind": artifact_kind,
        "artifact_sha256": artifact_sha256,
        "integrity_manifest_sha256": _sha256(manifest_bytes),
        "audit_sha256": manifest_files["audit.json"],
        "verified_file_count": len(manifest_files),
        "formal_proof_replay": "not_performed",
        "bindings": bindings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="audit package ZIP or extracted package directory")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    try:
        report = verify_package(args.package)
    except (PackageError, OSError, zipfile.BadZipFile) as error:
        if args.json:
            print(json.dumps({"status": "rejected", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        else:
            print(f"rejected: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    else:
        print(
            f"Verified package integrity and source/claim bindings for "
            f"{len(report['bindings'])} finding(s); artifact SHA-256 {report['artifact_sha256']}"
        )
        print("Formal proof replay was not performed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
