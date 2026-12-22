#!/usr/bin/env python3
"""Validate a nonpublishing source-candidate extraction envelope and exact spans."""

from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]
REQUEST_SCHEMA = ROOT / "schema/source-candidate-request-v1.schema.json"
OUTPUT_SCHEMA = ROOT / "schema/source-candidate-extraction-v1.schema.json"
VALIDATOR_VERSION = version("jsonschema")


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream, object_pairs_hook=reject_duplicate_keys)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"cannot read strict JSON from {path}: {exc}") from exc


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def validate_schema(instance: Any, schema_path: Path, label: str) -> None:
    schema = read_json(schema_path)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(
        validator.iter_errors(instance),
        key=lambda error: tuple((type(part).__name__, str(part)) for part in error.absolute_path),
    )
    if errors:
        detail = "; ".join(
            f"{label}{''.join(f'[{part!r}]' for part in error.absolute_path)}: {error.message}"
            for error in errors[:20]
        )
        raise ValueError(detail)


def validate_pair(request: Any, output: Any) -> dict[str, Any]:
    validate_schema(request, REQUEST_SCHEMA, "request")
    validate_schema(output, OUTPUT_SCHEMA, "output")

    actual_request_digest = canonical_sha256(request)
    if output["request_sha256"] != actual_request_digest:
        raise ValueError("output request_sha256 does not bind the exact canonical request")

    passages = request["passages"]
    request_by_id: dict[str, dict[str, Any]] = {}
    for passage in passages:
        passage_id = passage["passage_id"]
        if passage_id in request_by_id:
            raise ValueError(f"duplicate request passage_id: {passage_id}")
        actual_text_digest = sha256_text(passage["text"])
        if passage["text_sha256"] != actual_text_digest:
            raise ValueError(f"request source text digest mismatch for {passage_id}")
        request_by_id[passage_id] = passage

    output_by_id: dict[str, dict[str, Any]] = {}
    candidate_ids: set[str] = set()
    for result in output["passages"]:
        passage_id = result["passage_id"]
        if passage_id in output_by_id:
            raise ValueError(f"duplicate output passage_id: {passage_id}")
        if passage_id not in request_by_id:
            raise ValueError(f"output contains unknown passage_id: {passage_id}")
        source_text = request_by_id[passage_id]["text"]
        source_digest = request_by_id[passage_id]["text_sha256"]
        if result["source_text_sha256"] != source_digest:
            raise ValueError(f"output source_text_sha256 mismatch for {passage_id}")

        candidates = result["candidates"]
        if result["status"] == "abstained":
            if candidates or result["abstention"] is None:
                raise ValueError(f"abstained passage must have no candidates and a reason: {passage_id}")
        elif result["status"] == "candidates_proposed":
            if not candidates or result["abstention"] is not None:
                raise ValueError(f"candidate passage must have candidates and no abstention: {passage_id}")

        for candidate in candidates:
            candidate_id = candidate["candidate_id"]
            if candidate_id in candidate_ids:
                raise ValueError(f"duplicate candidate_id: {candidate_id}")
            candidate_ids.add(candidate_id)
            span = candidate["span"]
            start = span["start_char"]
            end = span["end_char"]
            if end <= start or end > len(source_text):
                raise ValueError(f"invalid Unicode code-point offsets for candidate {candidate_id}")
            if source_text[start:end] != span["quote"]:
                raise ValueError(f"quoted span does not equal source text slice for candidate {candidate_id}")
            if sha256_text(span["quote"]) != span["quote_sha256"]:
                raise ValueError(f"quoted span digest mismatch for candidate {candidate_id}")
        output_by_id[passage_id] = result

    missing = sorted(set(request_by_id) - set(output_by_id))
    if missing:
        raise ValueError(f"output omits requested passage IDs: {', '.join(missing)}")

    return {
        "result": "structure_and_span_binding_valid",
        "request_sha256": actual_request_digest,
        "validator": f"jsonschema {VALIDATOR_VERSION}",
        "passages_checked": len(request_by_id),
        "candidate_spans_checked": len(candidate_ids),
        "coverage_completeness_assessed": False,
        "source_authenticity_assessed": False,
        "semantic_correctness_assessed": False,
        "publication_eligible": False,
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
