# Authenticated claim review protocol v1

This protocol defines signed review assignments and submissions for a frozen Human Slop Audit (HSA) package. Reviews are append-only evidence about specified claims. They do not establish that an audit found every claim, that a source is authoritative, or that a conclusion is a practical ruling.

The JSON shapes are defined in [`claim-review-bundle-v1.schema.json`](../schema/claim-review-bundle-v1.schema.json). The schema accepts a review bundle, a standalone signed assignment manifest, a standalone signed review submission, or a reviewer-key registry input. JSON Schema validates structure; the cross-record checks below remain mandatory semantic validation.

## Records and package binding

A `claim_review_bundle` contains one coordinator-signed `assignment_manifest`, zero or more signed `review_submission` records, and a `reviewer_registry_sha256` field. Its registry digest must equal the digest of the trusted registry supplied separately to the verifier.

The assignment manifest freezes the review work and binds it to:

- `audit_id`, the package's stable audit identifier;
- `package_sha256`, SHA-256 of the exact ZIP bytes submitted to the verifier; and
- `reviewer_registry_sha256`, the canonical digest of the exact reviewer registry input used for this review.

Do not rebuild or normalize the ZIP before computing `package_sha256`. A submission must repeat the same `audit_id`, package digest, and registry digest. Each assignment entry has a stable `assignment_id`, finding ID, stage/role, and principal. Each submission has a stable `submission_id`, repeats its assigned `assignment_id`, and names the digest of the signed assignment manifest it answers. Both fields are signed, so a submission is bound to one assignment entry and one exact manifest. IDs must be unique in their scope: assignment IDs within a manifest and submission IDs within a bundle. An adjudication must bind its decisions to the exact issue IDs from the verified package inventory and signed source/adversarial submissions for that finding.

For the `assignment_manifest_sha256` reference, compute SHA-256 over the canonical JSON bytes of the complete signed assignment envelope, including its signature string. For issue submission references and registry trust pins, use the same full-record canonical digest convention. This identifies the exact signed record, including who signed it. The package digest deliberately uses the raw ZIP bytes instead.

The schema allows a partial bundle while review is in progress. For an accepted audit, the assignment manifest must cover every finding in the verified package exactly once at each of `source_review`, `adversarial_review`, and `adjudication`, with no missing or extra finding IDs. A bundle accepted for a completed finding must have one valid submission for each of those stages, all matching the signed manifest. It must reject unassigned submissions, duplicate stage assignments, duplicate assignment or submission IDs, duplicate principals across review stages, digest mismatches, unknown principals, inactive keys, and keys that lack the required role. Public keys must also be unique across different principals in the trusted registry.

For each finding, the source reviewer, adversarial reviewer, and adjudicator must be three distinct pseudonymous principals. The coordinator must be authorized for the `coordinator` role and must be separate from the reviewers assigned to that finding. Separate processes, sessions, model instances, or keys do not make one principal independent from itself. The manifest and review payloads carry both `stage` and `role`; v1 requires them to be equal.

## Ed25519 message bytes

Every signed assignment and review submission is an envelope with a `payload` object and a base64 `signature` string. The Ed25519 message is the UTF-8 byte sequence produced by canonicalizing the entire `payload` object. The sibling `signature` field is excluded from those bytes. The `reviewer_key_registry` is an external trust input and is not self-authenticating through a signature in the bundle.

Canonical payload JSON has these rules:

1. Recursively sort object keys in Unicode code-point order. Array order is preserved.
2. Emit no insignificant whitespace, using `,` between items and `:` between keys and values.
3. Preserve Unicode characters as UTF-8 instead of converting them to `\\u` escapes. Escape only characters that JSON requires escaping.
4. Reject duplicate object keys, NaN, positive or negative infinity, and non-integer numeric values. Schema numeric fields are integers.
5. Encode the resulting string as UTF-8 without a byte-order mark.

The `signature` is canonical padded RFC 4648 base64 for exactly 64 Ed25519 signature bytes. Registry `public_key` values are lowercase hexadecimal for exactly 32 Ed25519 public-key bytes. A verifier must decode and length-check both values before cryptographic verification. The principal and role are in the signed payload, so a submission cannot be reinterpreted under another principal or stage.

## Registry trust, pseudonyms, and qualification

The registry maps opaque pseudonymous principal IDs to one Ed25519 public key, permitted roles, and an active flag. It contains no names, email addresses, or other identity fields. A key is eligible only if the principal exists, the key is active, and the requested role appears in its role list. The coordinator must have the `coordinator` role.

