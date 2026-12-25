# What the verification checks

## The question the formal proof answers

The checker represents each argument step as a finite classical propositional formula. Let **P** be the formulas listed as the step's inputs, and **C** its target. Atoms are symbols such as “the library opens Monday” or “opening Tuesday is required.” Their IDs are local to that claim; the logic does not know what a symbol means unless a reader looks at the bilingual description.

For each step, the formal question is: **do these encoded inputs force this encoded target?** The answer is about the formulas in the package. It does not establish that a quotation, translation, premise, or halachic classification is correct.

The Rust checker reads the submitted formula tree and renders it as a Lean theorem statement and an SMT-LIB query. Lean and cvc5 check those generated forms. The Rust renderers are part of the trusted application code; the project does not formally prove that each renderer preserves the formula tree's meaning. The checkers do not independently infer formulas from Hebrew or Aramaic.

## What each layer checks

| Layer | What it checks | What it does not establish |
| --- | --- | --- |
| Rust package checker | The package structure, links, formula references, source-mapping fields, digests, and required reports. It renders the Lean and cvc5 obligations from the submitted formula tree. | That its renderers are bug-free, that an editor's material-claim inventory is complete, or that a source is represented correctly. Completeness is an attestation the checker can require, not prove. |
| Lean | A supplied Lean proof term for each generated theorem statement, checked by Lean under the configured axiom allowlist and paranoid comparator. The comparator masks `/srv` before rebinding its staged project and pinned toolchain paths. | That the formulas match the source or that the conclusion is halachically correct. |
| cvc5 | Satisfiability of the generated formulas. It checks premises for consistency and, for a gap, returns models for both truth values of the conclusion. Its binary, query digests, and results are recorded. | The returned UNSAT judgment is not separately checked as a proof certificate by another kernel. |
| Rust model check | Independently evaluates each cvc5 model against the submitted premise and conclusion formulas. | The meanings assigned to the formula atoms. |
| MM0 | An additional check by the pinned MM0 reference checker for a narrow fragment of positive entailments, described below. | Textual interpretation, source authenticity, historical completeness, or every possible claim formula. |

The generated Lean comparator permits the standard axioms `propext`, `Classical.choice`, and `Quot.sound`; the pinned build also runs in paranoid mode. These assumptions are part of the proof boundary. A passing Lean proof is a proof of the generated theorem under that stated environment.

The cvc5 check is a separate SAT/SMT result, not a Lean theorem. For its SAT models, the verifier asks cvc5 to check the model and then evaluates the model again in Rust. For UNSAT results, the package records the exact query and the pinned cvc5 binary digest, but does not produce or independently check a cvc5 proof certificate.

## The five result labels

For every step, **P** is the conjunction of its listed input formulas and **C** is its target. The words “supported” and “contradiction” below describe the encoded formulas, not the truth of a source reading.

| Label | Required formal result | Plain-language meaning |
| --- | --- | --- |
| `supported` | Lean proves that P entails C. cvc5 finds P ∧ ¬C unsatisfiable, and separately confirms P is satisfiable. | Whenever all listed inputs are true, the encoded target is true. |
| `conditional` | The same entailment and premise-consistency checks as `supported`. | The reviewer marks this link as depending on an added or conditional premise in the chain. The checker verifies the stated implication; it does not decide which premise is extra or whether the condition is historically justified. |
| `logical_gap` | Lean proves `UnderDetermined`: one model satisfies P and ¬C, and another satisfies P and C. cvc5 finds both P ∧ ¬C and P ∧ C satisfiable, and Rust checks both returned models. | The inputs allow the target to be false and also allow it to be true. The inputs alone do not settle the target. |
| `contradiction` | Lean proves that P entails ¬C. cvc5 confirms P is satisfiable but finds P ∧ C unsatisfiable. | The inputs can all be true, but then the target cannot be true. This conflicts with the target; it is stronger than merely failing to derive it. |
| `internal_inconsistency` | Lean proves P has no model. cvc5 finds P unsatisfiable. | The listed inputs cannot all be true together in the encoded logic. This is reported separately because inconsistent premises must not be used to claim a non-vacuous entailment or contradiction. |

A single model where P is true and C is false shows only that P does not entail C. It does not show whether P instead forces not-C. That is why `logical_gap` requires models on **both** sides. If P is satisfiable but every P-model makes C false, the result is `contradiction`. If P has no model at all, the result is `internal_inconsistency`.

