# HSA source-work bootstrap calibration (synthetic)

This is an exploratory, reproducible sensitivity check, not validation on HSA data. The repository still has no rights-cleared held-out corpus with independently adjudicated labels and representative source-work sizes.

## Reproduction

Run from the repository root. The pinned simulation dependency is NumPy 2.2.4:

```sh
python3 research/source-work-bootstrap/hsa_cluster_bootstrap_calibration.py \
  --outer-samples 1000 \
  --bootstrap-replicates 1000 \
  --seed 20261228
```

The run used NumPy 2.2.4 with `default_rng`/PCG64. Full results are in [hsa_cluster_bootstrap_calibration.csv](hsa_cluster_bootstrap_calibration.csv).

## Design

- Metric: one binary exact-match outcome per item/run observation. This isolates the exact-match rate; precision and recall are ratio metrics and were not calibrated here.
- Independent unit: source work. Each simulated work has a latent accuracy drawn from `Beta(mean × concentration, (1 − mean) × concentration)`. Conditional item outcomes are binomial. The implied within-work ICC is `1 / (concentration + 1)`, tested at approximately 0.333 and 0.091.
- Cluster counts: 2, 5, 10, 20, and 50. Sizes were either eight observations per work or independently drawn from `[1, 1, 2, 4, 8, 16, 32]`. Size and accuracy were independent, so the item-weighted target equals the mean latent work accuracy.
- For each dataset, the current pooled source-work percentile method drew the same number of whole works with replacement and used nearest-rank 2.5%/97.5% bounds. Its bootstrap draws used a seeded NumPy stream for speed; the production SHA-256 stream has the same resampling distribution but a different realized sequence.
- Comparators were an item-level Wilson interval (which assumes independent items) and a two-sided Student-t interval over work means. The t interval targets equal-work mean accuracy; that equals the item-weighted target only under this experiment's independence of size and accuracy.
- Each scenario used 1,000 outer datasets and 1,000 bootstrap replicates. Coverage Monte Carlo standard errors are about 0.7 percentage points near 95%. For gate-pass rates, absolute Monte Carlo error is largest near a 50% pass rate, while relative uncertainty grows as pass events become rarer.

## Selected results

The lower-bound pass floor in these examples is 0.95. Values are estimates with Monte Carlo standard error after `±`.

| Works | Sizes / ICC | Coverage when true accuracy is 0.95 | False pass when true accuracy is 0.93 | Pass rate when true accuracy is 0.97 |
|---:|---|---:|---:|---:|
| 2 | Imbalanced / 0.333 | 0.212 ± 0.013 | 0.672 ± 0.015 | 0.838 ± 0.012 |
| 20 | Balanced / 0.333 | 0.865 ± 0.011 | 0.097 ± 0.009 | 0.407 ± 0.016 |
| 20 | Imbalanced / 0.333 | 0.724 ± 0.014 | 0.123 ± 0.010 | 0.472 ± 0.016 |
| 50 | Balanced / 0.091 | 0.935 ± 0.008 | 0.004 ± 0.002 | 0.512 ± 0.016 |
| 50 | Imbalanced / 0.333 | 0.834 ± 0.012 | 0.046 ± 0.007 | 0.450 ± 0.016 |

For the percentile interval, explicit all-success and all-failure bootstrap distributions are `[1, 1]` and `[0, 0]`. Those intervals exclude any population truth below 1 or above 0 respectively, even though unsampled works remain uncertain.

## Interpretation and limits

This beta-binomial design shows that cluster count, work heterogeneity, and size imbalance can materially change coverage and lower-bound pass behavior. The 20-work imbalanced/high-ICC case undercovered by about 23 percentage points at a true rate of 0.95, and accepted a true 0.93 rate about 12% of the time against a 0.95 lower-bound floor. Those figures belong only to this synthetic design; they do not estimate HSA performance or establish a universal minimum cluster count.

The experiment omits size-quality correlation, repeated-run dependence within items, real precision/recall count structures, annotation error, and the HSA corpus sampling design. The comparators also have different assumptions. Do not change the production interval or acceptance floors from this study alone. A statistical reviewer should pre-specify a design from the actual held-out corpus, analyze each metric's target separately, and compare coverage and decision error across realistic cluster-size and error patterns before these intervals control analyzer approval.
