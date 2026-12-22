"""Pure helpers for source-candidate prompts and exact span materialization."""

from __future__ import annotations

import hashlib
import json
from typing import Any


MODEL_ID = "dicta-il/DictaLM-3.0-24B-Thinking-W4A16"
MODEL_REVISION = "d3a27a9344c4f2519fee18b0282f14333146036b"
PUBLIC_PILOT_REQUEST_SHA256 = "0791e00e15c98149dcb6d7f613a67727983736ac88ab7ec0d6ec8054dbc84497"


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def candidate_prompt_for(request: dict[str, Any]) -> tuple[list[dict[str, str]], str]:
    if request.get("schema_version") != "source-candidate-request/1":
        raise ValueError("unexpected source-candidate request schema")
    if request["source"]["source_text_policy"] != "public_source":
        raise ValueError("Modal candidate pilot accepts public_source only")
    if canonical_sha256(request) != PUBLIC_PILOT_REQUEST_SHA256:
        raise ValueError(
            "Modal candidate pilot accepts only the reviewed, hash-pinned "
            "public Sefaria Berakhot 2a:8 request"
        )
    system = (
        "You are an unreviewed source-candidate extractor, not a halachic "
        "authority. Read only the supplied passages. Do not use outside sources, "
        "do not make a practical ruling, and do not claim the candidates are "
        "complete. Propose short material propositions that the supplied "
        "passage states or whose argumentative role is explicitly visible. "
        "Keep a question distinct from an answer, a quotation distinct from "
        "the writer's own view, and an interpretation or inference distinct "
        "from an explicit statement. Preserve uncertainty. For each candidate, "
        "copy one exact, contiguous quote from its passage, including the exact "
        "Unicode characters; the local program will locate the quote and reject "
        "it if it is absent or repeated. Do not supply character offsets or "
        "hashes. If you cannot identify a candidate, return an explicit bilingual "
        "abstention reason for that passage. Return one JSON object only with "
        "exactly the top-level key passages. Each passage has passage_id, "
        "candidates and abstention. Each candidate has quote, "
        "proposed_proposition (en/he), interpretation, and uncertainties. "
        "Interpretation has claim_kind, source_layer, argument_role, "
        "attribution (status/label), and bilingual rationale. Use claim_kind "
        "one of explicit_statement, reported_view, interpretation, "
        "case_classification, added_premise, inference, unclear; source_layer "
        "one of chazal, geonim, rishonim, acharonim, contemporary_author, "
        "editorial, unclear; argument_role one of premise, conclusion, bridge, "
        "background, not_assigned, unclear; attribution status one of "
        "explicit_in_span, inferred, not_stated, unclear. Give attribution a "
        "nonblank label only for explicit_in_span or inferred; otherwise use "
        "null. Uncertainties is an array of kind and bilingual explanation, "
        "where kind is translation, attribution, scope, textual_variant, "
        "logical_role, or other. If candidates is empty, abstention must hold "
        "a bilingual reason and otherwise it must be null."
    )
    user = json.dumps(request, ensure_ascii=False, sort_keys=True)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    return messages, canonical_sha256(messages)


def model_response_schema_for(request: dict[str, Any]) -> dict[str, Any]:
    """Constrain the model's intermediate proposal to one JSON response."""
    localized = {
        "type": "object",
        "additionalProperties": False,
        "required": ["en", "he"],
        "properties": {
            "en": {"type": "string", "minLength": 1},
            "he": {"type": "string", "minLength": 1},
        },
    }
    attribution = {
        "type": "object",
        "additionalProperties": False,
        "required": ["status", "label"],
        "properties": {
            "status": {
                "enum": ["explicit_in_span", "inferred", "not_stated", "unclear"]
            },
            "label": {"type": ["string", "null"]},
        },
    }
    candidate = {
        "type": "object",
        "additionalProperties": False,
        "required": ["quote", "proposed_proposition", "interpretation", "uncertainties"],
        "properties": {
            "quote": {"type": "string", "minLength": 1},
            "proposed_proposition": localized,
            "interpretation": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "claim_kind",
                    "source_layer",
                    "argument_role",
                    "attribution",
                    "rationale",
                ],
                "properties": {
                    "claim_kind": {
                        "enum": [
                            "explicit_statement", "reported_view", "interpretation",
                            "case_classification", "added_premise", "inference", "unclear",
                        ]
                    },
                    "source_layer": {
                        "enum": [
                            "chazal", "geonim", "rishonim", "acharonim",
                            "contemporary_author", "editorial", "unclear",
                        ]
                    },
                    "argument_role": {
                        "enum": ["premise", "conclusion", "bridge", "background", "not_assigned", "unclear"]
                    },
                    "attribution": attribution,
                    "rationale": localized,
                },
            },
            "uncertainties": {
                "type": "array",
                "maxItems": 100,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["kind", "explanation"],
                    "properties": {
                        "kind": {
                            "enum": [
                                "translation", "attribution", "scope", "textual_variant",
                                "logical_role", "other",
                            ]
                        },
                        "explanation": localized,
                    },
                },
            },
        },
    }
    abstention = {
        "type": ["object", "null"],
        "additionalProperties": False,
        "required": ["en", "he"],
        "properties": {
            "en": {"type": "string", "minLength": 1},
            "he": {"type": "string", "minLength": 1},
        },
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["passages"],
        "properties": {
            "passages": {
                "type": "array",
                "minItems": len(request["passages"]),
                "maxItems": len(request["passages"]),
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["passage_id", "candidates", "abstention"],
                    "properties": {
                        "passage_id": {
                            "enum": [passage["passage_id"] for passage in request["passages"]]
                        },
                        "candidates": {
                            "type": "array",
                            "maxItems": 100,
                            "items": candidate,
                        },
                        "abstention": abstention,
                    },
                },
            }
        },
    }


