# Verification model

## Formal boundary

The current core is classical propositional logic. A claim is represented by a formula tree, and the Rust verifier generates both the Lean challenge and the SMT-LIB formula from that same tree. Lean checks the proof obligation. cvc5 checks the corresponding satisfiability condition. A cvc5 satisfiability result alone is not reported as a theorem: every link must also pass its Lean check, and a logical-gap model is evaluated again against the formulas in Rust.

The generated comparator configuration permits the Lean axioms `propext`, `Classical.choice` and `Quot.sound`. The pinned Lean build also runs `lake check --paranoid --json`; the proof core's `AxiomAudit.lean` prints dependencies for its examples. These assumptions are part of the proof boundary and must remain in the released checker report or CI evidence.

The separate MM0 fixture is experimental. Its `.mm0` file declares K/S, modus ponens and the identity theorem, its `.mm1` file supplies a proof, and the pinned upstream `mm0-c` kernel checks MMB. CI runs that fixture as a second proof-kernel example. No audit claim is yet exported to MM0, so the fixture adds no second-checker coverage to a published claim.

Atom IDs are local to one formalization. Their modality labels (factual, obligation, prohibition, permission, exempted, exception, uncertain or other) keep categories distinct in the encoding. The core does not derive a permission from an obligation, determine which authority outranks another, or select a halachic exception policy. Relations such as `interprets`, `adds_premise`, `applies_exception` and `outranks` are explicit audit labels; the labels do not assert that a historical source supports the relationship.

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

The formulas and the plain-language premise descriptions are separate fields. Formal acceptance does not show that a description accurately represents a source. `conditional` is an editorial classification in the package; the checker verifies the stated conditional entailment but does not decide which premise is extra.

## First issue and historical claims

The package orders argument links and records the earliest link classified as a logical gap, contradiction or internal inconsistency. It checks that the finding points to that link and uses the link's bilingual reason as its first-issue summary. This tells readers where the submitted chain first fails its stated formal standard.

That result is not by itself proof that a particular Rishon, author or institution was the first historical divergence from Chazal. Such a claim also depends on the completeness and accuracy of the source search, original text, edition, translation, attribution and interpretation. A missing source in a selected feed or a missing citation in the work is only a coverage observation; it is not a proof that no earlier source exists.

## Source reading and private material

Each formal premise points to one or more citations and records a role and historical layer. It also carries one automated source mapping per cited passage: an edition-specific locator, a short excerpt, its exact UTF-8 fingerprint, a supported/unsupported/ambiguous/conflicting assessment, and a bilingual reason. Publication blocks on unsupported, ambiguous or conflicting mappings and on unresolved uncertainty. The audit pins the analyzer, adapter, model, prompt and analysis input/output digests. The package validator checks that every premise/source mapping exists, the exact excerpt matches its digest, all citations resolve, and the recorded analysis hashes match the packaged data.

This is an automated assessment with a replayable record, not a theorem about translation. A model can confidently misread Hebrew or Aramaic; a matching hash only shows that the packaged excerpt did not change. It does not prove that the excerpt matches the cited edition or that the analyzer's mapping is semantically correct. Lean and cvc5 still prove only consequences of the formulas supplied. For publishing, an automated mapping is necessary evidence but is not a guarantee of linguistic truth. Keep uncertain readings out of the released item and show the analyzer's reasons in the downloadable proof package.

The private Reader database may be used during research. Its files, paths and private notes are excluded from the repository and package. Public citations use Sefaria links where appropriate. The required notice says: “Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.”

## Reproducibility

The checker validates the package inventory and SHA-256 manifest, refuses extra package files, runs Lean's paranoid comparator and cvc5 inside Bubblewrap, and records the pinned tool versions and binary hashes. SHA-256 is a change detector, not an authorship signature. The package command releases an archive only when every encoded material claim and link passes the checks described above.
