# Automated source-analysis adapter

`scripts/run_source_analysis.py` connects audit drafts to a local or Modal source analyzer. The adapter receives one JSON request on stdin and returns one JSON object on stdout. The runner binds each result to the exact premise, formula, citation, locator and quoted passage, then writes the analyzer's bilingual reason and run provenance into the audit files.

Run it after adding one passage input to every premise/source pair:

```sh
python3 scripts/run_source_analysis.py path/to/audit \
  --adapter /path/to/source-analyzer
```

The adapter may be a local program or a CLI that invokes a Modal function. It must not read credentials from the audit directory or write logs there. If it sends quoted material to a remote service, configure that transfer deliberately; the runner itself does not contact a network service.

## Request

The request is a UTF-8 JSON object with `schema_version: 3`, a `mappings` array, a `formalizations` array and an `atom_formalizations` array. Each mapping entry contains:

- claim and premise IDs, bilingual premise statement, formula, role and historical layer;
- the citation ID, public URL, title, optional author and reference;
- a stable edition-specific locator, source language, quoted text and SHA-256 of that exact excerpt.

Entries are sorted by claim ID, premise ID, source ID and locator. The adapter must return exactly one result for every entry. Unknown or duplicate result keys fail the run.

Each formalization entry contains the claim ID, the exact English and Hebrew proposition text, and the exact conclusion formula from that claim. The adapter must assess whether both statements correspond to that formula and explain its reasoning in English and Hebrew. It must return exactly one formalization for each claim.

Each atom-formalization entry contains the claim ID, atom ID, modality, bilingual meaning, whether the atom occurs in the conclusion, and the sorted premise IDs whose formulas use that atom. The adapter can match those premise IDs to the source passages in `mappings`. It must assess the meaning against every occurrence and its mapped passages, explain the association in both languages, and return exactly one result for every atom. Atom identity is the pair `(atom_id, modality)`.

## Response

Return an object with `engine_id`, `engine_version`, `model_id`, `model_sha256`, `prompt_sha256`, `deterministic_decode`, `temperature_milli`, `seed`, `completed_at`, `mappings`, `formalizations` and `atom_formalizations`. Each mapping result repeats its `claim_id`, `premise_id`, `source_id` and `locator`, then adds:

```json
{
  "assessment": "supported",
  "rationale": {"en": "Plain-language reason", "he": "הסבר פשוט"},
  "uncertainty": []
}
```

Each formalization result repeats its `claim_id` and has the same three fields. It assesses the exact bilingual claim text against the conclusion formula, not the source's historical or halachic correctness.

Each atom result repeats `claim_id`, `atom_id` and `modality`, then adds `assessment`, bilingual `rationale` and `uncertainty`, using the same shape as a source mapping. The claim uses schema version 6. A claim is publishable only when each atom result is `supported` with no unresolved uncertainty.

Allowed assessments are `supported`, `unsupported`, `ambiguous` and `conflicting`. The adapter can report any result. The final package command accepts only `supported` mappings with an empty uncertainty list. A reason must explain what in the passage supports the premise and preserve whether the premise is an explicit statement, report, interpretation, classification or later inference.

The runner snapshots the exact file passed as `--adapter` into a Linux memfd, applies kernel seals that prevent writes, growth and truncation, executes that sealed snapshot, and records the SHA-256 of the same bytes. It runs the adapter in a new process group and kills that group if execution times out or exceeds the output limit. Adapter stdout is drained incrementally and stopped as soon as it exceeds 20 MiB, so the limit applies before the full response is buffered. The adapter runs with the caller's current working directory; its `argv[0]` points to the transient snapshot, so pass resource paths explicitly instead of resolving them relative to `__file__`. The legacy `--adapter-digest-file` option is optional and accepted only when its bytes are identical to the invoked adapter; a separate image descriptor is rejected. This binds the record to the local executable/script content but does not authenticate it. When the adapter invokes Modal, the remote image identity is not captured by this field; the current schema does not attest that image. The runner computes the input and output digests itself, writes claim schema version 6 and audit schema version 4 records, and does not publish an archive. The digests include each proposition and conclusion formula, every atom's bilingual meaning and occurrences, and all automated mapping assessments and reasons. It requires the editor's `material_claim_inventory_complete: true` attestation and does not create that attestation. Run `halacha-verifier package` afterward; it fails closed if a source, proposition or atom mapping is unresolved or a digest no longer matches.

## Trust boundary

The runner makes the source-analysis step automatic and auditable. It checks coverage, identifiers, quoted-text fingerprints, proposition/formula inputs, exact atom coverage, bilingual reasons, sealed adapter byte-snapshot identity, model/prompt metadata, deterministic decoding settings, and input/output digests. It enforces the adapter response limit while streaming. Model and prompt identities remain self-attested fields. A model can still make a fluent but false reading or formalization. The digests do not authenticate the adapter, the source edition or semantic correctness. The Lean/cvc5 proof checks apply only after this analysis has supplied the propositions and formulas.

For the current synthetic library example, `synthetic-fixture` metadata is deliberately not a language model. That fixture verifies the package format and is not evidence that a Hebrew/Aramaic analyzer has been selected or validated. Do not publish a real audit until a pinned local or Modal adapter produces the complete trace and its language capability has been independently assessed.

The model-selection evidence and held-out benchmark requirements are in [semantic analyzer evaluation](semantic-analyzer-evaluation.md). Current Hebrew benchmark results do not establish performance on Babylonian Aramaic or halachic source chains.
