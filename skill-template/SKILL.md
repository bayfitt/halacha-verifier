---
name: halacha-verifier
description: Prepare, audit, package and reproduce formal checks of source-linked halachic argument chains with Lean, cvc5 and supplemental MM0 proofs.
---

# Halacha Verifier

Use this workflow when preparing, reviewing or reproducing a formal audit of a halachic argument. The current checker uses classical propositional logic and verifies the propositions encoded in the package. Claim schema version 6 requires bilingual meanings and automated assessments for every formula atom and for the proposition-to-formula mapping, but those assessments are evidence for review rather than proofs of translation or interpretation. The checker does not authenticate a source, determine historical completeness or issue a practical ruling.

## Select and document the publication

1. Confirm the publication, named author or institution, date and original source. Eligible work includes serious new books, complete simanim or teshuvot, self-contained chapters, substantial standalone responsa and researched essays by named authors or institutions.
2. Queue each complete siman, teshuvah or self-contained chapter as its own coverage item. Record the rest of a book as separate items; never imply that one chapter covers the whole work. Keep the complete source-unit map with the audit so the selected unit can be distinguished from work that remains queued, in review or excluded. Every public record must carry `coverage.queue_ref` with the exact queue inventory and current unit; mark that queue unit `audited` with the same audit ID. The feed gate reconciles both directions.
3. Split every material conclusion into source-backed propositions and ordered links. Keep the original-language wording, translation, citation location, author attribution, edition where available, role and historical layer visible in the research record.
4. Distinguish Chazal's explicit statement from a later report, interpretation, case classification, added premise or inference. State where each later premise enters the chain. Keep unresolved text or attribution disputes unresolved.
5. Use the local Private Reader database only for research. Do not copy its files, database paths or private notes into public files. Link to public Sefaria references when suitable. Include the required notice: “Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.”

## Encode the argument

1. Give the proposition a stable ID and English and Hebrew wording. Give each premise source IDs, a claim role and a historical layer. Add a quoted passage, edition-specific locator, language and exact excerpt SHA-256 for every premise/source pair.
2. Run a pinned local or Modal adapter with `python3 scripts/run_source_analysis.py AUDIT_DIR --adapter ADAPTER --adapter-digest-file ADAPTER_SOURCE`. Treat the runner as a provenance-binding adapter protocol, not as a Hebrew/Aramaic reader. Claim schema v6 requires one bilingual `proposition_formalization` and one meaning plus automated assessment for every formula atom; source-analysis request/output schema v3 binds their exact text, formula occurrences and results by digest. The package is publishable only when every source, proposition and atom mapping is assessed `supported` with no unresolved uncertainty. This is review evidence, not a proof that the translation or semantic mapping is correct. The runner checks one bilingual reason and assessment per source passage and per distinct atom ID/modality pair. It does not fetch or authenticate a source edition, verify a quotation against that edition, validate a translation, or prove that the chosen role and historical layer are correct. The adapter, model and prompt digests are currently self-attested; do not describe them as authenticated pins. No production semantic analyzer is included yet. Audit schema v4 also requires `material_claim_inventory_complete: true`; this is an editor's assertion, not a proof that no material claim was omitted.
3. Encode each step as a formula and a link from its input node IDs to its target node ID. Keep factual, obligation, prohibition, permission, exemption, exception, uncertainty and other atoms distinct by modality. The current propositional core does not supply deontic or authority-priority rules; state those as explicit premises and do not assume a universal policy.
4. Assign each link a result and bilingual reason. `conditional` is an editorial label for a proof that depends on an added premise; state that premise in the chain. A relation label such as `interprets`, `applies_exception` or `outranks` is descriptive metadata, not proof that a source supports it.
5. For a gap or conflict, mark the earliest such link in the submitted chain and use the same bilingual reason in the finding. Explain that this is the first formally checked issue in the encoded chain, not necessarily the first historical divergence.

## Check and package

