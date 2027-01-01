# Claim review and visualization system design

**Status:** v1 derived-graph integration is implemented in the current worktree across the Rust exporter, Site feed builder, detached manifest, and bilingual UI. The Rust batch command still needs a Doran build and end-to-end run. Authenticated review records and real public audits remain future work.

## Purpose

Build a traceable system for one bounded halakhic work unit at a time. For every audited claim, a reader should be able to follow the path from the publisher's work and exact passage, through the editor's premise and inference chain, to the encoded formula, formal-check result, independent review, and final human disposition.

The system describes the evidence and argument that were submitted. It does not issue a practical ruling, decide which authority governs a case, or prove that an editor found every relevant statement. A visualization is a navigable view of the package, not an additional source of truth.

## Current repository boundary

The existing v6 package records work coverage, sources and typed contributors, quoted passages and hashes, bilingual premises, atom meanings and modalities, ordered argument links, findings, and a submitted formal proof source. A status on an argument-chain link is part of the submitted claim record; the verifier computes a separate replay report from the exact package. The formal verifier checks the submitted formulas and proof artifacts. It does not establish source authenticity, translation, authorship, claim-inventory completeness, or halakhic correctness. See [the verification model](verification-model.md), [the package contract](audit-package.md), and [the source-analysis protocol](source-analysis-protocol.md).

The current source-analysis runner is a retained adapter protocol, not permission to run an analyzer. The approved-analyzer registry is empty, current model work is scoped Luna Max review assistance, and no real public audit is approved. This proposal preserves those boundaries. It does not turn model output into gold labels or analyzer evidence.

The retained runner is not a security or provenance trust root: it runs an adapter with the caller's environment and filesystem/network permissions, and several model/runtime identity fields are declarations rather than independently attested facts. Do not use it to authenticate a reviewer, sandbox an agent, or prove model identity.

The Site implementation now builds an optional detached graph set for each accepted package: one batch verification exports every claim graph, the feed builder checks all package/report/graph bindings, and a detached manifest indexes digest-qualified JSON and Mermaid files. The browser lazily verifies graph bytes and bindings, then displays a DOM-created SVG and ordered text. The checked-in public audit list is empty because the approved-analyzer registry is empty; no real audit or graph is currently published. The weekly discovery workflow records candidate metadata but is not a durable assignment/review ledger. The current queue has coarse status only, with no assignee or work-in-progress age.

### Local graph export (implemented)

Run the built CLI with an exact ZIP package and one claim ID:

```sh
halacha-verifier graph-export AUDIT.zip CLAIM_ID --output-dir NEW_GRAPH_DIR
halacha-verifier graph-export-all AUDIT.zip --output-dir NEW_GRAPH_DIR
```

Both commands run the full package verifier on an exact ZIP and reject existing output paths. The batch command verifies once and writes `graph.json` and deterministic Mermaid source `graph.mmd` under one directory per claim. Each projection binds the exact ZIP digest and serialized verifier-report digest, then includes a self-digest for the graph. Passage nodes retain source IDs, locators, languages, and excerpt hashes without copying quoted text. Ordered multi-premise argument links remain single hyperedges.

The Lean comparator report contains volatile build and timing text inside its process-output fields. `CheckResult.output_sha256` therefore hashes the canonical comparator report after omitting those `output` subtrees; verdicts, configuration, and input digests remain included. cvc5 and MM0 output digests continue to hash their raw output. This keeps repeated verification of the same package stable while preserving the checked result fields.

This is a derived evidence view. It does not authenticate a reviewer, validate the source reading or translation, or prove halakhic correctness. The Site checks the optional graph artifact but keeps the existing package and publication gates authoritative.

## Canonical records and derived artifacts

Keep the package as the canonical record. The graph is derived from it and carries the digest of the exact package it represents.

| Record | Canonical or derived | Required meaning |
| --- | --- | --- |
| Work-unit inventory | Canonical editorial record | Publisher, edition, exact boundary, source ID, contributors, rights state, and status. Existing queue inventories provide the starting point. |
| Claim and premise package | Canonical audit record | Bilingual text, claim type, source mappings, formula atoms and modalities, ordered inference links, and submitted link statuses. |
| Review submission | Canonical review record, proposed | An append-only, role-scoped answer bound to an exact input digest. It records what the reviewer saw, what the reviewer concluded, uncertainty, and references to stable package IDs. Include a stable submission ID, actor/principal, role, timestamp, reason, and `supersedes` or `invalidates` links. |
| Adversarial challenge | Canonical review record, proposed | A separate submission that attempts to falsify the claim chain: missing premises, alternative readings, scope shifts, modality changes, countermodels, or contrary passages. It cannot edit the proponent's submission. |
| Adjudication | Canonical decision record, proposed | A separate reviewer disposition over exact submission digests. It records resolved, unresolved, or escalated issues and a reason for each resolution. |
| Verification receipt | Separate tool output, proposed release sidecar | Exact package and tool digests plus verifier output. The current replay report is generated separately from the package; the proposed graph/release manifest must bind its exact bytes. It proves which bytes were checked, not that the text-to-formula interpretation is true. |
| Graph projection and render | Derived artifacts | Stable graph IDs, typed edges, source package and report digests, and raw JSON/Mermaid file digests. The current browser diagram is created from validated data; the graph is never accepted as evidence by itself. |

