# Nonpublishing source-candidate extraction

Version 1 defines a narrow adapter boundary for proposing material-claim spans from explicitly supplied passages. The output is a review queue for human readers. It is not a source analysis result, formal proof, complete inventory, translation certification, historical attribution, practical ruling, or permission to publish.

## Files and validation

- `schema/source-candidate-request-v1.schema.json` describes the input. Each passage has a named edition locator, exact text and SHA-256.
- `schema/source-candidate-extraction-v1.schema.json` describes an unreviewed output. It requires a bilingual proposed proposition, exact quote and offsets, suggested source layer/argument role/attribution, bilingual rationale, and explicit uncertainty entries.
- `scripts/validate_source_candidates.py REQUEST.json OUTPUT.json` checks both schemas, request binding, one output record for each supplied passage, source-text hashes, candidate IDs, code-point offsets, exact quote equality and quote hashes.

The validator uses only the Python standard library and does not invoke a model. It rejects JSON files larger than 8 MB, requests with more than 128 passages, and individual passage texts longer than 50,000 Unicode code points.

Offsets are zero-based Python Unicode code-point indices into the exact UTF-8 text string in the request. They are not UTF-8 byte offsets. The validator rejects duplicate JSON keys, extra fields, whitespace-only localized text, a changed request, missing or extra passage IDs, invalid spans and inconsistent abstentions. Candidate IDs must be unique across the entire response. An explicit or inferred attribution must have a nonblank label; a `not_stated` or `unclear` attribution must have a null label.

The output schema fixes `review_state` to `unreviewed_candidate_proposals`, `coverage_status` to `not_assessed`, and `publication_eligible` to `false`. It has no field for a complete material-claim inventory or a halachic ruling. A valid response only shows that the response has the required shape and its quoted characters occur at the claimed offsets in the submitted request.

## What remains for a human

Before a candidate can enter a formal audit, a reviewer must compare the exact source text with the identified edition, check the source-unit boundary, decide whether the candidate is a material claim, resolve attribution and translation, edit both proposition wordings, and record omissions or disagreements. The existing claim and source-analysis schemas still require a human-authored complete-claim inventory and proposition/formula mapping. Lean, cvc5 and attached MM0 checks then establish results about those encoded formulas; they do not validate source meaning.

An output entry for every supplied passage is only request-response completeness. It does not show that the request includes every passage in a siman, teshuvah, chapter or essay, and an empty candidate list does not show that a passage contains no material claim. Hashes bind bytes; they do not authenticate a source, edition, model, prompt or reviewer.

## Handling and deployment

The validator does not fetch sources or invoke a model. `source_text_policy` is request metadata and is not, by itself, a network-control flag. A historical Modal pilot adds a stricter transfer gate: it accepts only the exact canonical request hash for the reviewed public Sefaria Berakhot 2a:8 fixture. This experiment is not part of the current HSA workflow; do not run it for this workstream. The hash gate does not authorize other passages or authenticate a model result. Do not put private Reader database files, paths or notes in a public repository. Check source terms before sending any passage to a remote service. Keep output and provenance as experiment artifacts. Never add this pilot to `config/approved-analyzers.json` based on a successful validator run.

The example in `examples/source-candidate-pilot/` includes one short Sefaria Berakhot passage and a hand-authored synthetic proposal. The fixture's prompt, runtime and adapter digests are fixed synthetic labels for this hand-authored record, not runtime provenance. The retained `scripts/modal_source_candidate_pilot.py` implementation belongs to the historical experiment and is not to be run in the current HSA workflow. Its recorded setup used a pinned DictaLM pilot on Modal with a JSON schema, temperature 0 and a fixed seed; this constrained response shape, not truth or completeness. The model proposed exact quotes while the adapter computed and verified character offsets. The CUDA image tag and transitive dependencies were not a sealed reproducible image, so the run was not an immutable-environment attestation. Neither the synthetic fixture nor the model run is gold data, an audit of Berakhot or evidence of analyzer quality.
