# Automated source-analysis adapter

**Workflow status:** this page describes a retained adapter protocol, not current permission to run model inference. The HSA workstream uses Luna Max agents only for scoped review assistance and does not run self-hosted inference on Debian, Doran, Modal or another host. Keep Luna Max drafts outside `source_analysis`, benchmark predictions, and gold annotations. No production semantic analyzer is approved, and the public registry remains empty.

`scripts/run_source_analysis.py` is a retained runner for future analyzer integrations. It accepts one JSON request on stdin and returns one JSON object on stdout. The runner records each result alongside the submitted premise, formula, citation, locator and quoted passage. This lets a reviewer trace what an adapter was asked to assess; it does not establish that the source is authentic or that the adapter read it correctly.

Legacy invocation reference (not for the current HSA workflow):

```sh
python3 scripts/run_source_analysis.py path/to/audit \
  --adapter /path/to/source-analyzer
```

The historical runner can invoke a local program or a CLI that calls a remote function. The runner itself does not contact a network service. It does not sandbox the adapter: the adapter runs as the caller, with the caller's environment and filesystem permissions, and can use network access available to that account. The instruction not to read credentials from the audit directory or write logs there is a requirement on the adapter, not a restriction enforced by the runner. This description is not authorization to execute it; any future inference workflow needs an explicit policy decision and complete production approval.

## Request

The request is a UTF-8 JSON object with `schema_version: 4`, a `mappings` array, a `formalizations` array and an `atom_formalizations` array. Each mapping entry contains:

- claim and premise IDs, bilingual premise statement, formula, role and historical layer;
- the citation ID, public URL, title, optional stable `queue_source_id`, typed contributor records and optional reference. `queue_source_id` preserves the queue's source identity when a publisher uses numeric IDs; it stays separate from the alpha-leading citation ID used in claim mappings. Each contributor records a name, role, entity kind, public evidence URL, byline evidence and evidence state (`publisher_page_checked`, `feed_observed` or `unverified`);
- a stable edition-specific locator, source language, quoted text and SHA-256 of that exact excerpt.

Entries are sorted by claim ID, premise ID, source ID and locator. Typed contributor records and the optional queue source ID are included as citation metadata in the request and input digest, but they are not a semantic source-to-premise assessment and the adapter's response does not verify authorship. The current coverage unit's queue source ID must match exactly one citation's `queue_source_id` in a package. A feed-observed account is not treated as an established human or institution author. The queue and Site publication gate separately require publisher-page evidence for eligible authors. The adapter must return exactly one result for every mapping entry. Unknown or duplicate result keys fail the run.

Each formalization entry contains the claim ID, the exact English and Hebrew proposition text, and the exact conclusion formula from that claim. The adapter must assess whether both statements correspond to that formula and explain its reasoning in English and Hebrew. It must return exactly one formalization for each claim.

Each atom-formalization entry contains the claim ID, atom ID, modality, bilingual meaning, whether the atom occurs in the conclusion, and the sorted premise IDs whose formulas use that atom. The adapter can match those premise IDs to the source passages in `mappings`. It must assess the meaning against every occurrence and its mapped passages, explain the association in both languages, and return exactly one result for every atom. Atom identity is the pair `(atom_id, modality)`.

## Response

Return an object with `engine_id`, `engine_version`, `approval_id`, `model_id`, `model_sha256`, `prompt_sha256`, `runtime_toolchain_sha256`, `evaluation_record_sha256`, `deterministic_decode`, `temperature_milli`, `seed`, `completed_at`, `mappings`, `formalizations` and `atom_formalizations`. The runner pins the adapter's exact bytes separately as `adapter_sha256`. The runtime and evaluation digests are metadata declarations; the runner does not inspect a Modal image or independently validate an evaluation. Each mapping result repeats its `claim_id`, `premise_id`, `source_id` and `locator`, then adds:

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

The runner snapshots the exact file passed as `--adapter` into a Linux memfd, seals it against writes, growth and truncation, executes that snapshot, and records the SHA-256 of those same bytes. This prevents a path replacement between hashing and execution from changing the main adapter file being run. It does not authenticate who supplied that file or pin the interpreter, imported modules, libraries, environment, runtime image, or remote service behavior.

