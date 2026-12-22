# Hebrew and Aramaic semantic analyzer evaluation

## Current status

There is no production Hebrew/Aramaic semantic analyzer in this repository. `scripts/run_source_analysis.py` validates an adapter's structured output, requires explanations and uncertainty fields, and binds the inputs and outputs into SHA-256 digests. The digest proves which text and response were packaged; it does not prove that the response reads the source correctly. A synthetic adapter only checks the package workflow.

The formal proof tools check the formulas that an adapter supplies. They do not prove that an Aramaic passage means a Hebrew proposition, that an author attributed an opinion correctly, or that every material premise was found. Keep these as separate checks in every public report.

## Candidate evidence

- The 2023 [DictaLM paper](https://arxiv.org/abs/2309.14568) describes DictaLM-Rab as a foundation model for Rabbinic/Historical Hebrew and calls the release preliminary. The paper does not establish performance on Babylonian Aramaic, halachic chain reconstruction, or source-to-formula verification. Treat DictaLM-Rab as a benchmark candidate, not a trusted analyzer.
- The [Dicta-LM 3.0 technical report](https://dicta.org.il/publications/DictaLM_3_0___Techincal_Report.pdf) describes 24B, 12B and 1.7B model families with 65k-token context. Its chat benchmark covers translation, summarization, Winograd, Israeli trivia and diacritization; it does not test halachic reasoning or Babylonian Aramaic. The report describes a Hebrew/English training mixture and mentions historical Hebrew sources, including Sefaria, but that does not establish coverage or accuracy for any specific source edition.
- The [DictaLM 3.0 1.7B Thinking card](https://huggingface.co/dicta-il/DictaLM-3.0-1.7B-Thinking) identifies a BF16 Hebrew/English reasoning model and shows how to run it with Transformers or vLLM. The [24B Thinking W4A16 card](https://huggingface.co/dicta-il/DictaLM-3.0-24B-Thinking-W4A16) says this 4-bit model can fit on one 24GB GPU. Those deployment notes establish feasible test configurations, not source-reading quality.

These sources describe candidate models and their own benchmark claims. They do not provide an independent benchmark for complete responsa, Rishonim, or the distinction between an unsupported inference and a contradiction. Do not select a production model from a general Hebrew leaderboard score.

## What an approval record must contain

The registry validator rejects an evaluation record that only has a name and an approved label. A record binds to the exact engine, adapter, model, prompt and runtime hashes in the approval entry. Each corpus, split, annotation, adjudication, run and error report reference is a repository-relative path plus a SHA-256 digest. The checker rejects path traversal and symlinks, verifies file bytes, and checks that each per-item record matches its stable item and run IDs. Keep private Reader text and notes out of those files; publish only evidence that is permitted to release.

The hashed per-item split manifest records stable item, work, edition, author and period IDs, language and partition. The checker verifies that work, edition, author and period groups do not cross train, validation and test partitions. The held-out manifest must enumerate every test item exactly; its work, edition and sample counts and language list must match the test rows. The unused-for-selection flag remains a human-attested statement, and this split check cannot rule out public-source exposure during model pretraining.

Each test item must have two or more distinct annotation files and one adjudication outcome file, all hash-bound to the item ID. Every test item must also appear exactly once in each repeated run. The loader compares normalized semantic outputs and recomputes the number of stable items.

All seven tasks record sample counts, precision/recall counts, exact-match counts, confidence intervals, error totals and hash-bound per-item error reports. The hsa-semantic-v1 policy pins task-specific lower confidence-bound floors and zero limits for listed critical error types. CI metadata names the method (cluster_bootstrap), resampling unit (source_work), seed and replicate count. The loader checks arithmetic, interval ordering and policy floors, but does not rerun the statistical analysis or prove the labels.

Approval still requires a dated decision and at least two distinct named reviewers with source-language and formal-methods roles. Names and qualification strings are not identity or credential verification, and the loader does not establish reviewer independence. The production registry remains empty. The contract is defined in `schema/approved-analyzers.schema.json` and enforced by `scripts/semantic_analyzer_registry.py`.

These checks validate file binding and selected structural relationships, not the truth of benchmark labels, source edition quality, reviewer identity or model correctness. The CI method, seed and intervals are recorded, but the loader does not reproduce the statistical calculation. Human reviewers must inspect the bound evidence. No automatic score currently populates the production registry, which remains empty.

## Benchmark before integration

1. Build an evaluation set from complete simanim, teshuvot, self-contained chapters and substantial standalone essays by named authors or institutions. Label exact edition-specific passages, page/section locators, language, attribution, historical layer, premise role, proposition, atom meanings, and each material inference. Keep the published work-unit boundary and the rest of each book visible.
2. Have qualified readers adjudicate the labels against the cited edition. Keep source disagreements and uncertain translations explicitly unresolved. Do not put private Reader files or notes into a public benchmark; only publish text and metadata for which release is permitted.
3. Split by source work, author and period before prompting or tuning. Keep a held-out test set that has not been used to choose prompts, models or thresholds. Include Hebrew and Aramaic, abbreviations, quotations, reported views, interpretive steps, added premises, and cases that distinguish a missing reason from an actual contradiction.
4. Test at least one Rabbinic/Historical Hebrew candidate and one current Hebrew chat model, initially comparing DictaLM-Rab with a small DictaLM 3.0 reasoning model. Use a larger model only after the small baseline reveals a measurable accuracy need. For a full local run on the current Debian host, first recheck available memory and GPU; the observed host had eight CPUs, about 14 GiB total RAM, no `nvidia-smi`, and only about 1.2 GiB available. Use Modal for GPU benchmarks. Check current Modal usage before larger sweeps.
5. Pin the model revision and weight-file digest, tokenizer revision and digest, inference runtime/container digest, prompt digest, schema, decoder settings, hardware, and complete raw response. Repeat runs to measure stability. Record truncation and context-window failures as failures, not as successful empty analyses.
6. Report per-task precision, recall and exact-match rates for source span/locator, attribution and layer, premise-role extraction, proposition-to-formula mapping, atom meanings, omitted material claims, and first issue classification. Report false `supported` decisions separately, with confidence intervals and examples. A high average score must not hide an error class that can publish a false attribution or turn a missing reason into a contradiction. Put every reported count, 95% confidence interval and per-task error report digest into the structured evaluation record before review.
7. Route model disagreement, a missing source span, a translation dispute, a low-confidence output, or an out-of-scope text to `ambiguous` or `unsupported`. A deterministic seed and a successful Lean/cvc5/MM0 check do not resolve those semantic failures.

## Release boundary

During the pilot, adapter assessments are proposals for audit. They are not proof objects and do not become true because their hashes match. Do not publish a real halachic audit until the held-out benchmark, source-edition checks, error policy and review ownership are documented and the release gate can enforce them. A structurally valid evaluation record is necessary but not sufficient: reviewers must inspect the bound evidence, and the current production allowlist remains empty. Keep the existing synthetic library example labelled synthetic.

The next model integration must be a separately versioned adapter that emits the existing structured protocol. Its output must identify exact source spans and the rationale for every source, proposition and atom mapping. The package verifier remains responsible for the mathematical claims; the adapter must not be allowed to relabel a formal counterexample as semantic contradiction or to make a practical ruling.
