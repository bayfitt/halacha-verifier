# DictaLM public-source pilot

This example is one non-publishing smoke test for an open Hebrew/Aramaic model.
It is not a gold-labelled benchmark, production approval, or halachic audit.
The model result is a proposal for human review and does not enter the public
digest or the approved-analyzer registry.

The request uses a short source passage from [Berakhot 2a:8 on Sefaria](https://www.sefaria.org/Berakhot.2a.8),
and records the public edition title. Do not replace this request with text
from the private Reader database when running the Modal pilot.

Run from the repository root:

```sh
modal run --quiet scripts/modal_dictalm_pilot.py::main \
  --request-file examples/dictalm-public-source-pilot/request.json
```

The script pins vLLM 0.35.0 with `huggingface-hub` 2.1.1, the DictaLM 3.0 24B
W4A16 repository revision, and verifies the three official weight-file
SHA-256 digests before inference. It uses one A10G
GPU, an 8,192-token context limit, eager execution, temperature zero, and seed
zero. The CUDA image is referenced by a mutable tag and transitive PyPI
dependencies are resolved when Modal builds the image. The returned record
reports observed runtime versions but is not a sealed image attestation. No
model cache volume or persistent endpoint is created.

`result.json` preserves one observed single-passage run, its model-weight and
prompt digests, runtime versions, and the model's bilingual response. That
response matches the prewritten claim for this passage only. It does not show
that the model finds every material claim in a work, and it is not a checked
formal result or evidence for the public audit feed.
