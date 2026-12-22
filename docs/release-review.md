# Human Slop Audit release review

The RSS feeds contain only released, checked audits. The weekly cadence is an editorial target; the scheduled source-discovery scan does not publish or deploy an audit.

## Before packaging

1. Confirm the original publication and named author or institution. Queue each complete siman, teshuvah, self-contained chapter or standalone essay as its own unit. Keep the remaining units from a book in the same coverage map.
2. Run the pinned local or Modal source-analysis adapter over the cited passage and bilingual premise. Store its exact excerpt, edition-specific locator, mapping assessment and bilingual reason for every premise/source pair. Record the analyzer, model, adapter, prompt, input and output digests in `source_analysis`.
3. Regenerate the source-analysis input/output hashes after every edit. The verifier requires every source ID to have a mapping, checks each excerpt fingerprint and blocks unsupported, conflicting, ambiguous or unresolved mappings. A passing trace proves that the declared automated analysis matches the packaged inputs and outputs; it does not prove that the model understood the Hebrew or Aramaic correctly.
4. Encode every material claim as a finding with an explicit formula, ordered argument links and a bilingual reason for each link. Identify the earliest formally unsupported link separately from any contradiction. Do not call it the historical point of divergence unless the source history and links have also been established.
5. Keep unresolved source, translation, attribution or historical questions in unpublished editorial notes. Resolve them before release; a failed or uncertain claim is not converted into a verified result.

## Verify and release

1. Run `cargo test --workspace --locked`, the Site feed contract tests, and the schema/JavaScript checks in CI.
2. Run `halacha-verifier package AUDIT_DIR --output AUDIT.zip --json`. The command replays every Lean proof, checks the corresponding formulas with cvc5, and removes the output if a check fails.
3. Add the exact archive digest, size and public source links to the English and Hebrew datasets. With `HALACHA_VERIFIER` set to the pinned checker executable, run `python3 sites/human-slop-audit/build_feeds.py --base-url https://human-slop-audit.benfitty12.chatgpt.site --check`. The feed builder re-runs each linked ZIP through `halacha-verifier verify --json`, binds the report to the exact archive digest, checks that every claim, source mapping and argument link was covered in the sandbox, and rejects any checker failure.
4. Publish the checked source and package through the Site workflow. Open the live English and Hebrew pages and feed URLs, confirm the attachment downloads and replay its package. Keep user-private database files, private notes and local paths out of the public release.

A successful formal check verifies the encoded argument under the package's logic and toolchain. The source-analysis trace shows the automated assessment and its reasons. It does not authenticate the cited edition, guarantee a correct translation, or prove the source-to-premise mapping as a mathematical theorem. Unit tests stub the verifier only to test feed formatting; release CI uses the actual checker built from the exact repository commit.
