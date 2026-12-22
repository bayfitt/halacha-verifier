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
import sys
import time
from typing import Any

import modal


APP = modal.App("hsa-dictalm-source-reading-pilot")
MODEL_ID = "dicta-il/DictaLM-3.0-24B-Thinking-W4A16"
MODEL_REVISION = "d3a27a9344c4f2519fee18b0282f14333146036b"
MODEL_FILES = (
    (
        "model-00001-of-00003.safetensors",
        4_981_180_656,
        "ca04ee07020a269e75167ef18f4eba07d6c4472b1c7e3f48890565a067373bea",
    ),
    (
        "model-00002-of-00003.safetensors",
        4_985_413_200,
        "c7b64f97254a5d0709875f59adef00504b32ca667b2e8c49c910bdcce23fc5ed",
    ),
    (
        "model-00003-of-00003.safetensors",
        4_180_946_336,
        "d84fb9e63f0c0b38a5fb297402ead851a656a01cfcdb5fbab2fa504c1b626b77",
    ),
)
VLLM_VERSION = "0.35.0"
HF_HUB_VERSION = "2.1.1"
CUDA_IMAGE = "nvidia/cuda:12.9.0-devel-ubuntu22.04"
PILOT_SCHEMA_VERSION = 1

IMAGE = (
    modal.Image.from_registry(CUDA_IMAGE, add_python="3.12")
    .entrypoint([])
    .uv_pip_install(f"vllm=={VLLM_VERSION}", f"huggingface-hub=={HF_HUB_VERSION}")
    .env({"HF_XET_HIGH_PERFORMANCE": "1"})
)


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def parse_model_json(text: str) -> dict[str, Any]:
    """Extract exactly one valid pilot result; reject malformed/extra fields."""
    decoder = json.JSONDecoder(object_pairs_hook=_reject_duplicate_keys)
    candidates: list[dict[str, Any]] = []
    for index, character in enumerate(text):
        if character != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(value, dict):
            candidates.append(value)
    expected = {"assessment", "rationale", "uncertainty"}
    for value in reversed(candidates):
        if set(value) != expected:
            continue
        if value.get("assessment") not in {
            "supported",
            "unsupported",
            "ambiguous",
            "conflicting",
        }:
            continue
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
            continue
        uncertainty = value.get("uncertainty")
        if not isinstance(uncertainty, list) or not all(
            isinstance(item, str) for item in uncertainty
        ):
            continue
        return value
    raise ValueError("model response did not contain one valid bilingual JSON result")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def prompt_for(request: dict[str, Any]) -> tuple[list[dict[str, str]], str]:
    required = {
        "reference",
        "url",
        "version_title",
        "language",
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
    import torch
    import vllm
    import huggingface_hub
    from huggingface_hub import snapshot_download
    from vllm import LLM, SamplingParams

    if vllm.__version__ != VLLM_VERSION:
        raise RuntimeError(f"unexpected vLLM version: {vllm.__version__}")
    if huggingface_hub.__version__ != HF_HUB_VERSION:
        raise RuntimeError(
            f"unexpected huggingface_hub version: {huggingface_hub.__version__}"
        )
    messages, prompt_sha256 = prompt_for(request)
    started = time.monotonic()
    snapshot_path = Path(
        snapshot_download(repo_id=MODEL_ID, revision=MODEL_REVISION)
    )
    verified_files = []
    for name, expected_size, expected_sha256 in MODEL_FILES:
        path = snapshot_path / name
        if not path.is_file():
            raise RuntimeError(f"pinned model file is missing: {name}")
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as source:
            while chunk := source.read(8 * 1024 * 1024):
                size += len(chunk)
                digest.update(chunk)
        actual_sha256 = digest.hexdigest()
        if size != expected_size or actual_sha256 != expected_sha256:
            raise RuntimeError(f"pinned model file failed digest check: {name}")
        verified_files.append(
            {"name": name, "size_bytes": size, "sha256": actual_sha256}
        )

    manifest = {
        "model_id": MODEL_ID,
        "revision": MODEL_REVISION,
        "weights": verified_files,
    }
    model_manifest_sha256 = canonical_sha256(manifest)
    model = LLM(
        model=str(snapshot_path),
        tokenizer=str(snapshot_path),
        max_model_len=8192,
        max_num_seqs=1,
        gpu_memory_utilization=0.88,
        enforce_eager=True,
        trust_remote_code=False,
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
    gpu = torch.cuda.get_device_properties(0)
    runtime = {
        "base_image": CUDA_IMAGE,
        "python": sys.version.split()[0],
        "vllm": vllm.__version__,
        "huggingface_hub": huggingface_hub.__version__,
        "torch": torch.__version__,
        "cuda_runtime": torch.version.cuda,
        "gpu": gpu.name,
        "gpu_memory_bytes": gpu.total_memory,
        "max_model_len": 8192,
        "gpu_memory_utilization": 0.88,
        "enforce_eager": True,
        "temperature": 0,
        "top_p": 1,
        "seed": 0,
        "max_tokens": 768,
    }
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
    }
    # Return JSON text so the local Modal client does not need to import the
    # remote image's PyTorch module while unpickling a structured return value.
    return json.dumps(result_record, ensure_ascii=False, sort_keys=True)


@APP.local_entrypoint()
def main(request_file: str) -> None:
    path = Path(request_file).resolve(strict=True)
    request = json.loads(path.read_text(encoding="utf-8"))
    result_json = infer.remote(request)
    result = json.loads(result_json)
    print("PILOT_RESULT_JSON:" + json.dumps(result, ensure_ascii=False, sort_keys=True))
