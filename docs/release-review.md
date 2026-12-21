# Human Slop Audit release review

The RSS feeds contain only released, checked audits. The weekly cadence is an editorial target; the scheduled source-discovery scan does not publish or deploy an audit.

## Before packaging

1. Confirm the original publication and named author or institution. Queue each complete siman, teshuvah, self-contained chapter or standalone essay as its own unit. Keep the remaining units from a book in the same coverage map.
2. Check the cited source edition, attribution, reference, relevant Hebrew or Aramaic wording, translation and the mapping from each source statement to every formal premise. Record the public source links in `audit.json` and map every premise to one or more of those source IDs.
3. Record the reviewer, date and all reviewed source IDs in `source_review`. The date must not be later than the publication date. The verifier requires every listed source ID and blocks any package with an open question. The record is a human declaration; it does not authenticate the reviewer or prove the source-to-premise mapping.
4. Encode every material claim as a finding with an explicit formula, ordered argument links and a bilingual reason for each link. Identify the earliest formally unsupported link separately from any contradiction. Do not call it the historical point of divergence unless the source history and links have also been established.
5. Keep unresolved source, translation, attribution or historical questions in unpublished editorial notes. Resolve them before release; a failed or uncertain claim is not converted into a verified result.

## Verify and release

1. Run `cargo test --workspace --locked`, the Site feed contract tests, and the schema/JavaScript checks in CI.
2. Run `halacha-verifier package AUDIT_DIR --output AUDIT.zip --json`. The command replays every Lean proof, checks the corresponding formulas with cvc5, and removes the output if a check fails.
3. Add the exact archive digest, size and public source links to the English and Hebrew datasets. Run `python3 sites/human-slop-audit/build_feeds.py --base-url https://human-slop-audit.benfitty12.chatgpt.site --check` so both localized records, archives, hashes, source review, coverage and RSS entries agree.
4. Publish the checked source and package through the Site workflow. Open the live English and Hebrew pages and feed URLs, confirm the attachment downloads and replay its package. Keep user-private database files, private notes and local paths out of the public release.

A successful formal check verifies the encoded argument under the package's logic and toolchain. The human release record documents an assessment of the source claims that the encoding depends on; it does not authenticate that assessment or prove the source-to-premise mapping.
