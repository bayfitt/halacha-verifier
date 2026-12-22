#!/usr/bin/env python3
"""Validate candidate-extraction records using only the Python standard library."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlsplit


MAX_JSON_BYTES = 8_000_000
MAX_PASSAGES = 128
MAX_PASSAGE_CHARS = 50_000
MAX_CANDIDATES_PER_PASSAGE = 1000
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")
BAD_PERCENT_ESCAPE = re.compile(r"%(?![0-9a-fA-F]{2})")
URI_FORBIDDEN = frozenset('"<>\\^`{|}')
REQUEST_FIELDS = {"schema_version", "request_id", "source", "unit", "passages"}
SOURCE_FIELDS = {
    "work_id", "work_title", "author_or_institution", "edition", "source_url",
    "source_text_policy",
}
UNIT_FIELDS = {"unit_id", "title", "kind", "boundary_note"}
REQUEST_PASSAGE_FIELDS = {"passage_id", "language", "locator", "text", "text_sha256"}
OUTPUT_FIELDS = {
    "schema_version", "request_sha256", "review_state", "coverage_status",
    "publication_eligible", "analyzer", "passages",
}
ANALYZER_FIELDS = {
    "id", "version", "model", "model_revision", "adapter_sha256",
    "prompt_sha256", "runtime_sha256",
}
OUTPUT_PASSAGE_FIELDS = {
    "passage_id", "source_text_sha256", "status", "candidates", "abstention",
}
CANDIDATE_FIELDS = {
    "candidate_id", "span", "proposed_proposition", "interpretation", "uncertainties",
}
SPAN_FIELDS = {"start_char", "end_char", "quote", "quote_sha256"}
INTERPRETATION_FIELDS = {
    "claim_kind", "source_layer", "argument_role", "attribution", "rationale",
}
ATTRIBUTION_FIELDS = {"status", "label"}
UNCERTAINTY_FIELDS = {"kind", "explanation"}
UNIT_KINDS = {
    "source_passage", "complete_siman", "complete_teshuvah", "self_contained_chapter",
    "standalone_essay", "whole_work", "other",
}
LANGUAGES = {"hebrew", "aramaic", "hebrew_aramaic", "english", "other"}
SOURCE_POLICIES = {"public_source", "permissioned_local", "private_local", "unknown"}
CLAIM_KINDS = {
    "explicit_statement", "reported_view", "interpretation", "case_classification",
    "added_premise", "inference", "unclear",
}
SOURCE_LAYERS = {
    "chazal", "geonim", "rishonim", "acharonim", "contemporary_author", "editorial",
    "unclear",
}
ARGUMENT_ROLES = {"premise", "conclusion", "bridge", "background", "not_assigned", "unclear"}
ATTRIBUTION_STATES = {"explicit_in_span", "inferred", "not_stated", "unclear"}
UNCERTAINTY_KINDS = {
    "translation", "attribution", "scope", "textual_variant", "logical_role", "other",
}


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path: Path) -> Any:
    try:
        if path.stat().st_size > MAX_JSON_BYTES:
            raise ValueError(f"JSON file exceeds {MAX_JSON_BYTES} bytes")
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream, object_pairs_hook=reject_duplicate_keys)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"cannot read strict JSON from {path}: {exc}") from exc


def require_object(value: Any, fields: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError(f"{label} must be an object with exactly these fields: {', '.join(sorted(fields))}")
    return value


def require_nonblank(value: Any, label: str, *, max_length: int | None = None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a nonblank string")
    if max_length is not None and len(value) > max_length:
        raise ValueError(f"{label} exceeds the {max_length} character bound")
    return value


def require_https_url(value: Any, label: str) -> str:
    """Require a well-formed ASCII HTTPS URI, matching the request schema."""
    value = require_nonblank(value, label)
    try:
        value.encode("ascii")
        parsed = urlsplit(value)
        # Accessing port rejects malformed port syntax. Disallow whitespace,
        # controls, URI-forbidden punctuation, malformed percent escapes, and
        # userinfo so schema-oriented tools and this stdlib validator agree.
        _ = parsed.port
    except (UnicodeEncodeError, ValueError) as exc:
        raise ValueError(f"{label} must be a valid ASCII HTTPS URI") from exc
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or value != value.strip()
        or any(character.isspace() or ord(character) < 0x21 for character in value)
        or any(character in URI_FORBIDDEN for character in value)
        or BAD_PERCENT_ESCAPE.search(value)
    ):
        raise ValueError(f"{label} must be a valid ASCII HTTPS URI")
    return value


def require_enum(value: Any, values: set[str], label: str) -> str:
    if not isinstance(value, str) or value not in values:
        raise ValueError(f"{label} must be one of: {', '.join(sorted(values))}")
    return value


def require_digest(value: Any, label: str) -> str:
    if not isinstance(value, str) or SHA256_PATTERN.fullmatch(value) is None:
        raise ValueError(f"{label} must be a lowercase SHA-256 hex digest")
    return value


def require_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or ID_PATTERN.fullmatch(value) is None:
        raise ValueError(f"{label} has an invalid identifier")
    return value


def require_localized(value: Any, label: str) -> dict[str, str]:
    localized = require_object(value, {"en", "he"}, label)
    require_nonblank(localized["en"], f"{label}.en")
    require_nonblank(localized["he"], f"{label}.he")
    return localized


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def validate_request(request: Any) -> dict[str, dict[str, Any]]:
    request = require_object(request, REQUEST_FIELDS, "request")
    if request["schema_version"] != "source-candidate-request/1":
        raise ValueError("request has an unsupported schema_version")
    require_id(request["request_id"], "request_id")

    source = require_object(request["source"], SOURCE_FIELDS, "source")
    require_nonblank(source["work_id"], "source.work_id")
    require_localized(source["work_title"], "source.work_title")
    author = source["author_or_institution"]
    if author is not None:
        require_nonblank(author, "source.author_or_institution")
    require_nonblank(source["edition"], "source.edition")
    require_https_url(source["source_url"], "source.source_url")
    require_enum(source["source_text_policy"], SOURCE_POLICIES, "source.source_text_policy")

    unit = require_object(request["unit"], UNIT_FIELDS, "unit")
    require_nonblank(unit["unit_id"], "unit.unit_id")
    require_localized(unit["title"], "unit.title")
    require_enum(unit["kind"], UNIT_KINDS, "unit.kind")
    require_localized(unit["boundary_note"], "unit.boundary_note")

    passages = request["passages"]
    if not isinstance(passages, list) or not 1 <= len(passages) <= MAX_PASSAGES:
        raise ValueError(f"passages must contain 1 to {MAX_PASSAGES} entries")
    request_by_id: dict[str, dict[str, Any]] = {}
    for index, raw_passage in enumerate(passages):
        label = f"passages[{index}]"
        passage = require_object(raw_passage, REQUEST_PASSAGE_FIELDS, label)
        passage_id = require_id(passage["passage_id"], f"{label}.passage_id")
        if passage_id in request_by_id:
            raise ValueError(f"duplicate request passage_id: {passage_id}")
        require_enum(passage["language"], LANGUAGES, f"{label}.language")
        require_nonblank(passage["locator"], f"{label}.locator")
        text = require_nonblank(
            passage["text"], f"{label}.text", max_length=MAX_PASSAGE_CHARS
        )
        expected_digest = sha256_text(text)
        if require_digest(passage["text_sha256"], f"{label}.text_sha256") != expected_digest:
            raise ValueError(f"request source text digest mismatch for {passage_id}")
        request_by_id[passage_id] = passage
    return request_by_id


def validate_pair(request: Any, output: Any) -> dict[str, Any]:
    request_by_id = validate_request(request)
    output = require_object(output, OUTPUT_FIELDS, "output")
    if output["schema_version"] != "source-candidate-extraction/1":
        raise ValueError("output has an unsupported schema_version")
    request_digest = canonical_sha256(request)
    if require_digest(output["request_sha256"], "output.request_sha256") != request_digest:
        raise ValueError("output request_sha256 does not bind the exact canonical request")
    if output["review_state"] != "unreviewed_candidate_proposals":
        raise ValueError("output review_state must remain unreviewed")
    if output["coverage_status"] != "not_assessed":
        raise ValueError("output coverage_status must remain not_assessed")
    if output["publication_eligible"] is not False:
        raise ValueError("output publication_eligible must be false")

    analyzer = require_object(output["analyzer"], ANALYZER_FIELDS, "output.analyzer")
    for field in ("id", "version", "model", "model_revision"):
        require_nonblank(analyzer[field], f"output.analyzer.{field}")
    for field in ("adapter_sha256", "prompt_sha256", "runtime_sha256"):
        require_digest(analyzer[field], f"output.analyzer.{field}")

    results = output["passages"]
    if not isinstance(results, list) or not 1 <= len(results) <= MAX_PASSAGES:
        raise ValueError(f"output.passages must contain 1 to {MAX_PASSAGES} entries")
    output_by_id: dict[str, dict[str, Any]] = {}
    candidate_ids: set[str] = set()
    for index, raw_result in enumerate(results):
        label = f"output.passages[{index}]"
        result = require_object(raw_result, OUTPUT_PASSAGE_FIELDS, label)
        passage_id = require_id(result["passage_id"], f"{label}.passage_id")
        if passage_id in output_by_id:
            raise ValueError(f"duplicate output passage_id: {passage_id}")
        if passage_id not in request_by_id:
            raise ValueError(f"output contains unknown passage_id: {passage_id}")
        source = request_by_id[passage_id]
        if require_digest(result["source_text_sha256"], f"{label}.source_text_sha256") != source["text_sha256"]:
            raise ValueError(f"output source_text_sha256 mismatch for {passage_id}")

        status = require_enum(
            result["status"], {"candidates_proposed", "abstained"}, f"{label}.status"
        )
        candidates = result["candidates"]
        if not isinstance(candidates, list) or len(candidates) > MAX_CANDIDATES_PER_PASSAGE:
            raise ValueError(f"{label}.candidates must be an array of at most {MAX_CANDIDATES_PER_PASSAGE}")
        abstention = result["abstention"]
        if status == "abstained":
            if candidates or abstention is None:
                raise ValueError(f"abstained passage needs an empty list and a reason: {passage_id}")
            abstention_record = require_object(abstention, {"reason"}, f"{label}.abstention")
            require_localized(abstention_record["reason"], f"{label}.abstention.reason")
        else:
            if not candidates or abstention is not None:
                raise ValueError(f"candidate passage needs candidates and no abstention: {passage_id}")

        source_text = source["text"]
        for candidate_index, raw_candidate in enumerate(candidates):
            candidate_label = f"{label}.candidates[{candidate_index}]"
            candidate = require_object(raw_candidate, CANDIDATE_FIELDS, candidate_label)
            candidate_id = require_id(candidate["candidate_id"], f"{candidate_label}.candidate_id")
            if candidate_id in candidate_ids:
                raise ValueError(f"duplicate candidate_id across output: {candidate_id}")
            candidate_ids.add(candidate_id)

            span = require_object(candidate["span"], SPAN_FIELDS, f"{candidate_label}.span")
            start = span["start_char"]
            end = span["end_char"]
            if type(start) is not int or type(end) is not int or start < 0 or end <= start or end > len(source_text):
                raise ValueError(f"invalid Unicode code-point offsets for {candidate_id}")
            quote = require_nonblank(span["quote"], f"{candidate_label}.span.quote")
            if source_text[start:end] != quote:
                raise ValueError(f"quoted span does not equal source text slice for {candidate_id}")
            if require_digest(span["quote_sha256"], f"{candidate_label}.span.quote_sha256") != sha256_text(quote):
                raise ValueError(f"quoted span digest mismatch for {candidate_id}")

            require_localized(candidate["proposed_proposition"], f"{candidate_label}.proposed_proposition")
            interpretation = require_object(
                candidate["interpretation"], INTERPRETATION_FIELDS,
                f"{candidate_label}.interpretation",
            )
            require_enum(interpretation["claim_kind"], CLAIM_KINDS, f"{candidate_label}.claim_kind")
            require_enum(interpretation["source_layer"], SOURCE_LAYERS, f"{candidate_label}.source_layer")
            require_enum(interpretation["argument_role"], ARGUMENT_ROLES, f"{candidate_label}.argument_role")
            attribution = require_object(
                interpretation["attribution"], ATTRIBUTION_FIELDS,
                f"{candidate_label}.attribution",
            )
            attribution_status = require_enum(
                attribution["status"], ATTRIBUTION_STATES,
                f"{candidate_label}.attribution.status",
            )
            if attribution_status in {"explicit_in_span", "inferred"}:
                require_nonblank(attribution["label"], f"{candidate_label}.attribution.label")
            elif attribution["label"] is not None:
                raise ValueError(
                    f"{candidate_label}.attribution.label must be null when status is {attribution_status}"
                )
            require_localized(interpretation["rationale"], f"{candidate_label}.rationale")

            uncertainties = candidate["uncertainties"]
            if not isinstance(uncertainties, list):
                raise ValueError(f"{candidate_label}.uncertainties must be an array")
            for uncertainty_index, raw_uncertainty in enumerate(uncertainties):
                uncertainty_label = f"{candidate_label}.uncertainties[{uncertainty_index}]"
                uncertainty = require_object(raw_uncertainty, UNCERTAINTY_FIELDS, uncertainty_label)
                require_enum(uncertainty["kind"], UNCERTAINTY_KINDS, f"{uncertainty_label}.kind")
                require_localized(uncertainty["explanation"], f"{uncertainty_label}.explanation")

        output_by_id[passage_id] = result

    missing = sorted(set(request_by_id) - set(output_by_id))
    if missing:
        raise ValueError(f"output omits requested passage IDs: {', '.join(missing)}")
    return {
        "result": "structure_and_span_binding_valid",
        "request_sha256": request_digest,
        "passages_checked": len(request_by_id),
        "candidate_spans_checked": len(candidate_ids),
        "coverage_completeness_assessed": False,
        "source_authenticity_assessed": False,
        "semantic_correctness_assessed": False,
        "publication_eligible": False,
        "validator": "python-stdlib",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path, help="source-candidate-request/1 JSON")
    parser.add_argument("output", type=Path, help="source-candidate-extraction/1 JSON")
    args = parser.parse_args()
    try:
        summary = validate_pair(read_json(args.request), read_json(args.output))
    except ValueError as exc:
        print(json.dumps({"result": "rejected", "reason": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