The registry is not trusted because a bundle names its digest. Before validation, the verifier must obtain the registry through an external trust root and compare its full-record canonical SHA-256 digest with a digest pinned by trusted verifier configuration. The expected digest and trust-root key or administrative source must come from outside the bundle and the registry itself. Missing pins, mismatched digests, or an untrusted registry source fail closed. This prevents a bundle from introducing a new key and declaring it trusted.

An Ed25519 signature proves only that the corresponding private key signed the canonical payload bytes. It does not prove a real person's identity, qualifications, independence, absence of conflicts, or continued authorization. Private enrollment and qualification checks remain operational responsibilities: an authorized steward establishes the human-to-principal mapping, records qualifications and conflicts, and controls key activation, replacement, and revocation. Public review records should expose only pseudonymous principals and the minimum role information needed for verification. Follow the [human evidence enrollment operations guide](human-evidence-enrollment.md) for privacy, role, and registry-handling steps; its checklist does not itself establish identity or qualify a reviewer.

## Review stages and issue dispositions

`source_review` evaluates source edition identity, attribution, locator, quotation, language, and the source-to-premise mapping. Its decision is `supported`, `partially_supported`, `not_supported`, or `unable_to_assess`. A supported review has no raised issue IDs; each other decision has at least one. The source reviewer reports uncertainty and does not repair the submitted claim from memory.

`adversarial_review` attempts to find omissions, contrary passages, alternative readings, scope shifts, modality changes, invalid inference steps, or formula-to-proposition mismatches. Its decision is `no_challenge`, `challenge`, or `unable_to_assess`. A challenge has one or more issue IDs; the other decisions have none. It cannot edit or replace the submitted claim.

`adjudication` records the separate decision `confirmed`, `conditional`, `not_confirmed`, `unresolved`, or `escalated`. It has no newly raised issue IDs. Its `issue_resolutions` must cover exactly once, with no extras, the union of issue IDs in the verified package for that finding and issue IDs raised by that finding's source and adversarial submissions. Each resolution names the canonical full-envelope SHA-256 of the exact source and adversarial submissions it considered, and has a non-empty reason. The resolution `status` has one of these values:

- `accepted`: the issue is upheld and affects the reviewed finding;
- `rejected`: the issue is not upheld; or
- `partially_accepted`: a stated part of the issue is upheld.

`unresolved` and `escalated` are valid recorded outcomes but block release. The reason for every status must explain the adjudicator's conclusion. The validator must reject duplicate issue IDs across the source and adversarial submissions for one finding so each adjudication reference is unambiguous. It must also verify that both submission digests on every issue resolution identify the actual source/adversarial envelopes for that finding, not merely any valid signed records.

At the finding level, `not_confirmed`, `unresolved`, and `escalated` block release. `confirmed` and `conditional` are eligible only when every package-derived and reviewer-raised issue ID has exactly one terminal issue status (`accepted`, `rejected`, or `partially_accepted`) with a non-empty reason, and all other package/review gates pass. A bundle cannot turn an unresolved issue into a release-eligible outcome by omitting it from the adjudication list.

## Failure handling and scope

Reject malformed canonical JSON, invalid signatures, unknown or inactive principals, role mismatches, coordinator authorization failures, any package or assignment digest mismatch, and any violation of the distinct-principal rule. Do not infer a missing review or issue resolution. Corrections require new signed records and a new bundle digest; retain earlier records as historical evidence.

## Signing review records

The repository helper can sign an unsigned assignment-manifest or review-submission payload without putting private-key bytes in the repository or command line. It validates the record schema, checks that the private key matches the active principal and role in the supplied reviewer registry, and verifies the signature before writing the envelope. Existing output files are refused.

Use a registry obtained through the review process's trusted channel, and pass its digest from protected configuration. Do not establish trust by calculating a digest from an unverified registry beside the payload. An enrolled key proves key use only; enrollment still has to establish the person's identity, qualifications, conflicts, and role.

    python3 scripts/hsa_review_sign.py \
      --payload assignment-payload.json \
      --private-key ~/.ssh/hsa-review-coordinator \
      --registry "$HSA_REVIEWER_REGISTRY" \
      --registry-sha256 "$HSA_REVIEWER_REGISTRY_SHA256" \
      --output assignment-signed.json

Encrypted SSH or PEM keys prompt for their passphrase. The helper refuses private-key files readable by group or other users on POSIX systems. Run it separately for each assigned reviewer submission. The Site validator still checks assignment coverage, exact package and issue bindings, distinct principals, and release decisions for the complete bundle.

The protocol authenticates key use and binds review statements to exact inputs. It does not transform a review decision into a formal proof, certify that source research is complete, or make a substantive halakhic correctness claim.