No review or adjudication identity may be inferred from a model name, account display name, or self-attested package field. A later authenticated-human envelope must bind a pseudonymous reviewer principal and signature to the exact submission bytes. The private enrollment record must establish the human-to-principal and qualification mapping; public packages should not expose private identity data. Distinct roles must not collapse into one reviewer merely because separate agent sessions were used.

Keep each judgment type separate: source-edition and passage authenticity; attribution and speaker role; source-to-premise meaning; translation; formula-to-proposition mapping; formal entailment. A `supported` value in one layer must not silently become a `supported` value in another. Corrections append new records and invalidate downstream reviews whose input digests no longer match; earlier records remain available for audit.

## Private intake, rights, and assignment records

The public review queue is not a durable workflow database. Add a private append-only observation ledger before parallel intake:

- A discovery observation records source ID, upstream entry ID when available, canonical URL, observed aliases, edition/work candidate, observed time, source-config digest, source-response digest, run ID, scan errors, and pagination/completeness state.
- Deduplicate by `(source_id, upstream_entry_id)` where available and use canonical URL only as a fallback. Preserve URL aliases and distinct editions. A URL match is a duplicate candidate, not permission to merge edition records. A changed edition or ambiguous alias requires an explicit reconciliation decision.
- Persist discovery and assignment records beyond the temporary CI artifact lifetime. A candidate becoming a work unit records the exact source observation(s), parent inventory digest, boundary evidence, and stable work-unit ID.

Keep access and rights decisions in a private rights record, separate from public queue metadata. Record distinct answers and evidence for: access and storage; copying or quoting and any excerpt limit; sending text to a remote model; public publication; and rendering/visualization. Include the source/edition identity, evidence URL, checked-by principal, checked time, expiry or recheck condition, and decision reason. `unknown`, `denied`, or expired permission blocks the affected operation. Export only the minimum public state needed to explain a restriction; never export private paths, Reader data, or coordinator notes. An allowed public source is not automatically authorized for remote processing or text reproduction.

Assignments are private versioned records over a frozen work-unit manifest digest. Each assignment identifies the stage, shard and intended coverage, reviewer principal and role, assignment time, due/expiry, and required input digests. Store state changes as append-only events with a monotonic revision; update the active projection using compare-and-swap or equivalent concurrency control so a stale worker cannot overwrite a newer review.

## Workflow and trust boundaries

```mermaid
flowchart TD
    A[Publisher work and edition] --> B[Freeze work unit and boundary]
    B --> C[Editor drafts complete material claim inventory]
    C --> D[Source mapper binds each premise to passage and locator]
    C --> E[Independent reader builds a blind claim inventory]
    D --> F[Source reviewer checks edition, attribution, and excerpt]
    E --> G[Compare inventories and open omissions]
    F --> H[Proponent formalizes each bounded inference]
    H --> I[Adversarial reviewer challenges every link]
    I --> J[Existing Lean, cvc5, and applicable MM0 checks]
    I --> R[Optional Rattle and AnTT proof check]
    G --> K[Human adjudicator resolves or escalates disagreements]
    F --> K
    I --> K
    J --> K
    R --> K
    K --> L[Package verifier checks exact artifact]
    L --> M[Deterministic graph compiler]
    M --> N[Mermaid source and browser DOM SVG]
    L --> O[Existing publication gate]
    N --> O
    O --> P[Public audit, only after all gates pass]
```

The arrows are process dependencies, not claims that one stage proves another. The Rattle check is an optional supplemental proof path; it is not part of the current package or public release gate. Formal tools check only the submitted encoding. A checked formula cannot repair a bad quotation, incomplete claim inventory, mistaken authority relation, or mistranslation.

### Roles

| Role | Work | Boundary |
| --- | --- | --- |
| Boundary editor | Establishes the exact publication unit, edition, contents, and exclusions. | Must preserve evidence for the boundary; an inventory-complete checkbox is still an attestation. |
| Claim mapper | Proposes atomic descriptive, interpretive, or deontic claims and maps each source assertion to a premise. | May propose; may not claim that the source is authentic or that the claim is a ruling. |
| Source reviewer | Independently checks the edition, attribution, locator, exact passage, language, and context. | Reports unavailable or conflicting evidence rather than repairing it from memory. |
| Proponent/formalizer | Presents the strongest supported chain and maps the stated propositions to formulas. | Must label added premises and distinguish source statements from auditor inferences. |
| Adversarial reviewer | Tries to break the submitted chain and proposes counterexamples, alternative readings, missing premises, or contrary passages. | Must see the exact frozen input; cannot quietly patch the proponent's record. |
| Independent blind reviewer | Produces a separate claim inventory or reading before seeing other reviews. | Once exposed to model or reviewer output, cannot be counted as an unexposed gold reader for that item. |
| Human adjudicator/editor | Resolves disagreements, records reasons, and decides whether an item can advance to the existing package and publication gates. | Cannot convert formal validity into source or halakhic truth. Identity, role, and independence need authenticated evidence before they count as human gold. |
| Verifier and graph compiler | Check package invariants and compile the graph from validated records. | Deterministic tooling; no semantic approval authority. |

Luna Max agents may fill scoped drafting and adversarial-review roles under the current project policy. Their outputs remain review submissions. They do not count as authenticated human annotations, approved semantic-analyzer output, or gold labels.

