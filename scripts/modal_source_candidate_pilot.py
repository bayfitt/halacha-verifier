#!/usr/bin/env python3
"""Extract unreviewed source candidates from public passages on Modal."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
from typing import Any

import modal
from dictalm_pilot_common import (
    IMAGE,
    MAX_MODEL_LEN,
    load_pinned_model,
    parse_one_json_object,
    reject_duplicate_keys,
    runtime_record,
)
from source_candidate_adapter import (
    MODEL_ID,
    MODEL_REVISION,
    PUBLIC_PILOT_REQUEST_SHA256,
    candidate_prompt_for,
    canonical_sha256,
    materialize_candidates,
    model_response_schema_for,
)


APP = modal.App("hsa-dictalm-candidate-extraction-pilot")
MAX_REQUEST_BYTES = 100_000
MAX_GENERATION_TOKENS = 1536
IMAGE = IMAGE.add_local_python_source(
    "dictalm_pilot_common", "source_candidate_adapter"
)


@APP.function(
    image=IMAGE,
    gpu="A10G",
    cpu=8,
    memory=32_768,
    timeout=600,
    name="hsa-dictalm-source-candidate-pilot",
)
def extract_candidates(request: dict[str, Any], adapter_sha256: str) -> str:
    from vllm import SamplingParams
    from vllm.sampling_params import StructuredOutputsParams

    messages, prompt_sha256 = candidate_prompt_for(request)
    started = time.monotonic()
    torch, vllm, huggingface_hub, model, manifest, model_manifest_sha256 = (
        load_pinned_model()
    )
    tokenizer = model.get_tokenizer()
    tokenized_prompt = tokenizer.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=True
    )
    prompt_tokens = len(tokenized_prompt)
    if prompt_tokens + MAX_GENERATION_TOKENS > MAX_MODEL_LEN:
        raise ValueError(
            f"candidate request needs {prompt_tokens} prompt tokens; "
            f"maximum with response allowance is {MAX_MODEL_LEN - MAX_GENERATION_TOKENS}"
        )
    outputs = model.chat(
        messages,
        sampling_params=SamplingParams(
            structured_outputs=StructuredOutputsParams(
                json=model_response_schema_for(request)
            ),
            temperature=0,
            top_p=1,
            seed=0,
            max_tokens=MAX_GENERATION_TOKENS,
        ),
        use_tqdm=False,
    )
    if len(outputs) != 1 or len(outputs[0].outputs) != 1:
        raise RuntimeError("candidate pilot inference returned an unexpected output count")
    raw_text = outputs[0].outputs[0].text
    parse_error = None
    try:
        model_response = parse_one_json_object(raw_text)
    except ValueError as exc:
        model_response = None
        parse_error = str(exc)
    runtime = runtime_record(torch, vllm, huggingface_hub)
    runtime["prompt_tokens"] = prompt_tokens
    runtime["max_generation_tokens"] = MAX_GENERATION_TOKENS
    runtime["max_tokens"] = MAX_GENERATION_TOKENS
    runtime_sha256 = canonical_sha256(runtime)
    result = None
    if model_response is not None:
        result = materialize_candidates(
            request,
            model_response,
            prompt_sha256=prompt_sha256,
            runtime_sha256=runtime_sha256,
            adapter_sha256=adapter_sha256,
            model_id=MODEL_ID,
            model_revision=MODEL_REVISION,
        )
    return json.dumps(
        {
            "candidate_output": result,
            "model_parse_error": parse_error,
            "model_manifest": manifest,
            "model_manifest_sha256": model_manifest_sha256,
            "runtime": runtime,
            "runtime_sha256": runtime_sha256,
            "raw_response_sha256": hashlib.sha256(
                raw_text.encode("utf-8")
            ).hexdigest(),
            "raw_response_text": raw_text,
            "raw_response_preserved": True,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        },
        ensure_ascii=False,
        sort_keys=True,
    )


@APP.local_entrypoint()
def main(request_file: str, output_file: str = "") -> None:
    path = Path(request_file).resolve(strict=True)
    if path.stat().st_size > MAX_REQUEST_BYTES:
        raise ValueError(f"candidate request exceeds {MAX_REQUEST_BYTES} bytes")
    request = json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys
    )
    repository_root = Path(__file__).resolve().parents[1]
    if str(repository_root) not in sys.path:
        sys.path.insert(0, str(repository_root))
    from scripts.validate_source_candidates import validate_pair, validate_request

    validate_request(request)
    if request["source"]["source_text_policy"] != "public_source":
        raise ValueError("Modal candidate pilot accepts public_source only")
    request_sha256 = canonical_sha256(request)
    if request_sha256 != PUBLIC_PILOT_REQUEST_SHA256:
        raise ValueError(
            "Modal candidate pilot accepts only the reviewed, hash-pinned "
            "public Sefaria Berakhot 2a:8 request"
        )
    adapter_files = {
        name: hashlib.sha256((Path(__file__).resolve().parent / name).read_bytes()).hexdigest()
        for name in (
            "modal_source_candidate_pilot.py",
            "dictalm_pilot_common.py",
            "source_candidate_adapter.py",
            "validate_source_candidates.py",
        )
    }
    adapter_sha256 = canonical_sha256(adapter_files)
    result = json.loads(extract_candidates.remote(request, adapter_sha256))
    candidate_output = result["candidate_output"]
    if candidate_output is None:
        experiment = {
            "model_manifest": result["model_manifest"],
            "model_manifest_sha256": result["model_manifest_sha256"],
            "runtime": result["runtime"],
            "runtime_sha256": result["runtime_sha256"],
            "raw_response_sha256": result["raw_response_sha256"],
            "raw_response_preserved": True,
            "model_parse_error": result["model_parse_error"],
            "elapsed_seconds": result["elapsed_seconds"],
            "completed_at": result["completed_at"],
            "validator_result": None,
        }
        if output_file:
            destination = Path(output_file).resolve()
            destination.parent.mkdir(parents=True, exist_ok=True)
            sidecar = destination.with_suffix(destination.suffix + ".run.json")
            raw_response_path = destination.with_suffix(destination.suffix + ".model.txt")
            raw_response_path.write_text(
                result["raw_response_text"], encoding="utf-8"
            )
            experiment["raw_response_file"] = raw_response_path.name
            sidecar.write_text(
                json.dumps(experiment, ensure_ascii=False, sort_keys=True, indent=2)
                + "\n",
                encoding="utf-8",
            )
            print(f"Raw failed model response saved to {raw_response_path}")
        raise ValueError(
            "model response did not contain one valid JSON object; "
            f"raw response SHA-256 {result['raw_response_sha256']}"
        )
    validation = validate_pair(request, candidate_output)
    experiment = {
        "model_manifest": result["model_manifest"],
        "model_manifest_sha256": result["model_manifest_sha256"],
        "runtime": result["runtime"],
        "runtime_sha256": result["runtime_sha256"],
        "raw_response_sha256": result["raw_response_sha256"],
        "raw_response_preserved": result["raw_response_preserved"],
        "elapsed_seconds": result["elapsed_seconds"],
        "completed_at": result["completed_at"],
        "validator_result": validation,
    }
    if output_file:
        destination = Path(output_file).resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(candidate_output, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n",
            encoding="utf-8",
        )
        sidecar = destination.with_suffix(destination.suffix + ".run.json")
        sidecar.write_text(
            json.dumps(experiment, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n",
            encoding="utf-8",
        )
        raw_response_path = destination.with_suffix(destination.suffix + ".model.txt")
        raw_response_path.write_text(
            result["raw_response_text"], encoding="utf-8"
        )
        experiment["raw_response_file"] = raw_response_path.name
        sidecar.write_text(
            json.dumps(experiment, ensure_ascii=False, sort_keys=True, indent=2)
            + "\n",
            encoding="utf-8",
        )
        print(f"Candidate proposal saved to {destination}")
    print(json.dumps(candidate_output, ensure_ascii=False, sort_keys=True, indent=2))
