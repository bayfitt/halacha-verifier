---
name: halacha-verifier
description: Prepare, audit, package and reproduce formal checks of source-linked halachic argument chains with Lean and cvc5.
---

# Halacha Verifier

Use this workflow when preparing, reviewing or reproducing a formal audit of a halachic argument. The current checker uses classical propositional logic and verifies the propositions encoded in the package. It does not authenticate a source, prove a Hebrew or Aramaic translation faithful, determine historical completeness or issue a practical ruling.

## Select and document the publication

1. Confirm the publication, named author or institution, date and original source. Eligible work includes serious new books, complete simanim or teshuvot, self-contained chapters, substantial standalone responsa and researched essays by named authors or institutions.
2. Queue each complete siman, teshuvah or self-contained chapter as its own coverage item. Record the rest of a book as separate items; never imply that one chapter covers the whole work.
3. Split every material conclusion into source-backed propositions and ordered links. Keep the original-language wording, translation, citation location, author attribution, edition where available, role and historical layer visible in the research record.
4. Distinguish Chazal's explicit statement from a later report, interpretation, case classification, added premise or inference. State where each later premise enters the chain. Keep unresolved text or attribution disputes unresolved.
5. Use the local Private Reader database only for research. Do not copy its files, database paths or private notes into public files. Link to public Sefaria references when suitable. Include the required notice: “Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.”

## Encode the argument

1. Give the proposition a stable ID and English and Hebrew wording. Give each premise source IDs, a claim role and a historical layer. Add a quoted passage, edition-specific locator, language and exact excerpt SHA-256 for every premise/source pair.
2. Run a pinned local or Modal source-analysis adapter with `python3 scripts/run_source_analysis.py AUDIT_DIR --adapter ADAPTER --adapter-digest-file ADAPTER_SOURCE`. It must return one bilingual reason and one assessment for each passage. Check the model, adapter and prompt digests; unresolved, unsupported, conflicting or ambiguous mappings block publication.
3. Encode each step as a formula and a link from its input node IDs to its target node ID. Keep factual, obligation, prohibition, permission, exemption, exception, uncertainty and other atoms distinct by modality. The current propositional core does not supply deontic or authority-priority rules; state those as explicit premises and do not assume a universal policy.
4. Assign each link a result and bilingual reason. `conditional` is an editorial label for a proof that depends on an added premise; state that premise in the chain. A relation label such as `interprets`, `applies_exception` or `outranks` is descriptive metadata, not proof that a source supports it.
5. For a gap or conflict, mark the earliest such link in the submitted chain and use the same bilingual reason in the finding. Explain that this is the first formally checked issue in the encoded chain, not necessarily the first historical divergence.

## Check and package

1. Install the pinned Linux checker versions with `./scripts/install-checkers.sh`. Check them with `halacha-verifier doctor --json`.
2. Create and verify the attachment with `halacha-verifier package <audit-directory> --output <audit.zip> --json`. The command fails closed and removes the output if any Lean or cvc5 check fails or any source mapping is unresolved.
3. Replay a download with `halacha-verifier verify <audit.zip> --json`. Read a link chain and source-mapping explanations with `halacha-verifier explain <audit.zip> <claim-id>`.
4. Read the full report. `supported` and `conditional` require a Lean entailment proof and an unsatisfiable cvc5 counterexample query. `logical_gap` requires a Lean counterexample, a satisfiable cvc5 query and a returned model independently evaluated by Rust. `contradiction` requires a proof that the encoded inputs refute the target. `internal_inconsistency` requires a proof and solver check that the inputs have no model.
5. Publish only if every material claim has a checked result, the ordered chain and first issue are accurate, and every automated source mapping is pinned, supported and accompanied by a bilingual reason. Machine acceptance does not prove that a Hebrew or Aramaic interpretation is correct.

## Verify the proof boundary

- Inspect the formula tree, generated theorem statements, proof file, source links, checker versions and binary hashes.
- Treat a cvc5 `sat` result as a gap only after the model satisfies every listed input and falsifies the target. Treat `unsat` only as a result about the formulas supplied.
- Distinguish a missing reason from a contradiction. A gap means the encoded premises do not entail the next step; a contradiction means the encoded premises entail its negation; an internal inconsistency means those premises cannot all hold together.
- Do not turn an incomplete search, missing citation or inaccessible page into a claim that no earlier source exists.
- Review every allowed package file before release. The package allowlist blocks arbitrary files but does not inspect the meaning or licensing of allowed prose.