1. On Debian or Ubuntu Linux x86_64, install `build-essential bubblewrap curl git python3 tar unzip zstd` and Rust 1.99.1. Run `./scripts/install-checkers.sh` and `./scripts/install-mm0-experimental.sh`, then export `PATH="$HOME/.local/bin:${XDG_DATA_HOME:-$HOME/.local/share}/halacha-verifier/mm0/toolchain-d2ba6e7d019bdd6134dd89b477becb7fc6e71e43/bin:$PATH"` in the shell that will run the verifier. Check the primary tools with `halacha-verifier doctor --json`; doctor does not check the optional MM0 tools.
2. Create and verify the attachment with `halacha-verifier package <audit-directory> --output <audit.zip> --json`. The command fails closed and removes the output if any Lean, pinned cvc5 or eligible attached MM0 proof fails, any source mapping is unresolved, or the proposition-to-formula mapping is not supported and explained.
3. Replay a download with `halacha-verifier verify <audit.zip> --json`. Read a link chain and source-mapping explanations with `halacha-verifier explain <audit.zip> <claim-id>`.
4. Read the full report. `supported` and `conditional` require a Lean entailment proof and an unsatisfiable cvc5 counterexample query. `logical_gap` requires a Lean counterexample, a satisfiable cvc5 query and a returned model independently evaluated by Rust. `contradiction` requires a proof that the encoded inputs refute the target. `internal_inconsistency` requires a proof and solver check that the inputs have no model.
5. The Site release gate invokes the real `halacha-verifier verify <package.zip> --json` checker for linked packages, binds its report to the exact archive SHA-256 and checks claim, proposition-formalization, source-mapping, Lean-link, cvc5 and MM0 attachment-pair counts, sandbox status, exact pinned tool identities, and finding IDs/statuses. Archive replay extracts from the same staged byte snapshot whose SHA-256 the report records. The bilingual builder reuses a report for an identical archive digest within one build, while still checking each localized record against it. The browser checks feed structure but does not replay the package; formal replay happens in the checked feed build. Run `python3 scripts/check_site_formal_gate.py <verified-fixture.zip>` to prove the gate accepts a valid package and rejects tampered Lean, cvc5 identity and MM0 files.
6. Require an editor to confirm the material-claim inventory is complete, then publish only when every claim in that inventory has a checked result and the source, attribution, ordered chain and first issue have been reviewed. The verifier checks every claim that the package declares; it cannot prove that the material-claim inventory or `coverage.inventory_complete` assertion is exhaustive. Machine acceptance does not authenticate source text, attribution, or a Hebrew/Aramaic interpretation. The checked synthetic library example is not a real halachic audit.

## Verify the proof boundary

- Inspect the formula tree, generated theorem statements, proof file, source links, checker versions and binary hashes.
- Treat a cvc5 `sat` result as a gap only after the model satisfies every listed input and falsifies the target. Treat `unsat` only as a result about the formulas supplied.
- Distinguish a missing reason from a contradiction. A gap means the encoded premises do not entail the next step; a contradiction means the encoded premises entail its negation; an internal inconsistency means those premises cannot all hold together.
- Do not turn an incomplete search, missing citation or inaccessible page into a claim that no earlier source exists.
- Review every allowed package file before release. The package allowlist blocks arbitrary files but does not inspect the meaning or licensing of allowed prose.

## MM0 / MM1 / MMC status

- Lean and cvc5 remain the primary package checkers. MM1 is the MM0 authoring syntax; `mm0-rs` compiles MM1 to MMB, and `mm0-c` independently checks MMB against its MM0 specification.
- The separate identity example remains a toolchain smoke test. The package flow also generates claim-bound MM0/MM1 attachments for `supported` or `conditional` links in a bounded fragment: the target is an input formula or a conjunction tree built from the ordered inputs. Replay regenerates the exact `.mm0`/`.mm1`, checks byte equality, compiles MMB with the pinned `mm0-rs`, and checks MMB with `mm0-c` in Bubblewrap. The JSON report binds the claim, ordered link inputs, target, proof files, MMB digest, upstream commit, installer-manifest digest and binary hashes. The installer manifest is local build provenance, not a signed attestation.
- Do not treat this supplement as coverage for other entailments or for gaps, contradictions or inconsistency. Lean/cvc5 remain primary. A positive MM0 theorem cannot prove non-entailment, and no proof kernel validates the source wording, translation or completeness of the claim inventory.
- MMC is a verified-programming language/compiler project, not the halachic argument checker. Keep it outside the theorem trust path while the selected compiler-correctness proof has unproved assumptions.

## Source-discovery coverage

- The weekly discovery job scans only the endpoints in `config/sources.toml`; it is a curated watchlist, not a complete census of published halachic work. Candidates are metadata only until an editor confirms the original and the complete unit boundary.
- When an HTML index is known to list its newest issue last, `select_last_items` can keep the final matching links within `max_items`. It selects by page order; it does not establish recency. Record the primary-page evidence and check the issue number/date before queueing it. Recheck the ordering after the publisher changes its index.
- A source-discovery run is incomplete when an endpoint fails or parses incorrectly, a configured cap skips older entries, a selector returns no item, or any selected feed/index entry lacks a title or public HTTPS link—even if other entries from that endpoint were usable. Keep endpoint status and skipped counts in the report; do not publish “all new work found” from this scan.
- The queue inventory is a curated editorial list and can still miss source items. Keep the contents-page link and scope basis with each inventory. CI checks the versioned queue data, audit references and packages together; the static browser still does not replay mathematical proofs.

## Reproduce on Modal

- For Rust/Cargo builds use the shared Volume v2 `snixos-build-vol`, mounted at `/vol`, with stable caches `CARGO_HOME=/vol/cargo/halacha-verifier` and `CARGO_TARGET_DIR=/vol/cargo/halacha-verifier/target`. Keep MM0's Rust cache separate at `/vol/cargo/mm0`.
- Build the CLI after `cargo test`: the test command produces hashed test executables and may leave a plain `target/debug/halacha-verifier` binary stale.
- Run long validation with `modal run --detach local/tmp/modal_verify.py`; inspect its exact app/function call logs until the function call is terminal. Record Rust version, Debian release, architecture, `Cargo.lock` hash, source-tree hash, tool versions and artifact SHA-256.