The adapter inherits the caller's environment, working directory, filesystem permissions and available network access. The runner does not create a network or filesystem namespace, drop privileges, or impose CPU, memory, process-count, or filesystem-write limits. It discards adapter stderr. The CLI timeout defaults to 1800 seconds and accepts 1–86400 seconds; this is a wall-clock bound, not a CPU quota. Stdout is read incrementally and the run fails once it exceeds 20 MiB, before the full response is buffered. The runner starts the adapter in a new session and process group, then sends SIGKILL to that original group on timeout, output overflow, or I/O/wait failure. It also kills remaining members after normal stdout EOF and process exit. This is process cleanup, not a sandbox: a descendant that calls `setsid()` or otherwise moves to a different process group can escape cleanup. The adapter's `argv[0]` points to the transient snapshot, so pass resource paths explicitly instead of resolving them relative to `__file__`. The legacy `--adapter-digest-file` option is optional and accepted only when its bytes are identical to the invoked adapter; a separate image descriptor is rejected.

The runner computes `input_sha256` over the canonical request and `output_sha256` over the normalized mapping, proposition-formalization and atom-formalization records. A citation's typed contributor metadata and optional `queue_source_id` are part of the canonical input; the coverage map and its boundary evidence remain in `audit.json`, whose file digest is bound separately by the package integrity manifest. These hashes make later changes to those recorded values detectable; they do not prove that a source edition is genuine, a quote matches its cited edition, a contributor role is correct, or an assessment is true. `engine_id`, `engine_version`, `model_id`, `model_sha256`, `prompt_sha256`, decoding settings and completion time are supplied by the adapter and only checked for shape. They are self-attested metadata, not verified identities. In particular, `model_sha256` and `prompt_sha256` are not checked against an installed model or prompt, and a Modal image or remote runtime is not attested.

The runner writes claim schema version 6 and audit schema version 6 records, and does not publish an archive. The digests cover each proposition and conclusion formula, every atom's bilingual meaning and occurrences, typed contributor and queue-ID metadata in cited source records, and all normalized automated mapping assessments and reasons. It requires the editor's `material_claim_inventory_complete: true` attestation and does not create that attestation. The public Site gate checks the recorded analyzer fields against `config/approved-analyzers.json`; this registry is enforced but currently empty, so no real audit can pass the public gate. A matching allowlist entry authorizes that exact binding for publication policy purposes; it does not certify the adapter's reading. Run `halacha-verifier package` afterward; it checks package consistency and rejects unresolved mappings or changed digests. Those checks do not validate the truth of the adapter's semantic judgments.

## Trust boundary

The runner makes the source-analysis step repeatable and its submitted inputs and normalized results auditable. It checks coverage, identifiers, quoted-text fingerprints, proposition/formula inputs, exact atom coverage, bilingual reasons, sealed adapter byte-snapshot identity, metadata field shapes, deterministic-decoding declarations, and input/output digests. It enforces the adapter response limit while streaming. These checks do not authenticate the source edition, quote, model, prompt, runtime, or semantic interpretation. An adapter can return a fluent but false reading or formalization, including a false `supported` assessment. The Lean/cvc5 proof checks apply only after an analysis has supplied the propositions and formulas; they prove consequences within that encoding and do not check that the encoding faithfully represents the Hebrew or Aramaic.

For the current synthetic library example, `synthetic-fixture` metadata is deliberately not a language model. That fixture verifies the package format and is not evidence that a Hebrew/Aramaic analyzer has been selected or validated. The production approval registry is checked in and enforced, but its allowlist is empty. A complete trace or `supported` result is therefore not approval to publish a real audit. Production publication requires a versioned allowlist entry for the exact model, prompt and runtime binding, supported by a passing, independently assessed evaluation. Human review of that evaluation remains necessary; the site gate checks the recorded binding and file digest, not the evaluation's quality or truth.

The model-selection evidence and held-out benchmark requirements are in [semantic analyzer evaluation](semantic-analyzer-evaluation.md). Current Hebrew benchmark results do not establish performance on Babylonian Aramaic or halachic source chains.
