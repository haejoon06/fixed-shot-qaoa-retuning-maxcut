"""Measurement ledger ensuring strict shot conservation, auditability, and monotonic best cuts."""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Sequence

import numpy as np

from .graphs import WeightedGraph, evaluate_bitstrings_cut


@dataclass
class BatchRecord:
    """Section 6 minimum per-batch ledger schema."""

    graph_id: str
    topology_id: str
    split: str
    weight_dist: str
    policy: str
    depth: int
    budget: int
    replicate: int
    stage_name: str
    angles: list[float]
    shots: int
    best_cut: float
    mean_cut: float
    var_cut: float
    elapsed_seconds: float
    seed: int
    config_hash: str
    histogram: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunLedger:
    """Tracks every purchased measurement batch and sequential best-cut trajectory for one run."""

    graph: WeightedGraph
    policy: str
    depth: int
    budget: int
    replicate: int
    config_hash: str
    device_used: str = "cpu"
    batches: list[BatchRecord] = field(default_factory=list)
    total_shots: int = 0
    best_cut: float = -1.0
    best_bitstring: int | None = None
    changepoints: list[list[float | int]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    _started_at: float = field(default_factory=time.perf_counter, repr=False)

    def record_batch(
        self,
        stage_name: str,
        angles: Sequence[float],
        samples: np.ndarray,
        cuts: np.ndarray,
        seed: int,
        elapsed_seconds: float,
    ) -> None:
        shots = int(len(samples))
        if shots <= 0:
            return
        if self.total_shots + shots > self.budget:
            raise RuntimeError(
                f"Shot budget exceeded for {self.graph.graph_id} ({self.policy}): "
                f"{self.total_shots} + {shots} > {self.budget}"
            )

        prev_best = self.best_cut
        for i in range(shots):
            c = float(cuts[i])
            shot_idx = self.total_shots + i + 1
            if c > self.best_cut:
                self.best_cut = c
                self.best_bitstring = int(samples[i])
                self.changepoints.append([shot_idx, c])
        assert self.best_cut >= prev_best

        counts = Counter(int(x) for x in samples.tolist())
        hist = {str(k): int(v) for k, v in counts.items()}
        batch_best = float(np.max(cuts))
        batch_mean = float(np.mean(cuts))
        batch_var = float(np.var(cuts, ddof=1)) if shots > 1 else 0.0

        self.batches.append(
            BatchRecord(
                graph_id=self.graph.graph_id,
                topology_id=self.graph.topology_id,
                split=self.graph.split,
                weight_dist=self.graph.weight_dist,
                policy=self.policy,
                depth=self.depth,
                budget=self.budget,
                replicate=self.replicate,
                stage_name=stage_name,
                angles=[float(a) for a in angles],
                shots=shots,
                best_cut=batch_best,
                mean_cut=batch_mean,
                var_cut=batch_var,
                elapsed_seconds=float(elapsed_seconds),
                seed=int(seed),
                config_hash=self.config_hash,
                histogram=hist,
            )
        )
        self.total_shots += shots

    def finalize_and_validate(self) -> dict[str, Any]:
        """Assert shot conservation, monotonic changepoints, and exact histogram consistency."""
        if self.total_shots != self.budget:
            raise AssertionError(
                f"Shot conservation failed for {self.graph.graph_id} ({self.policy}): "
                f"total_shots={self.total_shots} != budget={self.budget}"
            )
        summed = sum(b.shots for b in self.batches)
        if summed != self.budget:
            raise AssertionError(f"Batch shot sum {summed} != budget {self.budget}")

        # Verify changepoints are strictly increasing in shot index and cut value
        last_shot = 0
        last_cut = -1.0
        for s_idx, c_val in self.changepoints:
            if int(s_idx) <= last_shot or float(c_val) < last_cut:
                raise AssertionError(f"Non-monotonic changepoint ({s_idx}, {c_val}) after ({last_shot}, {last_cut})")
            last_shot = int(s_idx)
            last_cut = float(c_val)

        # Audit best cut directly from stored bitstring histograms
        all_bs = []
        for b in self.batches:
            hist_sum = sum(b.histogram.values())
            if hist_sum != b.shots:
                raise AssertionError(f"Histogram count {hist_sum} != batch shots {b.shots}")
            all_bs.extend(int(k) for k in b.histogram.keys())
        audit_cuts = evaluate_bitstrings_cut(np.array(all_bs, dtype=np.int64), self.graph.edges, self.graph.weights)
        audit_best = float(np.max(audit_cuts)) if audit_cuts.size else 0.0
        if abs(audit_best - self.best_cut) > 1e-9:
            raise AssertionError(f"Histogram best cut {audit_best} != ledger best_cut {self.best_cut}")

        total_elapsed = time.perf_counter() - self._started_at
        return {
            "status": "OK",
            "graph_id": self.graph.graph_id,
            "topology_id": self.graph.topology_id,
            "n_nodes": self.graph.n_nodes,
            "split": self.graph.split,
            "weight_dist": self.graph.weight_dist,
            "weight_mean": self.graph.mean_weight,
            "weight_cv": self.graph.weight_cv,
            "policy": self.policy,
            "depth": self.depth,
            "budget": self.budget,
            "replicate": self.replicate,
            "config_hash": self.config_hash,
            "device_used": self.device_used,
            "total_shots": self.total_shots,
            "best_cut": float(self.best_cut),
            "best_bitstring": self.best_bitstring,
            "changepoints": self.changepoints,
            "elapsed_seconds": float(total_elapsed),
            "metadata": self.metadata,
            "batches": [b.to_dict() for b in self.batches],
        }


def first_shot_to_target(changepoints: Sequence[Sequence[float | int]], target_cut: float, budget: int) -> tuple[int, bool]:
    """Return (first_shot_reaching_target, censored_flag) from monotonic changepoints."""
    for s_idx, c_val in changepoints:
        if float(c_val) >= target_cut - 1e-9:
            return int(s_idx), False
    return int(budget), True
