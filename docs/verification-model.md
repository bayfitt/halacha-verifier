# Verification model

## Formal boundary

The current core is classical propositional logic. A claim is represented by a formula tree, and the Rust verifier generates both the Lean challenge and the SMT-LIB formula from that same tree. Lean checks the proof obligation. cvc5 checks the corresponding satisfiability condition. A cvc5 satisfiability result alone is not reported as a theorem: every link must also pass its Lean check, and a logical-gap model is evaluated again against the formulas in Rust.

The generated comparator configuration permits the Lean axioms `propext`, `Classical.choice` and `Quot.sound`. The pinned Lean build also runs `lake check --paranoid --json`; the proof core's `AxiomAudit.lean` prints dependencies for its examples. These assumptions are part of the proof boundary and must remain in the released checker report or CI evidence.

MM0 adds claim-bound supplementary checks for a bounded positive fragment. For an eligible `supported` or `conditional` link, the package generator can prove the target when it is one of the link inputs or a conjunction tree built from them. It declares one exact input formula per axiom and uses a conjunction-introduction rule. Replay regenerates the `.mm0` and `.mm1` files from the claim JSON, compiles the proof to MMB and checks MMB with the pinned MM0 C kernel in Bubblewrap. The report binds each result to the exact claim, ordered inputs, target, generated sources, MMB digest, upstream commit and binary hashes.

This extra check does not cover every supported formula and cannot prove non-entailment, contradiction or inconsistency. Lean and cvc5 remain the primary checks. A passing MM0 theorem still proves only a relation among encoded formulas; it does not establish a source reading, translation or complete claim inventory. Schema version 4 requires the editor's `material_claim_inventory_complete: true` attestation before packaging; the checker can validate the field, not the completeness claim itself. MMC remains outside the trust path: it is a programming-language/compiler project, not the halachic argument prover, and the current compiler proof has an admitted axiom.

Atom IDs are local to one formalization. Claim schema 6 requires an English and Hebrew meaning and an assessed rationale for every atom ID/modality pair used in a formula. Each assessment is tied to the conclusion occurrence and the premise IDs that use the atom, and those premise IDs resolve to the source-mapped excerpts. This makes the symbol table inspectable and digest-bound; it still does not prove the model or editor interpreted the source correctly. Modality labels (factual, obligation, prohibition, permission, exempted, exception, uncertain or other) keep categories distinct in the encoding. The core does not derive a permission from an obligation, determine which authority outranks another, or select a halachic exception policy. Relations such as `interprets`, `adds_premise`, `applies_exception` and `outranks` are explicit audit labels; the labels do not assert that a historical source supports the relationship.

## What each result means

For each ordered link, let `P` be the conjunction of its listed input formulas and `C` its target formula.

| Result | Machine obligation | Plain-language meaning |
| --- | --- | --- |
| `supported` | Lean proves `P → C`; cvc5 finds `P ∧ ¬C` unsatisfiable. | The encoded conclusion follows from the encoded inputs. |
| `conditional` | The same entailment check as `supported`. | The conclusion follows only with an additional premise shown in the chain; the reviewer explains that condition. |
| `logical_gap` | Lean proves a counterexample exists; cvc5 finds `P ∧ ¬C` satisfiable; Rust checks the returned model. | The listed inputs can be true while the target is false. The link does not follow from those inputs alone. |
| `contradiction` | Lean proves `P → ¬C`; cvc5 finds `P ∧ C` unsatisfiable. | The listed inputs conflict with the target conclusion. |
| `internal_inconsistency` | Lean proves that `P` has no model; cvc5 finds `P` unsatisfiable. | The listed inputs cannot all be true in the encoded logic. |

For `supported`, `conditional` and `contradiction`, cvc5 also checks that the input premises have at least one model. This prevents an inconsistent premise set from making an entailment or refutation pass only by vacuous logic. An unsatisfiable input set must be reported as `internal_inconsistency`.

The formulas and their plain-language descriptions are separate fields. Each claim now records an automated bilingual assessment of whether its proposition corresponds to its conclusion formula, and the input/output digests bind that assessment to the exact text and formula. This makes the formalization step visible and reviewable; it does not turn translation or interpretation into a theorem, and the verifier does not rerun the analyzer. Formal acceptance does not show that a premise description accurately represents a source. `conditional` is an editorial classification in the package; the checker verifies the stated conditional entailment but does not decide which premise is extra.

## First issue and historical claims

The package orders argument links and records the earliest link classified as a logical gap, contradiction or internal inconsistency. It checks that the finding points to that link and uses the link's bilingual reason as its first-issue summary. This tells readers where the submitted chain first fails its stated formal standard.

That result is not by itself proof that a particular Rishon, author or institution was the first historical divergence from Chazal. Such a claim also depends on the completeness and accuracy of the source search, original text, edition, translation, attribution and interpretation. A missing source in a selected feed or a missing citation in the work is only a coverage observation; it is not a proof that no earlier source exists.

## Source reading and private material

Each formal premise points to one or more citations and records a role and historical layer. It also carries one automated source mapping per cited passage: an edition-specific locator, a short excerpt, its exact UTF-8 fingerprint, a supported/unsupported/ambiguous/conflicting assessment, and a bilingual reason. Publication blocks on unsupported, ambiguous or conflicting mappings and on unresolved uncertainty. The audit pins the analyzer, adapter, model, prompt and analysis input/output digests. The package validator checks that every premise/source mapping exists, the exact excerpt matches its digest, all citations resolve, and the recorded analysis hashes match the packaged data.

This is an automated assessment with a replayable record, not a theorem about translation. A model can confidently misread Hebrew or Aramaic; a matching hash only shows that the packaged excerpt did not change. It does not prove that the excerpt matches the cited edition or that the analyzer's mapping is semantically correct. Lean and cvc5 still prove only consequences of the formulas supplied. For publishing, an automated mapping is necessary evidence but is not a guarantee of linguistic truth. Keep uncertain readings out of the released item and show the analyzer's reasons in the downloadable proof package.

The private Reader database may be used during research. Its files, paths and private notes are excluded from the repository and package. Public citations use Sefaria links where appropriate. The required notice says: “Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.”

## Reproducibility

The checker validates the package inventory and SHA-256 manifest, refuses extra package files, runs Lean's paranoid comparator, the exact pinned Linux x86_64 cvc5 1.5.0 binary, and attached MM0 proofs inside Bubblewrap, and records checker versions and binary hashes. The cvc5 hash is checked against the release binary installed from the checksum-pinned archive. SHA-256 is a change detector, not an authorship signature. The package command releases an archive only when every encoded material claim and link passes the checks described above.
