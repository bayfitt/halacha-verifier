#!/usr/bin/env python3
"""Run a local or Modal source-analysis adapter over an audit draft.

The adapter reads one JSON request on stdin and writes one JSON result to stdout.
This script binds its mapping results to the exact packaged excerpts and claims.
It does not prove that an adapter interpreted Hebrew or Aramaic correctly.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.parse import urlsplit


ASSESSMENTS = {"supported", "unsupported", "ambiguous", "conflicting"}
LANGUAGES = {"hebrew", "aramaic", "english", "other"}
MODALITIES = {"factual", "obligation", "prohibition", "permission", "exempted", "exception", "uncertain", "other"}
MODALITY_ORDER = {name: index for index, name in enumerate(("factual", "obligation", "prohibition", "permission", "exempted", "exception", "uncertain", "other"))}
MAX_ADAPTER_OUTPUT = 20 * 1024 * 1024
AUDIT_ID = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
SOURCE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
SHA256 = re.compile(r"^[a-f0-9]{64}$")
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


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


def parse_json_without_duplicate_keys(data: str | bytes) -> Any:
    return json.loads(data, object_pairs_hook=reject_duplicate_json_keys)


def regular_file_beneath(path: Path, root: Path, label: str) -> Path:
    if path.is_symlink():
        raise ValueError(f"{label} must not be a symbolic link")
    try:
        resolved = path.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as error:
        raise ValueError(f"{label} is missing or escapes its directory") from error
    if not resolved.is_file():
        raise ValueError(f"{label} is not a regular file")
    return resolved


def claim_path_for(directory: Path, finding_id: object) -> Path:
    if not isinstance(finding_id, str) or not AUDIT_ID.fullmatch(finding_id):
        raise ValueError("audit finding has an invalid canonical ID")
    try:
        root = directory.resolve(strict=True)
        claims_path = root / "claims"
        if claims_path.is_symlink():
            raise ValueError("claims directory must not be a symbolic link")
        claims_root = claims_path.resolve(strict=True)
        claims_root.relative_to(root)
    except (OSError, ValueError) as error:
        raise ValueError("claims directory is missing or escapes the audit directory") from error
    if not claims_root.is_dir():
        raise ValueError("claims path is not a directory")
    return regular_file_beneath(claims_root / f"{finding_id}.json", claims_root, "claim file")


def snapshot_adapter(adapter: Path, digest_file: Path | None) -> tuple[bytes, str]:
    adapter_bytes = adapter.read_bytes()
    if not adapter_bytes:
        raise ValueError("source analyzer adapter file is empty")
    if digest_file is not None and digest_file.read_bytes() != adapter_bytes:
        raise ValueError("adapter digest file must be byte-identical to the invoked adapter")
    return adapter_bytes, digest_bytes(adapter_bytes)


def execute_adapter_snapshot(
    adapter_bytes: bytes,
    adapter_mode: int,
    adapter_args: list[str],
    request_bytes: bytes,
    timeout: int,
    max_output: int = MAX_ADAPTER_OUTPUT,
) -> subprocess.CompletedProcess[bytes]:
    if type(timeout) is not int or timeout < 1 or timeout > 86_400:
        raise ValueError("adapter timeout must be between 1 and 86400 seconds")
    if not hasattr(os, "memfd_create") or not hasattr(os, "MFD_ALLOW_SEALING"):
        raise ValueError("exact adapter execution requires sealable Linux memfd support")
    seal_names = ("F_ADD_SEALS", "F_SEAL_SEAL", "F_SEAL_SHRINK", "F_SEAL_GROW", "F_SEAL_WRITE")
    if any(not hasattr(fcntl, name) for name in seal_names):
        raise ValueError("exact adapter execution requires Linux memfd seals")
    if type(max_output) is not int or max_output < 1:
        raise ValueError("adapter output limit must be positive")

    adapter_fd = os.memfd_create("halacha-source-analyzer", flags=os.MFD_ALLOW_SEALING)
    try:
        with os.fdopen(os.dup(adapter_fd), "wb") as snapshot_file:
            snapshot_file.write(adapter_bytes)
            snapshot_file.flush()
        os.fchmod(adapter_fd, adapter_mode & 0o777)
        seals = (
            fcntl.F_SEAL_SEAL
            | fcntl.F_SEAL_SHRINK
            | fcntl.F_SEAL_GROW
            | fcntl.F_SEAL_WRITE
        )
        fcntl.fcntl(adapter_fd, fcntl.F_ADD_SEALS, seals)
        command = [f"/proc/self/fd/{adapter_fd}", *adapter_args]
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            pass_fds=(adapter_fd,),
            start_new_session=True,
        )
        assert process.stdin is not None
        assert process.stdout is not None

        def send_request() -> None:
            try:
                process.stdin.write(request_bytes)
                process.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
            finally:
                try:
                    process.stdin.close()
                except OSError:
                    pass

        writer = threading.Thread(target=send_request, name="adapter-stdin", daemon=True)
        writer.start()
        deadline = time.monotonic() + timeout
        output = bytearray()
        stdout_fd = process.stdout.fileno()
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ValueError(f"source analyzer timed out after {timeout} seconds")
                    if not selector.select(remaining):
                        continue
                    read_limit = min(64 * 1024, max_output + 1 - len(output))
                    chunk = os.read(stdout_fd, read_limit)
                    if not chunk:
                        break
                    output.extend(chunk)
                    if len(output) > max_output:
                        raise ValueError(f"source analyzer output exceeds the {max_output}-byte limit")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError(f"source analyzer timed out after {timeout} seconds")
            returncode = process.wait(timeout=remaining)
        except subprocess.TimeoutExpired as error:
            raise ValueError(f"source analyzer timed out after {timeout} seconds") from error
        except OSError as error:
            raise ValueError("could not complete source analyzer execution") from error
        finally:
            # The adapter leader may exit after closing stdout while a child
            # continues running in the same session. Always clean up that
            # process group after collecting the adapter's result.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
            process.stdout.close()
            writer.join(timeout=1)
        return subprocess.CompletedProcess(command, returncode, stdout=bytes(output))
    finally:
        os.close(adapter_fd)


def canonical_digest(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return digest_bytes(encoded)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = parse_json_without_duplicate_keys(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        raise ValueError(f"could not read valid JSON from {path.name}") from error
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must contain a JSON object")
    return value


def citation_for(source: dict[str, Any]) -> dict[str, Any]:
    if "author" in source:
        raise ValueError("source citations must use typed contributors instead of an untyped author field")
    allowed_fields = {"id", "title", "url", "queue_source_id", "contributors", "reference"}
    if set(source) - allowed_fields:
        raise ValueError(f"source {source.get('id', '<unknown>')} has unexpected citation fields")
    source_id = source.get("id")
    title = source.get("title")
    source_url = source.get("url")
    if not isinstance(source_id, str) or not AUDIT_ID.fullmatch(source_id):
        raise ValueError("source citation has an invalid ID")
    if not isinstance(title, str) or not title.strip():
        raise ValueError(f"source {source_id} needs a title")
    parsed_source_url = urlsplit(source_url) if isinstance(source_url, str) else None
    if (parsed_source_url is None or parsed_source_url.scheme != "https"
            or not parsed_source_url.netloc or parsed_source_url.username is not None
            or parsed_source_url.password is not None):
        raise ValueError(f"source {source_id} URL must be public HTTPS")
    result = {key: source[key] for key in ("id", "title", "url")}
    queue_source_id = source.get("queue_source_id")
    if "queue_source_id" in source:
        if not isinstance(queue_source_id, str) or not SOURCE_ID.fullmatch(queue_source_id):
            raise ValueError(f"source {source_id} has an invalid stable queue source ID")
        result["queue_source_id"] = queue_source_id
    contributors = source.get("contributors")
    if not isinstance(contributors, list) or not contributors:
        raise ValueError(f"source {source.get('id', '<unknown>')} needs typed contributor evidence")
    normalized_contributors: list[dict[str, str]] = []
    expected = {"name", "role", "entity_kind", "evidence_url", "byline_evidence", "state"}
    for index, contributor in enumerate(contributors):
        if not isinstance(contributor, dict) or set(contributor) != expected:
            raise ValueError(f"source {source.get('id', '<unknown>')} contributor {index} has unexpected fields")
        name = contributor.get("name")
        evidence_url = contributor.get("evidence_url")
        byline_evidence = contributor.get("byline_evidence")
        parsed_evidence_url = urlsplit(evidence_url) if isinstance(evidence_url, str) else None
        if not isinstance(name, str) or not name.strip() or len(name) > 512:
            raise ValueError(f"source {source.get('id', '<unknown>')} contributor {index} has an invalid name")
        if contributor.get("role") not in CONTRIBUTOR_ROLES:
            raise ValueError(f"source {source.get('id', '<unknown>')} contributor {index} has an invalid role")
        if contributor.get("entity_kind") not in CONTRIBUTOR_ENTITY_KINDS:
            raise ValueError(f"source {source.get('id', '<unknown>')} contributor {index} has an invalid entity kind")
        if contributor.get("state") not in CONTRIBUTOR_STATES:
            raise ValueError(f"source {source.get('id', '<unknown>')} contributor {index} has an invalid evidence state")
        if (parsed_evidence_url is None or parsed_evidence_url.scheme != "https"
                or not parsed_evidence_url.netloc or parsed_evidence_url.username is not None
                or parsed_evidence_url.password is not None):
            raise ValueError(f"source {source.get('id', '<unknown>')} contributor {index} evidence URL must be public HTTPS")
        if not isinstance(byline_evidence, str) or not byline_evidence.strip() or len(byline_evidence) > 8192:
            raise ValueError(f"source {source.get('id', '<unknown>')} contributor {index} needs concise byline evidence")
        normalized_contributors.append({
            "name": name,
            "role": contributor["role"],
            "entity_kind": contributor["entity_kind"],
            "evidence_url": evidence_url,
            "byline_evidence": byline_evidence,
            "state": contributor["state"],
        })
    result["contributors"] = normalized_contributors
    if source.get("reference") is not None:
        if not isinstance(source["reference"], str):
            raise ValueError(f"source {source_id} reference must be text")
        result["reference"] = source["reference"]
    return result


def localized(value: Any, label: str) -> dict[str, str]:
    if not isinstance(value, dict) or any(not isinstance(value.get(lang), str) or not value[lang].strip() for lang in ("en", "he")):
        raise ValueError(f"adapter returned an incomplete bilingual {label}")
    return {"en": value["en"], "he": value["he"]}


def build_request(audit: dict[str, Any], claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sources = {source.get("id"): source for source in audit.get("sources", []) if isinstance(source, dict)}
    queue_source_ids: set[str] = set()
    for source in sources.values():
        citation = citation_for(source)
        queue_source_id = citation.get("queue_source_id")
        if queue_source_id is not None:
            if queue_source_id in queue_source_ids:
                raise ValueError("citation records repeat a queue source ID")
            queue_source_ids.add(queue_source_id)
    rows: list[dict[str, Any]] = []
    identities: set[tuple[str, str, str, str]] = set()
    for claim in sorted(claims, key=lambda row: row["id"]):
        for premise in sorted(claim.get("premises", []), key=lambda row: row["id"]):
            source_ids = premise.get("source_ids")
            mappings = premise.get("source_mappings")
            if not isinstance(source_ids, list) or not source_ids or not isinstance(mappings, list) or not mappings:
                raise ValueError(f"claim {claim['id']} premise {premise.get('id')} needs source IDs and passage inputs")
            mapped_ids: set[str] = set()
            ordered = sorted(mappings, key=lambda row: (str(row.get("source_id", "")), str(row.get("locator", ""))))
            for mapping in ordered:
                source_id = mapping.get("source_id")
                locator = mapping.get("locator")
                language = mapping.get("language")
                quote = mapping.get("quoted_text")
                quote_digest = mapping.get("quoted_text_sha256")
                if source_id not in sources or not isinstance(locator, str) or not locator.strip():
                    raise ValueError(f"claim {claim['id']} has a mapping without a known source and locator")
                if language not in LANGUAGES or not isinstance(quote, str) or not quote.strip() or len(quote.encode("utf-8")) > 16 * 1024:
                    raise ValueError(f"claim {claim['id']} has an invalid source-language excerpt")
                if quote_digest != digest_bytes(quote.encode("utf-8")):
                    raise ValueError(f"claim {claim['id']} has a changed source excerpt fingerprint")
                identity = (claim["id"], premise["id"], source_id, locator)
                if identity in identities:
                    raise ValueError(f"claim {claim['id']} repeats a source passage mapping")
                identities.add(identity)
                mapped_ids.add(source_id)
                rows.append({
                    "claim_id": claim["id"],
                    "premise_id": premise["id"],
                    "statement": premise["statement"],
                    "formula": premise["formula"],
                    "role": premise["role"],
                    "layer": premise["layer"],
                    "source": citation_for(sources[source_id]),
                    "source_id": source_id,
                    "locator": locator,
                    "language": language,
                    "quoted_text": quote,
                    "quoted_text_sha256": quote_digest,
                })
            if mapped_ids != set(source_ids):
                raise ValueError(f"claim {claim['id']} premise {premise['id']} source IDs differ from passage inputs")
    return rows


def build_formalization_request(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for claim in sorted(claims, key=lambda row: row["id"]):
        proposition = claim.get("proposition")
        conclusion = claim.get("conclusion")
        if not isinstance(proposition, dict) or any(
            not isinstance(proposition.get(lang), str) or not proposition[lang].strip()
            for lang in ("en", "he")
        ) or not isinstance(conclusion, dict):
            raise ValueError(f"claim {claim['id']} needs bilingual prose and a conclusion formula")
        rows.append({
            "claim_id": claim["id"],
            "proposition": proposition,
            "conclusion": conclusion,
        })
    return rows


def collect_formula_atoms(formula: Any, label: str, depth: int = 0) -> set[tuple[int, str]]:
    if depth > 128 or not isinstance(formula, dict) or not isinstance(formula.get("op"), str):
        raise ValueError(f"{label} is not a bounded formula object")
    op = formula["op"]
    if op == "atom":
        atom_id = formula.get("id")
        modality = formula.get("modality")
        if type(atom_id) is not int or atom_id < 0 or atom_id > 1_000_000_000 or modality not in MODALITIES or set(formula) != {"op", "id", "modality"}:
            raise ValueError(f"{label} has an invalid atom")
        return {(atom_id, modality)}
    if op in {"truth", "falsity"}:
        if set(formula) != {"op"}:
            raise ValueError(f"{label} has unexpected formula fields")
        return set()
    if op == "not":
        if set(formula) != {"op", "value"}:
            raise ValueError(f"{label} has invalid negation fields")
        return collect_formula_atoms(formula["value"], label, depth + 1)
    if op in {"and", "or", "implies"}:
        if set(formula) != {"op", "left", "right"}:
            raise ValueError(f"{label} has invalid binary formula fields")
        return collect_formula_atoms(formula["left"], label, depth + 1) | collect_formula_atoms(formula["right"], label, depth + 1)
    raise ValueError(f"{label} uses an unsupported formula operator")


def build_atom_formalization_request(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for claim in sorted(claims, key=lambda row: row["id"]):
        used_atoms = collect_formula_atoms(claim.get("conclusion"), f"claim {claim['id']} conclusion")
        premise_occurrences: dict[tuple[int, str], list[str]] = {}
        for premise in sorted(claim.get("premises", []), key=lambda row: row["id"]):
            for key in collect_formula_atoms(premise.get("formula"), f"claim {claim['id']} premise {premise.get('id')}"):
                used_atoms.add(key)
                premise_occurrences.setdefault(key, []).append(premise["id"])
        definitions = claim.get("atom_formalizations")
        if not isinstance(definitions, list):
            raise ValueError(f"claim {claim['id']} needs an atom_formalizations array")
        observed: set[tuple[int, str]] = set()
        for atom in sorted(
            definitions,
            key=lambda row: (
                row.get("id", -1) if isinstance(row, dict) else -1,
                MODALITY_ORDER.get(row.get("modality"), 999) if isinstance(row, dict) else 999,
            ),
        ):
            if not isinstance(atom, dict):
                raise ValueError(f"claim {claim['id']} contains an invalid atom definition")
            atom_id = atom.get("id")
            modality = atom.get("modality")
            meaning = atom.get("meaning")
            key = (atom_id, modality) if type(atom_id) is int and isinstance(modality, str) else None
            if key is None or key not in used_atoms or key in observed or not isinstance(meaning, dict) or any(not isinstance(meaning.get(lang), str) or not meaning[lang].strip() for lang in ("en", "he")):
                raise ValueError(f"claim {claim['id']} has an invalid, duplicate or unused atom definition")
            observed.add(key)
            rows.append({
                "claim_id": claim["id"],
                "atom_id": atom_id,
                "modality": modality,
                "meaning": meaning,
                "occurs_in_conclusion": key in collect_formula_atoms(claim["conclusion"], f"claim {claim['id']} conclusion"),
                "premise_ids": premise_occurrences.get(key, []),
            })
        if observed != used_atoms:
            raise ValueError(f"claim {claim['id']} atom definitions do not cover exactly the atoms used by its formulas")
    return rows


def validate_adapter_result(
    result: Any,
    request_rows: list[dict[str, Any]],
    formalization_rows: list[dict[str, Any]],
    atom_formalization_rows: list[dict[str, Any]],
) -> tuple[
    dict[str, Any],
    dict[tuple[str, str, str, str], dict[str, Any]],
    dict[str, dict[str, Any]],
    dict[tuple[str, int, str], dict[str, Any]],
]:
    if not isinstance(result, dict):
        raise ValueError("source analyzer output must be a JSON object")
    for field in ("engine_id", "engine_version", "model_id"):
        if not isinstance(result.get(field), str) or not result[field].strip():
            raise ValueError(f"source analyzer output is missing {field}")
    approval_id = result.get("approval_id")
    if not isinstance(approval_id, str) or not AUDIT_ID.fullmatch(approval_id):
        raise ValueError("source analyzer output has an invalid approval_id")
    for field in (
        "model_sha256",
        "prompt_sha256",
        "runtime_toolchain_sha256",
        "evaluation_record_sha256",
    ):
        digest = result.get(field)
        if not isinstance(digest, str) or not SHA256.fullmatch(digest):
            raise ValueError(f"source analyzer output has an invalid {field}")
    temperature_milli = result.get("temperature_milli")
    if (
        result.get("deterministic_decode") is not True
        or type(temperature_milli) is not int
        or temperature_milli != 0
    ):
        raise ValueError("source analyzer must declare deterministic decoding with zero temperature")
    seed = result.get("seed")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise ValueError("source analyzer output needs a nonnegative integer seed")
    completed_at = result.get("completed_at")
    if not isinstance(completed_at, str):
        raise ValueError("source analyzer output needs completed_at")
    try:
        from datetime import datetime
        datetime.fromisoformat(completed_at.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("source analyzer completed_at is not an ISO timestamp") from error
    raw_mappings = result.get("mappings")
    if not isinstance(raw_mappings, list):
        raise ValueError("source analyzer output needs a mappings array")
    expected = {
        (row["claim_id"], row["premise_id"], row["source_id"], row["locator"])
        for row in request_rows
    }
    observed: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for mapping in raw_mappings:
        if not isinstance(mapping, dict):
            raise ValueError("source analyzer returned a non-object mapping")
        identity = tuple(mapping.get(field) for field in ("claim_id", "premise_id", "source_id", "locator"))
        if identity not in expected or identity in observed:
            raise ValueError("source analyzer returned an unknown or duplicate mapping")
        assessment = mapping.get("assessment")
        if assessment not in ASSESSMENTS:
            raise ValueError("source analyzer returned an unknown mapping assessment")
        rationale = localized(mapping.get("rationale"), "mapping rationale")
        uncertainty = mapping.get("uncertainty")
        if not isinstance(uncertainty, list):
            raise ValueError("source analyzer mapping uncertainty must be an array")
        observed[identity] = {
            "assessment": assessment,
            "rationale": rationale,
            "uncertainty": [localized(row, "uncertainty") for row in uncertainty],
        }
    if observed.keys() != expected:
        raise ValueError("source analyzer did not return exactly one result for every source passage")
    raw_formalizations = result.get("formalizations")
    if not isinstance(raw_formalizations, list):
        raise ValueError("source analyzer output needs a formalizations array")
    expected_formalizations = {row["claim_id"] for row in formalization_rows}
    observed_formalizations: dict[str, dict[str, Any]] = {}
    for row in raw_formalizations:
        if not isinstance(row, dict):
            raise ValueError("source analyzer returned a non-object proposition mapping")
        claim_id = row.get("claim_id")
        if claim_id not in expected_formalizations or claim_id in observed_formalizations:
            raise ValueError("source analyzer returned an unknown or duplicate proposition mapping")
        assessment = row.get("assessment")
        if assessment not in ASSESSMENTS:
            raise ValueError("source analyzer returned an unknown proposition-mapping assessment")
        rationale = localized(row.get("rationale"), "proposition-mapping rationale")
        uncertainty = row.get("uncertainty")
        if not isinstance(uncertainty, list):
            raise ValueError("source analyzer proposition-mapping uncertainty must be an array")
        observed_formalizations[claim_id] = {
            "assessment": assessment,
            "rationale": rationale,
            "uncertainty": [localized(item, "proposition-mapping uncertainty") for item in uncertainty],
        }
    if observed_formalizations.keys() != expected_formalizations:
        raise ValueError("source analyzer did not return exactly one proposition mapping for every claim")
    raw_atoms = result.get("atom_formalizations")
    if not isinstance(raw_atoms, list):
        raise ValueError("source analyzer output needs an atom_formalizations array")
    expected_atoms = {
        (row["claim_id"], row["atom_id"], row["modality"])
        for row in atom_formalization_rows
    }
    observed_atoms: dict[tuple[str, int, str], dict[str, Any]] = {}
    for atom in raw_atoms:
        if not isinstance(atom, dict):
            raise ValueError("source analyzer returned a non-object atom formalization")
        atom_id = atom.get("atom_id")
        identity = (atom.get("claim_id"), atom_id, atom.get("modality"))
        if type(atom_id) is not int or identity not in expected_atoms or identity in observed_atoms:
            raise ValueError("source analyzer returned an unknown or duplicate atom formalization")
        assessment = atom.get("assessment")
        if assessment not in ASSESSMENTS:
            raise ValueError("source analyzer returned an unknown atom-mapping assessment")
        rationale = localized(atom.get("rationale"), "atom-mapping rationale")
        uncertainty = atom.get("uncertainty")
        if not isinstance(uncertainty, list):
            raise ValueError("source analyzer atom-mapping uncertainty must be an array")
        observed_atoms[identity] = {
            "assessment": assessment,
            "rationale": rationale,
            "uncertainty": [localized(item, "atom-mapping uncertainty") for item in uncertainty],
        }
    if observed_atoms.keys() != expected_atoms:
        raise ValueError("source analyzer did not return exactly one result for every formal atom")
    metadata = {
        "engine_id": result["engine_id"],
        "engine_version": result["engine_version"],
        "approval_id": approval_id,
        "model_id": result["model_id"],
        "model_sha256": result["model_sha256"],
        "prompt_sha256": result["prompt_sha256"],
        "runtime_toolchain_sha256": result["runtime_toolchain_sha256"],
        "evaluation_record_sha256": result["evaluation_record_sha256"],
        "deterministic_decode": True,
        "temperature_milli": 0,
        "seed": seed,
        "completed_at": completed_at,
    }
    return metadata, observed, observed_formalizations, observed_atoms


def analysis_output_rows(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for claim in sorted(claims, key=lambda row: row["id"]):
        for premise in sorted(claim["premises"], key=lambda row: row["id"]):
            for mapping in sorted(premise["source_mappings"], key=lambda row: (row["source_id"], row["locator"])):
                rows.append({
                    "claim_id": claim["id"],
                    "premise_id": premise["id"],
                    "source_id": mapping["source_id"],
                    "locator": mapping["locator"],
                    "assessment": mapping["assessment"],
                    "rationale": mapping["rationale"],
                    "uncertainty": mapping["uncertainty"],
                })
    return rows


def formalization_output_rows(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "claim_id": claim["id"],
            "assessment": claim["proposition_formalization"]["assessment"],
            "rationale": claim["proposition_formalization"]["rationale"],
            "uncertainty": claim["proposition_formalization"]["uncertainty"],
        }
        for claim in sorted(claims, key=lambda row: row["id"])
    ]


def atom_formalization_output_rows(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for claim in sorted(claims, key=lambda row: row["id"]):
        for atom in sorted(claim["atom_formalizations"], key=lambda row: (row["id"], MODALITY_ORDER[row["modality"]])):
            rows.append({
                "claim_id": claim["id"],
                "atom_id": atom["id"],
                "modality": atom["modality"],
                "assessment": atom["assessment"],
                "rationale": atom["rationale"],
                "uncertainty": atom["uncertainty"],
            })
    return rows


def atomic_write(path: Path, value: dict[str, Any]) -> None:
    encoded = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(prefix=f".{path.name}.", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def run(directory: Path, adapter: Path, adapter_digest_file: Path | None, adapter_args: list[str], timeout: int) -> None:
    if type(timeout) is not int or timeout < 1 or timeout > 86_400:
        raise ValueError("source analyzer timeout must be between 1 and 86400 seconds")
    try:
        directory = directory.resolve(strict=True)
    except OSError as error:
        raise ValueError("audit draft directory is missing") from error
    if not directory.is_dir():
        raise ValueError("audit draft path is not a directory")
    audit_path = regular_file_beneath(directory / "audit.json", directory, "audit.json")
    audit = read_json(audit_path)
    if audit.get("material_claim_inventory_complete") is not True:
        raise ValueError("editor must attest that the material-claim inventory is complete before source analysis")
    findings = audit.get("findings")
    if not isinstance(findings, list):
        raise ValueError("audit findings must be an array")
    claims: list[dict[str, Any]] = []
    claim_paths: list[Path] = []
    finding_ids: set[str] = set()
    for finding in findings:
        if not isinstance(finding, dict):
            raise ValueError("audit finding must be an object")
        finding_id = finding.get("id")
        if not isinstance(finding_id, str) or not AUDIT_ID.fullmatch(finding_id):
            raise ValueError("audit finding has an invalid canonical ID")
        if finding_id in finding_ids:
            raise ValueError("audit repeats a finding ID")
        finding_ids.add(finding_id)
        claim_path = claim_path_for(directory, finding_id)
        claim = read_json(claim_path)
        if claim.get("finding_id") != finding_id:
            raise ValueError(f"claim {finding_id} does not match its audit finding")
        claim_paths.append(claim_path)
        claims.append(claim)
    rows = build_request(audit, claims)
    formalization_rows = build_formalization_request(claims)
    atom_formalization_rows = build_atom_formalization_request(claims)
    if not rows:
        raise ValueError("audit has no premise/source pairs to analyze")
    request = {
        "schema_version": 4,
        "mappings": rows,
        "formalizations": formalization_rows,
        "atom_formalizations": atom_formalization_rows,
    }
    request_bytes = (json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    adapter_snapshot, adapter_sha256 = snapshot_adapter(adapter, adapter_digest_file)
    completed = execute_adapter_snapshot(
        adapter_snapshot,
        adapter.stat().st_mode,
        adapter_args,
        request_bytes,
        timeout,
    )
    if completed.returncode != 0:
        raise ValueError(f"source analyzer exited with status {completed.returncode}")
    try:
        result = parse_json_without_duplicate_keys(completed.stdout)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        raise ValueError("source analyzer did not return valid JSON") from error
    metadata, outputs, formalizations, atom_formalizations = validate_adapter_result(
        result, rows, formalization_rows, atom_formalization_rows
    )

    by_identity: dict[tuple[str, str], dict[str, Any]] = {}
    for claim in claims:
        for premise in claim["premises"]:
            by_identity[(claim["id"], premise["id"])] = premise
    for row in rows:
        identity = (row["claim_id"], row["premise_id"], row["source_id"], row["locator"])
        premise = by_identity[(row["claim_id"], row["premise_id"])]
        mapping = next(m for m in premise["source_mappings"] if m["source_id"] == row["source_id"] and m["locator"] == row["locator"])
        mapping.update(outputs[identity])
    for claim in claims:
        claim["proposition_formalization"] = formalizations[claim["id"]]
        for atom in claim["atom_formalizations"]:
            identity = (claim["id"], atom["id"], atom["modality"])
            atom.update(atom_formalizations[identity])
    metadata.update({
        "adapter_sha256": adapter_sha256,
        "input_sha256": canonical_digest(request),
        "output_sha256": canonical_digest({
            "schema_version": 4,
            "mappings": analysis_output_rows(claims),
            "formalizations": formalization_output_rows(claims),
            "atom_formalizations": atom_formalization_output_rows(claims),
        }),
    })
    audit["schema_version"] = 6
    audit["source_analysis"] = metadata
    for claim_path, claim in zip(claim_paths, claims, strict=True):
        claim["schema_version"] = 6
        atomic_write(claim_path, claim)
    atomic_write(audit_path, audit)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="audit draft directory")
    parser.add_argument("--adapter", required=True, type=Path, help="local executable or Modal CLI adapter")
    parser.add_argument("--adapter-digest-file", type=Path, help="deprecated compatibility option; file must exactly match --adapter")
    parser.add_argument("--adapter-arg", action="append", default=[], help="argument passed to the adapter; repeat as needed")
    parser.add_argument("--timeout", type=int, default=1800, help="adapter timeout in seconds (default: 1800)")
    args = parser.parse_args()
    if args.timeout < 1 or args.timeout > 86_400:
        parser.error("--timeout must be between 1 and 86400 seconds")
    try:
        run(
            args.directory.resolve(),
            args.adapter.resolve(strict=True),
            args.adapter_digest_file.resolve(strict=True) if args.adapter_digest_file else None,
            args.adapter_arg,
            args.timeout,
        )
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"source analysis failed: {error}", file=sys.stderr)
        return 1
    print(f"source analysis recorded in {args.directory / 'audit.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
