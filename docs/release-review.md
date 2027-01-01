# Human Slop Audit release review

The RSS feeds contain only released, checked audits. The weekly cadence is an editorial target; the scheduled source-discovery scan does not publish or deploy an audit.

## Before packaging

1. Confirm the original publication and named author or institution. Queue each complete siman, teshuvah, self-contained chapter or standalone essay as its own unit. Keep the remaining units from a book in the same coverage map.
2. The current HSA workflow has no production-approved semantic analyzer and prohibits self-hosted model inference. Use Luna Max agents only for scoped review assistance; keep their drafts out of `source_analysis`, benchmark predictions and gold annotations. Public audit release remains blocked while `config/approved-analyzers.json` is empty. A future analyzer must first satisfy the full held-out benchmark and exact-binding approval contract in [semantic analyzer evaluation](semantic-analyzer-evaluation.md).
3. Regenerate the source-analysis input/output hashes after every edit. The verifier requires every source ID to have a mapping, checks each excerpt fingerprint and blocks unsupported, conflicting, ambiguous or unresolved mappings. A passing trace proves that the declared automated analysis matches the packaged inputs and outputs; it does not prove that the model understood the Hebrew or Aramaic correctly.
4. Have an editor review the whole selected unit and set `material_claim_inventory_complete: true` in `audit.json` only after confirming the inventory includes every material claim. Encode each claim in that inventory as a finding with an explicit formula, ordered argument links and a bilingual reason for each link. The package gate requires this attestation and checks every submitted claim; it cannot prove that the inventory omitted nothing. Identify the earliest formally unsupported link separately from any contradiction. Do not call it the historical point of divergence unless the source history and links have also been established.
5. Keep unresolved source, translation, attribution or historical questions in unpublished editorial notes. Resolve them before release; a failed or uncertain claim is not converted into a verified result.

## Verify and release

1. Run `cargo test --workspace --locked`, the Site feed contract tests, and the schema/JavaScript checks in CI.
2. Install the pinned Lean/cvc5 and MM0 tools, then run `halacha-verifier package AUDIT_DIR --output AUDIT.zip --json`. The command requires the explicit inventory attestation, replays every Lean proof, checks the corresponding formulas with cvc5, and replays each attached MM0 proof for the bounded positive fragment. It removes the output if a check fails.
3. Add the exact archive digest, size and public source links to the English and Hebrew datasets, and put the exact queue inventory/unit reference in `coverage.queue_ref`. Mark that queue unit `audited` and add the audit ID only after its package passes. Build the fixed repository verifier and its SHA-256 receipt, then run the feed check with the pinned MM0 tools on `PATH`:
   ```sh
   cargo build --locked --bin halacha-verifier
   sha256sum target/debug/halacha-verifier | cut -d ' ' -f1 > target/debug/halacha-verifier.sha256
   python3 sites/human-slop-audit/build_feeds.py --base-url https://human-slop-audit.benfitty12.chatgpt.site --check
   ```
   The feed builder opens that fixed binary as a sealed byte snapshot and checks its receipt before replaying each linked ZIP through `halacha-verifier verify --json`. The receipt binds the run to those binary bytes but is not a signed build attestation. The builder binds the report to the exact archive digest, checks that every submitted claim, source mapping and argument link was covered in the sandbox, matches the MM0 check count to the attachment pairs, reconciles both directions against the queue, and rejects any checker failure. The editor remains responsible for confirming that the submitted inventory includes every material claim.
4. Publish the checked source and package through the Site workflow. Open the live English and Hebrew pages and feed URLs, confirm the attachment downloads and replay its package. Keep user-private database files, private notes and local paths out of the public release.

A successful formal check verifies the encoded argument under the package's logic and toolchain. The source-analysis trace shows the automated assessment and its reasons. It does not authenticate the cited edition, guarantee a correct translation, or prove the source-to-premise mapping as a mathematical theorem. Unit tests stub the verifier only to test feed formatting; release CI uses the actual checker built from the exact repository commit.

## Source-history release gate

The checked-in Sefaria metadata files are minimized projections, but the former public commit `93cab7e5a4351e04e2fe23da1f79d756370ca66b` still resolves through GitHub's public commit API even though current `main` and PR branch refs do not contain it. Do not claim the omitted response bodies have been removed from public access based only on clean current branch ancestry. Resolve the rights status of those historical fields or pursue an appropriate history purge before declaring source-history cleanup complete.