For benchmark gold, retain the existing minimum of two distinct human annotations per item and a separate adjudicator who is distinct from every annotator; all three must be authenticated, qualified, conflict-checked, and not exposed to the model output before their relevant independent submissions are frozen. Separate Codex sessions or model agents do not satisfy this requirement. The implemented authenticated-public-review v1 profile requires three assigned stages for every finding: an independent source review, an adversarial review, and a separate adjudication, even when neither reviewer raises an issue. The three stage reviewers must be distinct principals, and the signed coordinator must be separate from all assigned reviewers. A valid signature establishes use of a registered key only; an authorized enrollment steward must still authenticate each person, qualification, role scope, conflicts, and revocation status outside the bundle. A missing or untrusted registry pin blocks every nonempty public audit feed.

The trust root is a private enrollment process, not the signature alone. An authorized enrollment steward checks a person's identity and documented qualifications, records conflicts and scopes, and binds that person to one pseudonymous reviewer principal. Public verification sees only the principal, permitted role/qualification claims, public key, and revocation status. A signed review envelope covers exact input and assignment digests, work-unit and claim revision IDs, stage/role, review payload, protocol version, and timestamp. A signed batch manifest binds every item envelope and the assignment set, detects omissions and replay, and records the freeze before any later model review is unblinded. Key rotation, loss, compromise, revocation, qualification changes, conflict changes, and correction/re-review are append-only events with effective times. Signature validity means that a key signed bytes; the private enrollment audit is what supports a real-person and qualification claim.

### Stage transitions

The public queue keeps its existing `queued`, `in_review`, `audited`, and `excluded` statuses. A separate private workflow ledger should track the finer review stages so queue status is not overloaded.

1. **Freeze scope.** Pin the publisher URL, work/edition identifiers, boundary evidence, and current source snapshot. Mark rights or access uncertainty as blocked.
2. **Inventory claims.** One editor records the complete material-claim inventory. A blind reader creates an independent inventory from the same work unit. Differences remain visible until reviewed.
3. **Map evidence.** Bind each premise to one or more stable passage references derived from source ID, edition, locator, language, and exact quote hash, with typed source roles. The v6 claim schema has no canonical passage ID field, so the new projection/ledger must define this identity without implying it already exists. Missing context or editions block advancement.
4. **Formalize.** State each formula atom's bilingual meaning and modality. Preserve the distinction between text assertion, reported opinion, interpretation, added premise, and conclusion.
5. **Challenge.** An independent adversarial pass reviews the frozen claim, source map, and formula. Required questions include: what premise is absent; does the source state this or is it inferred; does the conclusion change subject, audience, time, case, or modality; is there a contrary passage; and can a countermodel satisfy the premises while falsifying the conclusion?
6. **Check logic.** Run the existing formal package verifier on the exact frozen package. Report its result as a property of the submitted formulas only. A supplemental Rattle check may run on a separately versioned proof artifact, but it cannot replace the current verifier or make a package publishable by itself.
7. **Adjudicate.** A separate qualified human reviews the disagreement set and exact submission digests. Any unresolved identity, source, translation, scope, role, or argument dispute stays blocked or escalates.
8. **Compile and release.** The graph compiler consumes the adjudicated package, emits derived artifacts, and binds their digest to the package. The existing release gate remains the only public publication path.

For the first public graph, the input is the already checked package only. Review-session overlays wait for authenticated provenance. A graph-render failure suppresses the optional graph artifact; it does not change an audit's formal status or make an otherwise valid audit disappear.

### Rattle proof layer and bounded agent loop

Rattle can add a second, explicit formal-check lane. Its contracts are propositions checked by AnTT; they describe program behavior and proof obligations. In this project, use it to check a carefully delimited formal property of a frozen claim encoding or of deterministic projection code. Do not ask Rattle to decide whether a source passage was read faithfully, which authority controls, or what a person should do.

The first HSA logic showcase should use only the existing **fictional library** example. Bind it to the exact `later-writer-adds-tuesday` link in the frozen claim: the ordered premise set contains only Monday (`M`), and the target is Tuesday (`T`). One model has `M=true, T=false`, so the premise does not entail the target. A second model has `M=true, T=true`, so the target remains possible. A small Rattle/AnTT development can state and check those two model facts against the same atom IDs, modalities, and formulas in the fixture. The claim-level conclusion `M ∧ T` is a separate obligation and must not be substituted for this link's target. This is a useful demonstration of a proof-producing language without presenting invented material as a halachic source. It complements the existing Lean fixture; it does not independently validate the human meanings assigned to the atoms.

A separate, smaller contract example can show the Rattle/Rust difference without calling a synthetic program a ruling. For two reviewer reasons, `Standard` and `Exception`, define the complete output table: matching reasons preserve that reason; differing reasons produce `Review`. Plain Rust can compile a function that always returns its first input because its type is valid. Rattle can reject that implementation only when the full contract includes the differing-reason cases and the build checks every proof. A weak contract that covers only matching inputs, or a `requires` clause that excludes disagreement, can still let the bad implementation pass. That is the right lesson for this project: completeness of the contract is a review obligation.

The proposed automation loop is:

1. The private queue selects one stable work-unit ID and freezes an input snapshot. That snapshot contains the exact question, edition and passage references, requested scope (such as jurisdiction and time), explicit assumptions, rulebook revision, rights state, and the digests of all source files the agent may see. The runner sends only content allowed by the rights record.
2. A fresh Luna Max agent receives that snapshot and a fixed task prompt. It proposes a typed claim/rule mapping and a Rattle proof artifact. It cannot silently add an authority, fact, axiom, or assumption. Source text stays evidence; it is never executable input.
3. A deterministic adapter validates the proposal against the frozen schema and approved rulebook IDs, records every generated Rattle and AnTT file, and rejects unrecognized dependencies or undeclared assumptions.
4. The pinned Rattle toolchain checks the proof. A successful check creates a receipt bound to the exact question/source/rulebook snapshot, generated files, proof statement, toolchain commit and binaries, build flags, dependency/axiom manifest, command, and output digest. This is a reproducibility receipt; Rattle does not cryptographically sign an answer. Any later pipeline signature would be a separate attestation over these bytes.
5. A bounded retry may return diagnostics to a fresh agent session. Each attempt is append-only and retains the same frozen inputs. A retry may fix a proof or encoding error, but changing a source mapping, rule, fact, or proof statement creates a new proposal revision and requires review again. After the retry budget, the item becomes `blocked` or `abstained`; it is never promoted because an agent says it is done.
6. Independent reviewers check that the formalization matches the cited text and requested case, and challenge the selected rules and omissions. A qualified human adjudicator records the final disposition. Passing Rattle is one input to that review, not a ruling.

```mermaid
flowchart TD
    Q[Question queue item] --> S[Freeze source, scope, rulebook, and rights snapshot]
    S --> A[Fresh Luna Max agent proposes typed mapping and Rattle proof]
    A --> V[Validate schema, references, assumptions, axioms, and dependencies]
    V -->|valid| R[Pinned Rattle and AnTT proof check]
    V -->|invalid| B[Blocked with reason]
    R -->|proof checks| H[Independent source and formalization review]
    R -->|proof fails| F[Bounded retry with diagnostics]
    F --> A
    F -->|retry limit reached| B
    H --> J[Qualified human adjudication]
    J -->|approved for stated scope| D[Recorded disposition]
    J -->|uncertain or disputed| B
```

The diagram shows workflow, not automatic authority. A clean proof can still be vacuous or prove the wrong statement. Review the Rattle theorem itself, every `requires` clause, imported axiom, dependency, and proof path. A receipt is eligible only from the full proof-verdict path; a `.dev` or `--only` partial artifact is not a receipt. Inspect the complete dependency and module set for skipped proof checks. The release check must reject `--unproved`, `proved = False`, unreviewed axioms, assumptions that exclude the actual case, and a theorem whose conclusion merely repeats an agent-supplied disposition. A Rattle `?` is an unresolved proof goal; it is not a benign issue marker. It must fail a proved build. Record `Tzarich Iyun` in the review ledger, where it remains visible and receives an explicit disposition. A passing proof establishes the checked proposition under its declared assumptions; it does not certify those assumptions.

“Fresh agent” means a new task context, not a new trusted identity. It can reduce accidental carryover between questions, but it does not guarantee accuracy, independence, or completeness. Keep the immutable case package and prior attempt history outside the agent context so a restarted session can reproduce the task without inheriting private chain-of-thought or relying on chat memory.

### Sugya-shaped review records

The sugya metaphor can make the workflow legible, but each term needs a record type and a limited meaning:

| Sugya stage | System record | Required contents and boundary |
| --- | --- | --- |
| **She'elah** | Frozen case snapshot | Exact question and supplied facts, source edition, requested scope, rights, and snapshot digest. It is not yet a formal theorem. |
| **Klalim** | Versioned rule references | Source-linked rule text, authority and scope, effective date, exceptions, dispute state, and reviewer status. The agent can select from this set; it cannot silently add or certify a rule. |
| **Svara** | Proposed argument chain | Typed premises and inferences, links to passages and rule IDs, formula mapping, uncertainty, and author/revision. This is a proposal. |
| **Tzarich Iyun** | Open issue | A visible question with owner/stage, exact input digest, reason, and next action. Do not encode it as a skipped proof. |
| **Kashya** | Challenge record | A source objection, alternative reading, countermodel, missing premise, scope/modality shift, or conflicting authority. It links to the precise claim step it challenges. |
| **Terutz** | Response proposal | A new source, premise, explanation, or proof tied to the exact challenge. It stays proposed until reviewed and checked. |
| **Formal check** | Rattle and existing verifier receipts | The exact proposition and assumptions checked, toolchain identity, output, and bound input digests. It reports a property of the encoding. |
| **Disposition** | Human-reviewed status | Resolved with reasons, unresolved, deferred, out of scope, or escalated. HSA records an analysis disposition; it does not automatically seal a **Psak**. |

Track whether every issue *found within the frozen review scope* has a disposition. Do not claim that all possible objections have been found or that the rulebook has no omissions. “No open blocking issue in this bounded review” is a reportable state; “zero loose ends forever” is not. A disagreement between valid authorities can remain an explicit unresolved issue rather than being forced into a single answer. Any practical ruling requires a separate qualified human authority and process.

### Rattle receipt and rollout boundary

The first Rattle receipt is a detached, versioned artifact. It binds the proof result to the exact formula and source package but remains informational until a separately reviewed release policy accepts it. Do not write it into the current v6 ZIP without a schema and allowlist change. The current public gate continues to use the existing package verifier, approved-analyzer registry, and human review policy.

For a later production question workflow, the rulebook must be a versioned, source-linked corpus with explicit authority scope, effective date, jurisdiction, exceptions, and known disputes. “Saved rulebook” must not mean an agent-maintained list of assertions. A human-curated rule or source change creates a new revision and invalidates dependent proposals and receipts. When multiple legitimate authorities conflict or the requested facts are insufficient, the system must preserve the disagreement and stop for human review.