For example, “the library opens Monday” does not by itself prove that it opens both Monday and Tuesday. A gap requires one possible model with Monday open and Tuesday closed, and another with both days open. If the inputs also say “Tuesday is closed,” then the target “Tuesday is open” conflicts with those inputs. If the inputs themselves say both “Tuesday is open” and “Tuesday is closed,” they are inconsistent.

## Where text interpretation enters

Before the formula checks, the package records a chain from source material to formal symbols:

1. A citation identifies a work and URL. A source mapping records a passage locator, an excerpt, a hash of that exact excerpt, and an automated assessment and rationale for mapping the passage to a premise.
2. A bilingual proposition description is mapped to the conclusion formula. Each atom used in the formulas has a bilingual meaning and an assessment explaining how that meaning corresponds to the formula occurrences and mapped sources.
3. The argument chain lists the ordered inferences and classifies each link.

The analyzer, adapter, model, prompt, input, and output are identified and digest-bound in the package. The checker validates the recorded fields, hashes, source references, formula structure, and publication conditions. It does not prove that an analyzer's “supported” assessment is linguistically right; a hash proves only that the hashed bytes have not changed. In particular, the checker does not prove that an excerpt matches the cited edition, that a locator points to that excerpt, or that a translation captures the author's intent.

Publication requires source mappings and formalization assessments marked supported, with no unresolved uncertainty. This is a gate over recorded automated assessments, not a theorem about Hebrew, Aramaic, translation, attribution, or halacha. The assessment reasons should be included in the downloadable audit package so a reader or another agent can inspect them.

Atom modalities such as factual, obligation, prohibition, permission, exception, and uncertainty keep different kinds of propositions separate in the encoding. The core does not infer permission from obligation, select which authority outranks another, or apply a halachic exception policy. Labels such as `interprets`, `adds_premise`, `applies_exception`, and `outranks` describe a submitted audit relation; the checker does not prove the historical source supports that label.

## The first issue in the submitted chain

The package orders argument links and points to the earliest link marked `logical_gap`, `contradiction`, or `internal_inconsistency`. This is the first formally checked problem in the **submitted** chain:

- A gap means the link's inputs leave the target open; the report should identify the missing reason or premise.
- A contradiction means the inputs and target cannot both hold, even though the inputs can hold together.
- An internal inconsistency means the inputs conflict with each other.

These are different from an unsupported source mapping. A source mapping is an assessment of whether a passage supports a premise. A logical gap is a result about whether the listed premises imply the next formula. The checker may block publication when a source mapping is marked unsupported or uncertain, but it cannot prove that an interpretation is right merely because the mapping is marked supported.

If a work introduces a new premise, the audit can label the premise `added_premise` and the relation `adds_premise`, then show where it enters the chain. Those labels and the cited text let readers inspect the claim. They do not prove that the author was the first person historically to add it, or that no link to earlier sources exists. A claim that a particular Rishon was the first divergence from Chazal also depends on complete source discovery, accurate editions and quotations, attribution, and interpretation.

## MM0, MM1, and MMC

MM0 supplies a supplementary check only for a bounded positive fragment. For an eligible `supported` or `conditional` link, the target must be one of the exact input formulas or a conjunction built from them. The generated MM0 specification declares each input formula as an axiom and uses conjunction introduction. On replay, the verifier regenerates the `.mm0` and `.mm1` files from the claim, compiles MM1 to MMB with the pinned `mm0-rs` frontend, and checks MMB with the pinned C reference checker `mm0-c` inside Bubblewrap. The result is bound to the claim, ordered formulas, generated files, MMB digest, and recorded tool provenance. This project does not formally prove the correctness of `mm0-c`.

This establishes only that those encoded inputs entail that encoded target under the displayed rule. MM0 does not cover all supported formulas and does not establish gaps, contradictions, source readings, translation, or a complete claim inventory. MMC is a programming-language and compiler project, not this argument prover; it is outside the package proof path.

## Coverage, sources, and reproducibility

The audit requires explicit attestations that its material-claim inventory and its work-unit inventory are complete. The package checker validates these fields and the declared coverage shape; the Site gate reconciles published units with the review queue. These are required assertions, not proofs of completeness. The system cannot determine whether an editor omitted a material claim or a work unit.

Research may use a private Reader database. Private files, paths, and notes stay out of the repository and public package. Public citations use Sefaria links where appropriate. The required notice is: “Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.”

The package verifier checks the package inventory and SHA-256 manifest, refuses extra package files, runs the Lean comparator, the pinned cvc5 binary, and any attached MM0 proofs inside Bubblewrap, and records versions and binary hashes. SHA-256 is a change detector, not an authorship signature. A successful package run means the submitted files passed these checks; it does not establish that the package contains every important source or claim.
