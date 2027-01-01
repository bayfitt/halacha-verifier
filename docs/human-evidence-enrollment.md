# Human evidence enrollment operations

This guide describes the out-of-band work needed before HSA can trust human annotations, adjudications, evaluation approvals, or public claim reviews. It does not enroll anyone, establish a person's identity, or make a credential claim. The trust bundles remain empty until an authorized steward completes those checks.

## Keep the evidence systems distinct

HSA has two signed-evidence workflows with separate schemas and trust inputs:

| Workflow | Evidence | Trust input |
| --- | --- | --- |
| Analyzer evaluation | Human annotation, adjudication, and final evaluation-review records using `human-evidence-v3.schema.json` | `config/human-evidence-trust.json`, accepted only when its exact SHA-256 matches `HSA_HUMAN_EVIDENCE_TRUST_SHA256` |
| Public claim review | Assignment manifests and source, adversarial, and adjudication submissions using `claim-review-bundle-v1.schema.json` | The externally supplied reviewer registry and `HSA_REVIEWER_REGISTRY_SHA256` |

Do not reuse a digest, registry, signer, or role from one workflow in the other. A valid signature establishes key use and record integrity under the named trust input. It does not establish a person's identity, qualifications, independence, lack of conflicts, or truthful exposure declaration.

## Steward workflow

1. **Appoint a steward and set role criteria.** An authorized owner selects a steward who is separate from the reviewers assigned to the affected work. Before enrollment, record the role-specific qualification criteria, conflict rules, independence rules, and evidence that the steward will review. The code does not set professional credentials for these roles; the owner must define criteria appropriate to source-language review and formal-methods review.
2. **Verify each person's identity and qualifications privately.** The steward verifies identity, experience, conflicts, and eligibility out of band. Keep the identity-to-principal mapping and supporting material in an approved encrypted private store. Do not place names, contact details, identity documents, private qualification evidence, or conflict files in the public repository or a public audit bundle.
3. **Assign one opaque principal per person.** Use stable pseudonymous IDs that reveal no name or affiliation. Never assign one person's ID or key to another person. Record role eligibility and the steward's decision privately. Public evidence may contain only the pseudonymous ID and the qualification/role fields required by its schema.
4. **Protect blinding for evaluation gold.** Freeze the exact source edition, item manifest, and work/author/period split before model outputs are shown. Annotators and the adjudicator must not see model evidence used in the evaluation. If a person has seen that evidence, do not use that person for the blinded gold set. Each item needs the required distinct human annotations; its adjudicator must be a different person and must identify every annotator in `independent_of`.
5. **Apply the record-specific role rules.** Evaluation records use the `source_language_reader` and `formal_methods_reviewer` roles. The evaluation contract requires distinct human contributors with the required role coverage, self-attested qualifications, and `model_evidence_exposure: "none"`. For public claim review, each finding has distinct source, adversarial, and adjudication principals; its coordinator is separate from those reviewers. Do not combine these requirements or infer qualification from a role string.
6. **Create and enroll signing keys through an approved key-management process.** Use at most one active Ed25519 key per principal in a trust bundle. A rotated or revoked key may remain in that bundle only with `status: "revoked"`; never authorize multiple active keys for one principal. Keep private keys encrypted and access-restricted outside the repository; publish only the public key and pseudonymous role data in the appropriate trust input. A steward confirms that the key belongs to the privately verified principal and that its roles are authorized. Never send a private key to the steward, put one in a task artifact, or store one in the repository.
7. **Pin and verify the exact trust input.** The steward obtains the registry through its trusted channel, checks its structure and role assignments, and records the exact digest in protected configuration. Every record must verify against that exact input. Do not calculate a digest from an untrusted registry beside a record and treat that as the trust decision.
8. **Check conflicts and assignment separation before work starts.** Confirm that annotators, adjudicators, evaluation approvers, claim reviewers, and coordinators satisfy the record-specific independence rules. Do not count separate sessions, model instances, or keys as separate people. If a conflict or exposure is discovered, remove the person from the affected role and preserve the signed history.
9. **Review revocation and key rotation.** When a key is lost, compromised, or no longer authorized, change its status through the trusted registry process and update the protected digest pin. Preserve each previously trusted registry by digest in controlled archival storage so old records can be checked against the trust input that authorized them. Never rewrite signed records to conceal a revocation or role change.
10. **Release only the minimum public evidence.** Publish the required pseudonymous IDs, roles, qualification statements, signatures, artifact hashes, and review decisions. Review every field for personal information before publication. Keep private enrollment records, private keys, private source material, and confidential customer information out of public artifacts.

## Signing-tool readiness

The repository has a verifier for evaluation evidence signatures in `scripts/human_evidence_signatures.py` and a v3 command-line signer in `scripts/human_evidence_sign.py`. The offline `scripts/hsa_review_sign.py` helper signs claim-review assignment manifests and submissions; its registry and envelope format are separate.

Use the v3 signer only with an unsigned schema-valid record, an Ed25519 key enrolled for the record's pseudonymous principal and role, and the exact trust-bundle digest obtained through a trusted channel. It rejects key files accessible to group or other users on POSIX systems, checks the key against an active role binding, verifies its signature locally, and creates a new output with mode `0600` without replacing an existing file. For example:

Use the project's pinned Python environment from [`docs/build-toolchain.md`](build-toolchain.md), which includes the required `cryptography` and `jsonschema` packages.

```sh
python3 scripts/human_evidence_sign.py \
  --record /private/path/annotation.json \
  --private-key /private/path/reviewer-ed25519.pem \
  --trust-bundle /private/path/human-evidence-trust.json \
  --trust-bundle-sha256 "$HSA_HUMAN_EVIDENCE_TRUST_SHA256" \
  --key-id reviewer-key-01 \
  --output /private/path/annotation.signed.json
```

The command and its path/key handling have been exercised with synthetic success and failure fixtures. `scripts/test_human_evidence_sign.py` covers all three unsigned v3 record types, authorization and key binding, tampering, strict JSON parsing, encrypted PEM and OpenSSH keys, trust-bundle digest pinning, private output permissions, no-overwrite behavior, temporary-file cleanup, CLI invocation, and rejection of a floating-point schema version. On Debian with Python 3.13.5 and the dependencies pinned in [`docs/build-toolchain.md`](build-toolchain.md), the focused signer suite passed 21 tests. The checked-in CI workflow builds the verifier before running the complete Site suite and remains the release check for the full Rust, Python, Site, Lean, cvc5, and MM0 pipeline.

These synthetic checks verify tool behavior only; they do not enroll a human or satisfy any production evidence gate. Until the private enrollment process, trusted registry, and qualified independent reviewers exist, keep the evaluation registry empty and public feeds without real audit entries.