Rattle deployment has a blocking trust gate of its own. At the inspected Open Rattle commit, the project's README says it is not security audited and should not be used for deployment or verification of untrusted or malicious code; its AnTT/Rattle section also says not to use either for production use cases. The Rattle README describes an x86-64 Linux target, a compiler bootstrap that takes hours, and a trusted base that includes the Rust implementation of AnTT and compiler components. Therefore, an agent-generated proof cannot become a production-authoritative HSA check on this toolchain today. It can be a clearly labeled, nonpublishing research/demo lane while the existing verifiers and human review remain authoritative. Before changing that status, pin a supported commit, reproduce a small fixture check, review the trusted components and isolation model, resolve the project's explicit production warning, and measure CI cost. See the [Open Rattle README at the inspected commit](https://github.com/openrattleorg/rattle/blob/f9cd6f89d1423695806cc7320c71807d98fb471c/README.md), [Rattle README at the inspected commit](https://github.com/openrattleorg/rattle/blob/f9cd6f89d1423695806cc7320c71807d98fb471c/rattle/README.md), and [Rattle language guide at the inspected commit](https://github.com/openrattleorg/rattle/blob/f9cd6f89d1423695806cc7320c71807d98fb471c/rattle/docs/GUIDE.md).

### Production integration seam

A hand-written Rattle proof disconnected from the HSA verifier is a showcase, not a production integration. The eventual logic target is the exact formula bridge: HSA parses the v6 formula tree, emits Lean/SMT obligations, and replays them. A Rattle module should specify and prove a property of that representation or translation, then connect to the real path in one of two ways: HSA consumes the Rattle-checked implementation, or replay compares the Rattle-checked output byte-for-byte with the current Rust emitter for each exact claim/link. Bind each result to the package and claim digests, ordered link inputs, target formula, Rattle source/proof digests, checker/toolchain identity, and output digest. A disconnected toy proof must never be described as checking every HSA claim.

Keep this as a new versioned check/report contract if it ever becomes a supported production tool. The current v6 schema has no Rattle receipt, and the existing Site gate does not enforce one. Do not silently change v6 behavior or make the graph/compiler accept an unbound Rattle artifact.

### Workflow state model

Keep the public queue's coarse states unchanged. The private work ledger should model these stage states and append every transition:

`observed → candidate → scoped → inventory_review → evidence_review → independent_review → formalization → adversarial_review → adjudication → formal_replay → release_review → published`

Side paths are `out_of_scope` (with evidence/reason), `blocked` (with unblock condition), `abstained` (stage and reason), `superseded` (replacement record), and `retracted` (post-release correction with a visible notice). A correction creates a new revision and invalidates only downstream submissions that depended on changed bytes. Reopening a blocked or superseded item is an explicit, recorded transition with the new input digest. `published` is reachable only through the release gate.

## Adversarial controls

| Attack or failure | Required control | Fail-closed outcome |
| --- | --- | --- |
| Wrong edition, copied text, or fabricated citation | Capture publisher evidence and exact edition; preserve locator and excerpt hash; require a separate source review. | Block the source mapping until the mismatch is resolved. |
| Incomplete work or cherry-picked claims | Freeze a publisher-checked boundary; compare editor and blind-reader inventories; preserve omitted/excluded units and reasons. | Keep the work in review; never infer completeness from a clean formal run. |
| Translation, context, role, or modality shift | Review surrounding context; type source role and proposition modality; retain bilingual rationales and uncertainties. | Escalate disagreement; do not color the item as supported. |
| Hidden premise or invalid inference | Use a challenge suite for omission, speaker/author confusion, polarity or negation, audience/time/case scope, modality, exception scope, contrary passages, and downstream invalidation. Test alternatives and countermodels; distinguish a missing bridge, contradiction, and inconsistent inputs. | Show the unresolved link and prevent publication. |
| Reviewer collusion or model-output contamination | Freeze inputs; keep first-pass reviews blind; bind every pass to its input digest; require distinct authenticated people for human gold/adjudication. | Disqualify exposed work from unexposed gold; request a new blind reviewer. |
| Forged provenance | Sign exact submission bytes and verify the principal against a private enrollment/qualification registry; publish only pseudonymous principals and revocation state. | Reject missing, invalid, revoked, duplicate-person, or wrong-role submissions. |
| Prompt injection or markup injection in source text | Treat source text as data; agents cannot author executable SVG/HTML/JavaScript; compiler validates IDs and escapes all visible labels. | Reject malformed or unexpected graph fields; never run source-controlled markup. |
| Stale or misleading visualization | Bind graph source and image to the same package digest; show explicit statuses and uncertainty; label the graph as a view. | Reject the stale graph artifact. Keep the audit summary and package link available when they pass the existing gate. |
| Authority hierarchy accidentally inferred | Encode only explicit, reviewed relation types such as `supports`, `interprets`, `adds_premise`, `applies_exception`, `outranks`, and `challenges`. | No implicit ranking or practical ruling is generated. |
| Discovery scan truncation or pagination failure | Persist source-run/config/response digests, page cursors or observed bounds, errors, and completeness state. Reconcile candidates with publisher inventories. | Keep candidates discoverable but mark the scan incomplete; never treat a clean partial scan as a complete census. |
| Duplicate URL, changed edition, or source alias collision | Preserve aliases and edition identities; require explicit duplicate/edition reconciliation and downstream dependency updates. | Do not merge or reassign reviews automatically. |
| Revoked rights or compromised reviewer key/account | Check expiry and revocation at assignment and release; preserve old signatures and add a revocation/correction event. | Block new processing and release; identify and re-review dependent artifacts. |
| Detached release-manifest mismatch or concurrent queue update | Bind the manifest to the package SHA and verifier receipt; validate monotonic inventory revision and write preconditions. | Reject the stale manifest or update; do not overwrite newer work. |

## Agent-native visualization pipeline

Agents should create graph content through typed records. They must not write arbitrary Mermaid, SVG, or HTML. This keeps the visual output agent-native while preserving a small deterministic trusted compiler.

1. **Agent submissions** contain stable references to canonical work, source, passage, premise, link, claim, and finding IDs. Proposed relations are typed and carry the agent role, input digest, rationale, and uncertainty. A proposal is visibly a proposal until adjudicated.
2. **Graph projection** for local v1 is assembled only after the package passes the existing checks. Every node and edge points back to a canonical record. Agents may create private draft graph proposals, but those proposals do not enter a public projection until their input bindings and reviewer provenance can be verified. A later version may add adjudicated, authenticated review overlays. The projection records `source_package_sha256`, `verifier_report_sha256`, schema version, and a deterministic `graph_sha256`.
3. **Mermaid compilation** uses safe generated node identifiers and escaped text labels. Reviewers can inspect the text artifact in diffs. Agents never supply Mermaid directives or renderer configuration.
4. **Browser rendering** creates SVG elements from validated graph data with DOM APIs. It does not execute Mermaid, accept agent-supplied markup, or load a remote renderer. Keep the ordered text view available as the accessible evidence path; preserve Hebrew RTL behavior and do not rely on color alone.
5. **Rebuild check** regenerates graph JSON and Mermaid from the exact archived package and compares bytes/digests. A stale graph cannot be released alongside a newer package.
6. **Future static rendering** may add a separately pinned offline renderer only after its output can be validated for scripts, event attributes, external references, invalid links, and digest mismatch.

The graph projection does not duplicate quoted passage text. It carries passage IDs, source IDs, edition/locator references, and excerpt digests; the UI can link to the existing package detail for any allowed quotation. Before display, validate every node, edge, finding status, and earliest-issue reference against the exact claim and audit records. Preserve the claim schema's n-ary inference links: represent each link as one hyperedge with its complete `from[]` set and single `to` target. Do not render a multi-premise inference as unrelated pairwise arrows.

### Implemented local projection contract (v1)

The local schema is separate from `claim.schema.json` and `audit.schema.json`. It contains:

- `schema_version`, stable `projection_id`, audit, claim, and finding IDs, exact ZIP digest, verifier-report digest, and `graph_sha256`;
- typed nodes for claims, findings, premises, passages, and formula atoms, with stable IDs, bilingual labels, and package-relative canonical references;
- typed edges for finding/claim, passage/premise, formula/atom, and inference relationships;
- inference hyperedges that preserve argument-chain order, all premise IDs in `from[]`, one target ID in `to`, relation kind, result status, reason, and canonical reference.

The CLI writes projection JSON and Mermaid source. `graph-export-all` verifies one exact ZIP once and exports all claim projections with a shared report digest. The Site builder calls this batch command once per accepted package, checks the complete claim inventory and each projection/package/trusted-report binding, then writes digest-qualified JSON and Mermaid files with a detached `visualizations.json` manifest. It caps each graph at 500 nodes and 500 edges, each edge at 128 sources, all edge source references at 4096, each bilingual label and passage locator at 4 KiB, canonical references at 512 bytes, total bilingual label text at 128 KiB, each raw artifact at 2 MiB, and each batch at 64 MiB. A graph that exceeds those optional-display bounds is omitted while the verified audit feed remains available. The manifest records projection and raw-file digests; it does not claim a generator or SVG renderer attestation. In the browser, the Site caps streamed graph downloads at 2 MiB before parsing, checks the manifest, graph shape, package/report bindings, and digests, then creates SVG through DOM APIs and an accessible ordered text view. Browser work is bounded by an 8 MiB least-recently-used graph cache, four concurrent graph loads, a 256 KiB manifest cap, and one rendered graph detail at a time. It does not execute Mermaid or load a remote renderer.

The trusted package/report binding is established by `verified_graph_for_path` and the `graph-export` command. The lower-level `graph::build_projection` function is a deterministic pure projector over supplied records and digest strings; calling it alone does not verify that those digests belong to a package or verifier report.

For passage nodes, derive a stable ID from the claim ID, premise ID, source ID, locator, and exact excerpt SHA-256; retain the full tuple so collisions and references can be checked. For formula-atom nodes, include both atom ID and modality because the schema defines identity as that pair. Projection labels are copied from validated bilingual package fields; no graph-only wording may upgrade a submitted mapping or formal result. The projection must bind any finding to the exact `finding_id` and verify its status and `first_issue_link_id` against the claim file.

The local v1 projection has no reviewer-identity nodes or unauthenticated model annotations. Private agent-produced graph proposals can be rendered as drafts with an unmistakable unreviewed banner, but they are not release artifacts or evidence of human review.

### Release attachment decision

Keep graph output outside the v6 audit ZIP so the existing exact archive allowlist remains unchanged. The implemented v1 detached manifest is keyed by audit, package claim, and finding IDs; it binds the verifier-report digest, verified archive digest, projection digest, and raw graph JSON and Mermaid file digests. It is generated as `dist/visualizations.json`. The Site checks it against the exact audit/package pair, then checks the graph bytes and projection before display. Both language pages use the same package, graph, and report digests. This first version does not attest a generator binary or a separately rendered SVG, and it does not carry authenticated reviewer records.

`build_feeds.py` and CI now validate the detached manifest, package and report binding, safe artifact paths, projection self-hashes, artifact digests, and deterministic rebuild output. The UI repeats the relevant binding and digest checks before display. Graph output remains optional and outside the ZIP; the existing audit package and formal replay gate remain authoritative. If a release instead puts graph bytes inside the ZIP, it must use a new package schema and update the verifier's exact file allowlist atomically.

The agent-to-graphic path is:

```mermaid
flowchart LR
    A[Agent reads frozen package] --> B[Agent returns typed graph proposal JSON]
    B --> C[Schema and reference validator]
    D[Checked canonical package] --> C
    C --> E[Deterministic graph projection]
    E --> F[Generated Mermaid source]
    F --> G[Browser DOM SVG and ordered text]
    G --> H[Same-origin digest and shape checks]
    D --> I[Accessible bilingual evidence table]
    H --> J[Optional accessible diagram]
    I --> K[Site view]
    J --> K
```

The public v1 compiler uses only the checked canonical package. The agent proposal is a private drafting aid until later review-provenance records are authenticated and adjudicated. In that later version, a proposal can contribute a public overlay only when its exact input digest, actor, role, signature, adjudication, and referenced package IDs pass validation.

### Graph vocabulary

| Node | Example source | Main outgoing relations |
| --- | --- | --- |
| Work/edition | Queue boundary and publisher evidence | `contains`, `published_by` |
| Passage | Source mapping, locator, quote digest | `asserts`, `reports`, `context_for` |
| Premise | Bilingual premise record | `maps_to`, `used_by` |
| Inference hyperedge | Ordered argument-chain link, including the full `from[]` set and one `to` target | `derives`, `adds_premise`, `challenges` |
| Claim proposition | Claim record's bilingual proposition and formula | `formalized_by`, `evaluated_as` |
| Finding | Separate audit finding record, joined by `finding_id` | `summarizes`, `classified_as` |
| Formula atom | Atom ID, modality, bilingual meaning | `formalizes` |
| Verification receipt | Exact tool output and input digest | `checks` |
| Review submission | Role, reviewer principal, stage, input digest | `supports`, `challenges`, `disputes` |

The first user-facing view should be an **evidence path** from a selected finding back to its passages and forward through each inference step to the formal result. A second view can show competing readings and unresolved review issues. Avoid a single green/red “truth score”: use explicit labels such as “source passage,” “editor inference,” “conditional,” “logical gap,” “disputed,” and “not reviewed.”

### Rendering choice

Use Mermaid as the inspectable graph source, generated from the projection and offered for download. The current Site draws an overview directly from validated graph records with DOM-created SVG; it does not run Mermaid. A graph is an optional additive Site artifact: failure suppresses the graph with a localized explanation, while a valid audit summary and its package link remain governed by the existing release gate. If a later product policy requires a graph for a particular audit, that requirement must be explicit in that audit's release contract.

## Scaling plan

Scale the number of independent work units only after the single-unit pipeline preserves evidence and reviewer independence.

At the reviewed checkout, the checked-in queue snapshot has 84 work units: 16 queued, 59 in review, 9 excluded, and none audited. Those are repository inventory counts, not live demand or staffing capacity. The queue does not expose assignments, due dates, or WIP age, which is why the private ledger and capacity measures come before higher intake concurrency. See the [review-queue contract](review-queue.md).

### Phase A: one bounded pilot

- Keep the current synthetic library example as a schema/render fixture; label it synthetic in every view.
- Use one small public-source work unit as a **nonpublishing private pilot** only after publisher boundary, edition, access, and planned remote-processing rights are checked. The production analyzer registry is empty, so this pilot cannot become a public audit under the current gate.
- Build a complete material-claim inventory for the frozen work unit; preserve every draft and dispute as private review artifacts. Do not shrink or split the work unit to make the completeness claim easier.
- Require separate source review, blind inventory comparison, adversarial review, human adjudication, and the existing package/release checks.
- Measure complete bounded work units reaching each gate per week; units and claims opened, completed, excluded, and blocked; median/p90 stage latency and WIP age; reviewer hours; disagreement, abstention, correction/rework, source replacement, and release-failure rates. Stratify by language, source type, and work-unit size. Do not set throughput targets until several pilot cycles establish a baseline. Do not use draft volume as throughput.

### Phase B: controlled parallel work

- Freeze a parent work-unit manifest first. Assign disjoint review shards plus overlap samples; preserve shared context and the frozen parent-work digest. Reconcile shard coverage against the complete inventory before adjudication.
- Use a stage-specific idempotency key based on `(inventory_id, unit_id, edition_id, parent_manifest_sha256, shard_id, input_sha256, schema_version, protocol_version, stage, reviewer_principal, reviewer_role, prompt_sha256, model_binding)`. A retry of the same review uses the same key and appends an attempt receipt; a second reviewer gets a separate key and independent submission.
- Parallelize source capture and independent blind reads. Keep dependent stages serial: adjudication follows the frozen review set; packaging follows adjudication; publication follows package replay.
- On shard-merge conflict or a changed parent manifest, stop the affected submissions, reconcile coverage, and invalidate only reviews whose declared inputs changed.
- Apply backpressure to the assignment queue when human adjudication capacity or unresolved issue count crosses an explicit threshold.
- Track complete work units per week at each gate as the primary throughput measure. Claims per week are secondary and must be reported with work-unit complexity, completeness, and reviewer-hour denominators. Model responses per minute are an operational metric, not audit throughput.

### Phase C: reviewer pool and public scale

- Add authenticated reviewer principals, private qualification records, signed submissions, revocation, and two-person adjudication controls before collecting human gold at scale.
- Keep evaluation, production candidates, and public packages separate. Held-out evaluation data must not enter prompt tuning or author-facing drafts.
- Freeze the full pipeline binding for each evaluation and record end-to-end results, not just first-pass model quality.
- Keep public audits blocked until the exact analyzer/model/prompt/runtime binding has passed the separately documented benchmark and approval process, or the publication policy is deliberately changed through its own reviewed work. Scaling candidate intake does not authorize publication.
- Publish only packages whose graph, package, tool receipts, source mappings, human dispositions, and public inventory all refer to the same exact artifact digests.

## Acceptance invariants for implementation

1. Every rendered node and edge resolves to an exact canonical record or is visibly labeled as a review proposal.
2. Every source-to-premise path includes an edition, locator, passage digest, typed source role, and source-review disposition.
3. Every claim-to-finding path shows ordered submitted inference links and the separately computed formal-verifier receipt, without conflating either status or claiming that formulas prove their text interpretation.
4. Review submissions are append-only and bind to the exact bytes each reviewer saw. A later edit creates a new digest and requires affected reviews to be repeated.
5. A reviewer cannot adjudicate their own work; two separate Codex sessions do not count as two humans. Identity and qualification checks happen outside the public record and produce verifiable pseudonymous signatures.
6. Disagreement, missing evidence, blocked rights, malformed artifacts, unsupported source mapping, or stale rendering cannot be converted into a publishable graph by the visualization stage.
7. The renderer accepts only validated projection data, uses no network access, escapes all labels, and produces a deterministic output bound to the package digest.
8. Existing package and public-feed gates remain authoritative. A failed graph build blocks or suppresses that graph artifact, but does not bypass or replace a verifier result or hide an otherwise valid audit summary and package link.

## Remaining first-publication work

The typed Rust projection, package-verifying CLI paths, deterministic Mermaid source renderer, detached manifest contract, feed builder, and bilingual lazy graph UI are implemented in the current worktree. Python contract tests cover multi-claim batch invocation, package/report binding failures, trusted-report mismatch, stale-artifact detection, optional graph suppression, and record limits; browser tests cover differing claim/finding IDs, safe URLs, ordered premises, and label escaping. These latest optional-suppression and size-limit changes need their focused test run. The Rust batch command has not yet been compiled in this environment, and the tests have not yet exercised a real export through that compiled command. `dist/visualizations.json` is an empty baseline because the public analyzer registry approves no production analyzer and the current audit list has no entries. Before treating graph publication as production-ready:

1. Keep the graph-projection and visualization-manifest JSON Schemas checked in and validated in CI, alongside runtime semantic and digest checks.
2. CI now runs the real `graph-export-all` through the Site artifact builder twice on the synthetic package, validates graph and manifest schemas and bindings, compares the complete output bytes, and confirms a package mutation suppresses the optional graph. The native Doran build remains pending until Windows servicing completes; a separate checked-in generated-output fixture is unnecessary while CI compares repeated output directly.
3. Extend the real-command smoke with claim/report/graph-reference/manifest tampering cases. Existing Python and browser contract tests cover malformed projections, trusted-report mismatches, stale artifacts, and graph-load failures; keep these checks aligned with the real exporter and consumer behavior.
4. Exercise the UI against generated graph fixtures in a browser or DOM harness, including a missing or stale optional graph. Confirm graph failure leaves the valid audit text and package link available and does not alter the formal result.
5. Only then pilot a real, bounded claim as nonpublishing private review work. Do not make a real-work graph public until the analyzer, authenticated human evidence, rights, and release-manifest gates are independently satisfied.

## Rattle showcase slice

Implement this as a separately reviewable slice against the synthetic fixture:

1. Add a synthetic-only Rattle/AnTT example adjacent to `examples/library-gap/` that formalizes the exact existing atom IDs, formulas, and two model witnesses. Keep proof code and generated input separate from the canonical claim package.
2. Add a separate small contract example for the two-review decision table. Show both the Rust function that type-checks while returning the first reason and the complete Rattle contract that requires `Review` for disagreement; include a weak-contract example that demonstrates how missing cases or a restrictive `requires` can make a bad implementation verify.
3. Add a deterministic adapter that derives inputs from the synthetic fixture, rejects missing or extra formula atoms, and emits a detached receipt with exact source, formula, proof, toolchain, dependency, and output digests.
4. Add adversarial examples for a missing assumption, a changed formula, a vacuous `requires` clause, a conclusion/assumption swap, an unproved module, and an unapproved axiom. Each must fail validation or remain visibly blocked.
5. Add the Rattle receipt as a typed node in the agent-native graph, with an accessible text row that says precisely what was proved and lists the declared assumptions. Keep the diagram labeled synthetic and show no halakhic ruling.
6. Keep this nonpublishing and non-authoritative while Open Rattle's explicit production warning applies. Only after the toolchain's trust and deployment status is resolved, a supported pinned build is reproducible, and the HSA path is bound to the exact Rattle-checked implementation should the project consider making the check required in CI. A future production adapter must bind real case/rulebook revisions and pass independent source-to-formalization review before any human disposition.
