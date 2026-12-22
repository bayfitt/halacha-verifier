#!/usr/bin/env python3
"""Run one non-publishing DictaLM source-reading pilot on Modal.

This is a smoke-test harness, not an approved source analyzer or benchmark.
The caller supplies a small JSON request containing only text it is permitted
to send to Modal. The checked-in example uses a short public Sefaria passage.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from typing import Any

import modal
from dictalm_pilot_common import (
    IMAGE,
    MODEL_ID,
    MODEL_REVISION,
    canonical_sha256,
    load_pinned_model,
    parse_one_json_object,
    reject_duplicate_keys,
    runtime_record,
)


APP = modal.App("hsa-dictalm-source-reading-pilot")
PILOT_SCHEMA_VERSION = 1
IMAGE = IMAGE.add_local_python_source("dictalm_pilot_common")


def parse_model_json(text: str) -> dict[str, Any]:
    """Extract one JSON object; reject multiple objects and malformed fields."""
    value = parse_one_json_object(text)
    expected = {"assessment", "rationale", "uncertainty"}
    if set(value) != expected:
        raise ValueError("model result has unexpected fields")
    if value.get("assessment") not in {
        "supported",
        "unsupported",
        "ambiguous",
        "conflicting",
    }:
        raise ValueError("model result has an invalid assessment")
    rationale = value.get("rationale")
    if (
        not isinstance(rationale, dict)
        or set(rationale) != {"en", "he"}
        or any(
            not isinstance(rationale[language], str)
            or not rationale[language].strip()
            for language in ("en", "he")
        )
    ):
        raise ValueError("model result needs nonempty bilingual rationale")
    uncertainty = value.get("uncertainty")
    if not isinstance(uncertainty, list) or not all(
        isinstance(item, str) for item in uncertainty
    ):
        raise ValueError("model result uncertainty must be an array of strings")
    return value


def prompt_for(request: dict[str, Any]) -> tuple[list[dict[str, str]], str]:
    required = {
        "reference",
        "url",
        "version_title",
        "language",
        "source_text_policy",
        "source_text",
        "claim_en",
        "claim_he",
    }
    if set(request) != required:
        raise ValueError("pilot input has an unexpected shape")
    if not all(
        isinstance(request[key], str) and request[key].strip()
        for key in required
    ):
        raise ValueError("pilot input fields must be nonempty strings")
    if request["source_text_policy"] != "public_source":
        raise ValueError("Modal pilot accepts only source_text_policy=public_source")
    if len(request["source_text"]) > 50_000:
        raise ValueError("pilot source passage exceeds the 50,000 character bound")
    system = (
        "You are a source-text analysis pilot, not a halachic authority. "
        "Use only the supplied source passage. Do not use outside knowledge, "
        "do not issue a practical ruling, and do not infer that a later source "
        "or tradition agrees with this passage. Decide whether the bilingual "
        "claim is directly supported by the supplied passage. If wording, "
        "translation, or scope is uncertain, use ambiguous or unsupported and "
        "explain the uncertainty. Return one JSON object only, with exactly "
        "these keys: assessment, rationale, uncertainty. assessment must be "
        "supported, unsupported, ambiguous, or conflicting. rationale must "
        "contain nonempty en and he strings. uncertainty must be an array of "
        "strings."
    )
    user = json.dumps(
        {
            "source_reference": request["reference"],
            "source_url": request["url"],
            "source_version": request["version_title"],
            "source_language": request["language"],
            "source_text_policy": request["source_text_policy"],
            "source_text": request["source_text"],
            "claim": {"en": request["claim_en"], "he": request["claim_he"]},
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    return messages, canonical_sha256(messages)


@APP.function(
    image=IMAGE,
    gpu="A10G",
    cpu=8,
    memory=32_768,
    timeout=600,
    name="hsa-dictalm-24b-public-source-pilot",
)
def infer(request: dict[str, Any]) -> str:
    from vllm import SamplingParams

    messages, prompt_sha256 = prompt_for(request)
    started = time.monotonic()
    torch, vllm, huggingface_hub, model, manifest, model_manifest_sha256 = (
        load_pinned_model()
    )
    outputs = model.chat(
        messages,
        sampling_params=SamplingParams(
            temperature=0,
            top_p=1,
            seed=0,
            max_tokens=768,
        ),
        use_tqdm=False,
    )
    if len(outputs) != 1 or len(outputs[0].outputs) != 1:
        raise RuntimeError("pilot inference returned an unexpected output count")
    raw_text = outputs[0].outputs[0].text
    result = parse_model_json(raw_text)
    runtime = runtime_record(torch, vllm, huggingface_hub)
    result_record = {
        "pilot_schema_version": PILOT_SCHEMA_VERSION,
        "status": "pilot_only_not_approved",
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "model_manifest": manifest,
        "model_manifest_sha256": model_manifest_sha256,
        "prompt_sha256": prompt_sha256,
        "raw_response_sha256": hashlib.sha256(raw_text.encode("utf-8")).hexdigest(),
        "result": result,
        "runtime": runtime,
        "runtime_sha256": canonical_sha256(runtime),
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "source_reference": request["reference"],
        "source_url": request["url"],
        "source_version_title": request["version_title"],
        "source_text_policy": request["source_text_policy"],
        "raw_response_preserved": False,
    }
    # Return JSON text so the local Modal client does not need to import the
    # remote image's PyTorch module while unpickling a structured return value.
    return json.dumps(result_record, ensure_ascii=False, sort_keys=True)


@APP.local_entrypoint()
def main(request_file: str) -> None:
    path = Path(request_file).resolve(strict=True)
    if path.stat().st_size > 100_000:
        raise ValueError("pilot request exceeds the 100,000 byte limit")
    request = json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys
    )
    prompt_for(request)
    runner_files = {
        name: hashlib.sha256((Path(__file__).resolve().parent / name).read_bytes()).hexdigest()
        for name in ("modal_dictalm_pilot.py", "dictalm_pilot_common.py")
    }
    runner_bundle_sha256 = canonical_sha256(runner_files)
    result_json = infer.remote(request)
    result = json.loads(result_json)
    result["runner_files"] = runner_files
    result["runner_bundle_sha256"] = runner_bundle_sha256
    print("PILOT_RESULT_JSON:" + json.dumps(result, ensure_ascii=False, sort_keys=True))
