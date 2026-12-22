"""Shared, pinned model setup for nonpublishing DictaLM pilot adapters."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import modal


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
MAX_MODEL_LEN = 8192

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


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key}")
        value[key] = item
    return value


def parse_one_json_object(text: str) -> dict[str, Any]:
    """Parse exactly one JSON object from model text, allowing surrounding prose."""
    decoder = json.JSONDecoder(object_pairs_hook=reject_duplicate_keys)
    objects: list[Any] = []
    cursor = 0
    while cursor < len(text):
        index = text.find("{", cursor)
        if index < 0:
            break
        try:
            value, end = decoder.raw_decode(text, index)
        except (json.JSONDecodeError, ValueError):
            cursor = index + 1
            continue
        objects.append(value)
        cursor = end
    if len(objects) != 1 or not isinstance(objects[0], dict):
        raise ValueError("model response must contain exactly one JSON object")
    return objects[0]


def load_pinned_model():
    """Load the pinned model and verify the three weight shards before use."""
    import huggingface_hub
    import torch
    import vllm
    from huggingface_hub import snapshot_download
    from vllm import LLM

    if vllm.__version__ != VLLM_VERSION:
        raise RuntimeError(f"unexpected vLLM version: {vllm.__version__}")
    if huggingface_hub.__version__ != HF_HUB_VERSION:
        raise RuntimeError(f"unexpected huggingface_hub version: {huggingface_hub.__version__}")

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
    model = LLM(
        model=str(snapshot_path),
        tokenizer=str(snapshot_path),
        max_model_len=MAX_MODEL_LEN,
        max_num_seqs=1,
        gpu_memory_utilization=0.88,
        enforce_eager=True,
        trust_remote_code=False,
    )
    return (
        torch,
        vllm,
        huggingface_hub,
        model,
        manifest,
        canonical_sha256(manifest),
    )


def runtime_record(torch: Any, vllm: Any, huggingface_hub: Any) -> dict[str, Any]:
    gpu = torch.cuda.get_device_properties(0)
    return {
        "base_image": CUDA_IMAGE,
        "python": __import__("sys").version.split()[0],
        "vllm": vllm.__version__,
        "huggingface_hub": huggingface_hub.__version__,
        "torch": torch.__version__,
        "torch_cuda_build_version": torch.version.cuda,
        "gpu": gpu.name,
        "gpu_memory_bytes": gpu.total_memory,
        "max_model_len": MAX_MODEL_LEN,
        "gpu_memory_utilization": 0.88,
        "enforce_eager": True,
        "temperature": 0,
        "top_p": 1,
        "seed": 0,
        "max_tokens": 768,
    }
