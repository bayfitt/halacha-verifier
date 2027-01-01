#!/usr/bin/env python3
"""Synthetic coverage check for HSA's source-work percentile interval.

This is an exploratory workspace artifact, not a project test or a claim about
the held-out HSA corpus.  It compares the implemented pooled source-work
percentile bootstrap with two alternatives under a stated beta-binomial model.
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

import numpy as np


GATE_FLOOR = 0.95
MEANS = (0.80, 0.93, 0.95, 0.97)
CLUSTER_COUNTS = (2, 5, 10, 20, 50)
SIZE_CHOICES = np.array([1, 1, 2, 4, 8, 16, 32], dtype=np.int64)
T_975_BY_CLUSTER_COUNT = {
    2: 12.7062047364,
    5: 2.7764451052,
    10: 2.2621571629,
    20: 2.0930240544,
    50: 2.0095752371,
}
Z_975 = 1.959963984540054


def wilson_interval(successes: np.ndarray, totals: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    rate = successes / totals
    z2 = Z_975 * Z_975
    denominator = 1.0 + z2 / totals
    center = (rate + z2 / (2.0 * totals)) / denominator
    half = Z_975 * np.sqrt(
        rate * (1.0 - rate) / totals + z2 / (4.0 * totals * totals)
    ) / denominator
    return np.maximum(0.0, center - half), np.minimum(1.0, center + half)


def rate_summary(low: np.ndarray, high: np.ndarray, truth: float, floor: float) -> dict[str, float]:
    covered = (low <= truth) & (truth <= high)
    passes = low >= floor
    coverage = float(np.mean(covered))
    pass_rate = float(np.mean(passes))
    count = len(low)
    return {
        "coverage": coverage,
        "coverage_mcse": math.sqrt(coverage * (1.0 - coverage) / count),
        "gate_pass_rate": pass_rate,
        "gate_pass_mcse": math.sqrt(pass_rate * (1.0 - pass_rate) / count),
        "mean_width": float(np.mean(high - low)),
    }


def simulate_scenario(
    *,
    clusters: int,
    size_pattern: str,
    concentration: float,
    truth: float,
    outer_samples: int,
    bootstrap_replicates: int,
    seed: int,
    batch_size: int,
) -> list[dict[str, float | int | str]]:
    """Simulate independent source works and intact-work bootstrap draws."""

    seed_words = [
        seed,
        clusters,
        0 if size_pattern == "balanced_8" else 1,
        int(concentration * 1000),
        int(truth * 1000),
    ]
    rng = np.random.default_rng(np.random.SeedSequence(seed_words))
    pooled_low: list[np.ndarray] = []
    pooled_high: list[np.ndarray] = []
    work_t_low: list[np.ndarray] = []
    work_t_high: list[np.ndarray] = []
    wilson_low: list[np.ndarray] = []
    wilson_high: list[np.ndarray] = []

    lower_index = max(0, math.ceil(0.025 * bootstrap_replicates) - 1)
    upper_index = min(bootstrap_replicates - 1, math.ceil(0.975 * bootstrap_replicates) - 1)
    alpha = truth * concentration
    beta = (1.0 - truth) * concentration

    completed = 0
    while completed < outer_samples:
        batch = min(batch_size, outer_samples - completed)
        if size_pattern == "balanced_8":
            sizes = np.full((batch, clusters), 8, dtype=np.int64)
        else:
            sizes = rng.choice(SIZE_CHOICES, size=(batch, clusters), replace=True)

        work_probabilities = rng.beta(alpha, beta, size=(batch, clusters))
        successes = rng.binomial(sizes, work_probabilities)
        total_successes = successes.sum(axis=1)
        total_observations = sizes.sum(axis=1)
        low_wilson, high_wilson = wilson_interval(total_successes, total_observations)
        wilson_low.append(low_wilson)
        wilson_high.append(high_wilson)

        work_rates = successes / sizes
        work_means = work_rates.mean(axis=1)
        work_sds = work_rates.std(axis=1, ddof=1)
        t_half = T_975_BY_CLUSTER_COUNT[clusters] * work_sds / math.sqrt(clusters)
        work_t_low.append(np.maximum(0.0, work_means - t_half))
        work_t_high.append(np.minimum(1.0, work_means + t_half))

        indices = rng.integers(
            0,
            clusters,
            size=(batch, bootstrap_replicates, clusters),
            dtype=np.int16,
        )
        draw_successes = np.take_along_axis(successes[:, None, :], indices, axis=2).sum(axis=2)
        draw_sizes = np.take_along_axis(sizes[:, None, :], indices, axis=2).sum(axis=2)
        draw_rates = draw_successes / draw_sizes
        ordered = np.partition(draw_rates, (lower_index, upper_index), axis=1)
        pooled_low.append(ordered[:, lower_index])
        pooled_high.append(ordered[:, upper_index])
        completed += batch

    methods = {
        "source_work_percentile": (np.concatenate(pooled_low), np.concatenate(pooled_high)),
        "item_wilson_independence_baseline": (
            np.concatenate(wilson_low),
            np.concatenate(wilson_high),
        ),
        "equal_work_t_interval": (
            np.concatenate(work_t_low),
            np.concatenate(work_t_high),
        ),
    }
    rows: list[dict[str, float | int | str]] = []
    for method, (low, high) in methods.items():
        summary = rate_summary(low, high, truth, GATE_FLOOR)
        rows.append(
            {
                "clusters": clusters,
                "size_pattern": size_pattern,
                "beta_concentration": concentration,
                "work_accuracy_icc": 1.0 / (concentration + 1.0),
                "true_item_weighted_accuracy": truth,
                "outer_samples": outer_samples,
                "bootstrap_replicates": bootstrap_replicates,
                "gate_floor": GATE_FLOOR,
                "expected_observations": clusters
                * (8.0 if size_pattern == "balanced_8" else float(SIZE_CHOICES.mean())),
                "method": method,
                **summary,
            }
        )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outer-samples", type=int, default=1000)
    parser.add_argument("--bootstrap-replicates", type=int, default=1000)
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--seed", type=int, default=20261228)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("hsa_cluster_bootstrap_calibration.csv"),
    )
    args = parser.parse_args()
    if args.outer_samples < 100 or args.bootstrap_replicates < 100 or args.batch_size < 1:
        parser.error("use at least 100 outer samples and bootstrap replicates, and a positive batch size")

    rows: list[dict[str, float | int | str]] = []
    for clusters in CLUSTER_COUNTS:
        for size_pattern in ("balanced_8", "independent_imbalanced"):
            for concentration in (2.0, 10.0):
                for truth in MEANS:
                    rows.extend(
                        simulate_scenario(
                            clusters=clusters,
                            size_pattern=size_pattern,
                            concentration=concentration,
                            truth=truth,
                            outer_samples=args.outer_samples,
                            bootstrap_replicates=args.bootstrap_replicates,
                            seed=args.seed,
                            batch_size=args.batch_size,
                        )
                    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} method/scenario rows to {args.output}")
    print(f"numpy={np.__version__} seed={args.seed}")
    print(
        "Monte Carlo standard errors are in the CSV; at 1,000 outer samples, "
        "coverage rates near 95% have about 0.7 percentage points of MC error."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
