# Nonpublishing source-candidate extraction

Version 1 defines a narrow adapter boundary for proposing material-claim spans from explicitly supplied passages. The output is a review queue for human readers. It is not a source analysis result, formal proof, complete inventory, translation certification, historical attribution, practical ruling, or permission to publish.

## Files and validation

- `schema/source-candidate-request-v1.schema.json` describes the input. Each passage has a named edition locator, exact text and SHA-256.
- `schema/source-candidate-extraction-v1.schema.json` describes an unreviewed output. It requires a bilingual proposed proposition, exact quote and offsets, suggested source layer/argument role/attribution, bilingual rationale, and explicit uncertainty entries.
- `scripts/validate_source_candidates.py REQUEST.json OUTPUT.json` checks both schemas, request binding, one output record for each supplied passage, source-text hashes, candidate IDs, code-point offsets, exact quote equality and quote hashes.

The validator uses the pinned `jsonschema` dependency. Install it into the Python environment used for the command with `python3 -m pip install -r requirements-source-candidates.txt`; its summary reports the validator version.

Offsets are zero-based Python Unicode code-point indices into the exact UTF-8 text string in the request. They are not UTF-8 byte offsets. The validator rejects duplicate JSON keys, extra fields, a changed request, missing or extra passage IDs, invalid spans and inconsistent abstentions.

The output schema fixes `review_state` to `unreviewed_candidate_proposals`, `coverage_status` to `not_assessed`, and `publication_eligible` to `false`. It has no field for a complete material-claim inventory or a halachic ruling. A valid response only shows that the response has the required shape and its quoted characters occur at the claimed offsets in the submitted request.

## What remains for a human

Before a candidate can enter a formal audit, a reviewer must compare the exact source text with the identified edition, check the source-unit boundary, decide whether the candidate is a material claim, resolve attribution and translation, edit both proposition wordings, and record omissions or disagreements. The existing claim and source-analysis schemas still require a human-authored complete-claim inventory and proposition/formula mapping. Lean, cvc5 and attached MM0 checks then establish results about those encoded formulas; they do not validate source meaning.

An output entry for every supplied passage is only request-response completeness. It does not show that the request includes every passage in a siman, teshuvah, chapter or essay, and an empty candidate list does not show that a passage contains no material claim. Hashes bind bytes; they do not authenticate a source, edition, model, prompt or reviewer.

## Handling and deployment

The validator is local and does not fetch sources or invoke a model. Do not put private Reader database files, paths or notes in a public repository. Check the source text and model service terms before sending any passage to Modal or another remote service. Keep raw model output as an experiment artifact with its exact model, prompt, runtime and decoding configuration. Never add this pilot to `config/approved-analyzers.json` based on a successful validator run.

The public example in `examples/source-candidate-pilot/` uses one short Sefaria Berakhot passage and a hand-authored synthetic proposal to demonstrate the format. It is not gold data, a model result, an audit of Berakhot or evidence of analyzer quality.
