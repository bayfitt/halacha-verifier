# Lean proof core

This project checks propositional inference over formulas supplied by an audit.
It distinguishes a proof from an explicit valuation in which the premises hold and
the conclusion fails. The examples use a fictional library rule so they cannot
be mistaken for a practical halachic ruling.

Fact, obligation, prohibition, permission, exemption, exception, and uncertainty
use different atom identities. The formal core does not collapse them into one
status, and it leaves each exception and priority relation visible as a sourced
claim for the audit to encode.

The formalization stores citation pointers and claim-to-formula labels. Lean
does not prove that a source says a proposition or that a translation preserves
its meaning. Source review is an explicit, separately recorded input. A missing
source found by a web or text search cannot be called a theorem.

## Checks

Pin the verified environment with `leanprover/lean4:v4.37.1`. Run:

```sh
lake build
lake exe halacha-verifier-check
lake check --paranoid --json
lake comparator --config comparator.json --paranoid --json
```

`HalachaVerifier/AxiomAudit.lean` prints the axiom dependencies for the example
results during a normal build. `lake check` checks project declarations and
reports their transitive axioms.
The comparator checks that the solution proves the exact theorem in
`Challenge.lean`. The challenge contains one deliberate `sorry` and is not a
project proof target. The solution and normal proof library contain no admitted
proofs.

`lake exe halacha-verifier-check` prints JSON only after Lake builds the
executable. For a failed build, it cannot produce a report.