def materialize_candidates(
    request: dict[str, Any],
    model_response: dict[str, Any],
    *,
    prompt_sha256: str,
    runtime_sha256: str,
    adapter_sha256: str,
    model_id: str = MODEL_ID,
    model_revision: str = MODEL_REVISION,
) -> dict[str, Any]:
    if set(model_response) != {"passages"} or not isinstance(
        model_response["passages"], list
    ):
        raise ValueError("model candidate response has an unexpected shape")

    source_passages = {item["passage_id"]: item for item in request["passages"]}
    proposed_by_id: dict[str, dict[str, Any]] = {}
    for proposal in model_response["passages"]:
        if not isinstance(proposal, dict) or set(proposal) != {
            "passage_id",
            "candidates",
            "abstention",
        }:
            raise ValueError("model passage result has an unexpected shape")
        passage_id = proposal["passage_id"]
        if passage_id not in source_passages or passage_id in proposed_by_id:
            raise ValueError(f"unknown or duplicate model passage_id: {passage_id}")
        if not isinstance(proposal["candidates"], list):
            raise ValueError(f"candidate list is not an array for {passage_id}")
        proposed_by_id[passage_id] = proposal

    if set(proposed_by_id) != set(source_passages):
        missing = sorted(set(source_passages) - set(proposed_by_id))
        raise ValueError(f"model omitted requested passage IDs: {', '.join(missing)}")

    output_passages = []
    for passage_id, source in source_passages.items():
        proposal = proposed_by_id[passage_id]
        raw_candidates = proposal["candidates"]
        abstention = proposal["abstention"]
        if raw_candidates:
            if abstention is not None:
                raise ValueError(f"candidate and abstention both supplied for {passage_id}")
            status = "candidates_proposed"
        else:
            if abstention is None:
                raise ValueError(f"empty candidate list has no abstention for {passage_id}")
            status = "abstained"

        candidates = []
        text = source["text"]
        for index, raw in enumerate(raw_candidates, start=1):
            if not isinstance(raw, dict) or set(raw) != {
                "quote",
                "proposed_proposition",
                "interpretation",
                "uncertainties",
            }:
                raise ValueError(f"candidate has an unexpected shape in {passage_id}")
            quote = raw["quote"]
            if not isinstance(quote, str) or not quote.strip():
                raise ValueError(f"candidate quote is blank in {passage_id}")
            starts = []
            cursor = 0
            while True:
                start = text.find(quote, cursor)
                if start < 0:
                    break
                starts.append(start)
                cursor = start + 1
            if len(starts) != 1:
                raise ValueError(
                    f"candidate quote must occur exactly once in {passage_id}; found {len(starts)}"
                )
            start = starts[0]
            end = start + len(quote)
            candidate_suffix = hashlib.sha256(passage_id.encode("utf-8")).hexdigest()[:8]
            candidates.append(
                {
                    "candidate_id": (
                        f"{passage_id[:60]}-{candidate_suffix}-c{index:04d}"
                    ),
                    "span": {
                        "start_char": start,
                        "end_char": end,
                        "quote": quote,
                        "quote_sha256": hashlib.sha256(
                            quote.encode("utf-8")
                        ).hexdigest(),
                    },
                    "proposed_proposition": raw["proposed_proposition"],
                    "interpretation": raw["interpretation"],
                    "uncertainties": raw["uncertainties"],
                }
            )
        output_passages.append(
            {
                "passage_id": passage_id,
                "source_text_sha256": source["text_sha256"],
                "status": status,
                "candidates": candidates,
                "abstention": abstention,
            }
        )

    return {
        "schema_version": "source-candidate-extraction/1",
        "request_sha256": canonical_sha256(request),
        "review_state": "unreviewed_candidate_proposals",
        "coverage_status": "not_assessed",
        "publication_eligible": False,
        "analyzer": {
            "id": "dictalm-source-candidate-pilot",
            "version": "1",
            "model": model_id,
            "model_revision": model_revision,
            "adapter_sha256": adapter_sha256,
            "prompt_sha256": prompt_sha256,
            "runtime_sha256": runtime_sha256,
        },
        "passages": output_passages,
    }
