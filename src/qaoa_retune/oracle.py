"""Post-hoc exact per-graph QAOA angle oracle using dual RTX 3080 Ti GPUs."""

from __future__ import annotations

import math
import multiprocessing as mp
import queue
import time
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import torch
from scipy.optimize import minimize

from .graphs import WeightedGraph
from .io_utils import atomic_write_json, config_sha256, derive_seed, read_json_safe
from .simulator import QAOASimulator


def _optimize_single_graph_oracle(
    graph: WeightedGraph,
    depth: int,
    base_angles_mean: Sequence[float],
    sim: QAOASimulator,
    seed: int,
    maxfev: int = 50,
) -> dict[str, Any]:
    """Find per-graph optimal depth-p angles under mean scaling via multi-start GPU search + Powell polish."""
    t0 = time.perf_counter()
    x_transfer = np.asarray(base_angles_mean, dtype=np.float64)
    gammas0 = x_transfer[:depth]
    betas0 = x_transfer[depth:]

    # Transfer expectation under mean scaling
    exp_transfer = sim.exact_expectation(graph, gammas0, betas0, scale_mode="mean")

    # RMS-rescaled starting point: gamma_mean_equiv = gamma * (mean_w / rms_w)
    ratio = graph.mean_weight / graph.rms_weight if graph.rms_weight > 0 else 1.0
    x_rms_adj = np.concatenate([np.clip(gammas0 * ratio, 0.05, math.pi), betas0])

    # 8 deterministic random restarts + transfer + RMS-adjusted = 10 batched candidates
    rng = np.random.default_rng(seed)
    rand_g = rng.uniform(0.1, math.pi * 0.9, size=(8, depth))
    rand_b = rng.uniform(0.05, math.pi * 0.45, size=(8, depth))
    rand_cands = np.hstack([rand_g, rand_b])
    candidates = np.vstack([x_transfer[None, :], x_rms_adj[None, :], rand_cands])

    batch_vals = sim.batched_exact_expectations([graph], candidates, scale_mode="mean")
    best_idx = int(np.argmax(batch_vals))
    best_x = candidates[best_idx].copy()
    best_val = float(batch_vals[best_idx])
    eval_count = int(len(candidates))

    def objective(theta: np.ndarray) -> float:
        nonlocal best_x, best_val, eval_count
        g = np.clip(theta[:depth], 0.01, math.pi)
        b = np.clip(theta[depth:], 0.01, math.pi / 2.0)
        val = sim.exact_expectation(graph, g, b, scale_mode="mean")
        eval_count += 1
        if val > best_val:
            best_val = val
            best_x = np.concatenate([g, b])
        return -val

    minimize(
        objective,
        best_x,
        method="Powell",
        options={"maxfev": maxfev, "xtol": 1e-3, "ftol": 1e-4},
    )

    # Exploit exact scalar scale invariance:
    # gamma_mean * (C / mean_w) == gamma_rms * (C / rms_w) == gamma_none * C
    g_mean = best_x[:depth]
    b_opt = best_x[depth:]
    mean_w = graph.mean_weight if graph.mean_weight > 0 else 1.0
    rms_w = graph.rms_weight if graph.rms_weight > 0 else 1.0
    g_rms = g_mean * (rms_w / mean_w)
    g_none = g_mean / mean_w

    elapsed = time.perf_counter() - t0
    return {
        "graph_id": graph.graph_id,
        "topology_id": graph.topology_id,
        "n_nodes": graph.n_nodes,
        "depth": depth,
        "weight_dist": graph.weight_dist,
        "angles_mean": np.concatenate([g_mean, b_opt]).tolist(),
        "angles_rms": np.concatenate([g_rms, b_opt]).tolist(),
        "angles_none": np.concatenate([g_none, b_opt]).tolist(),
        "exact_expected_cut_oracle": float(best_val),
        "exact_expected_cut_transfer_mean": float(exp_transfer),
        "expected_cut_gain": float(best_val - exp_transfer),
        "oracle_evals": int(eval_count),
        "elapsed_seconds": float(elapsed),
    }


def _oracle_worker(
    task_q: mp.Queue,
    res_q: mp.Queue,
    device_str: str,
) -> None:
    if device_str.startswith("cuda:"):
        torch.cuda.set_device(int(device_str.split(":")[1]))
    sim = QAOASimulator(device=device_str, max_graph_cache=64, max_prob_cache=64)
    while True:
        try:
            item = task_q.get(timeout=0.5)
        except queue.Empty:
            continue
        if item is None:
            break
        g = WeightedGraph.from_dict(item["graph"])
        out = _optimize_single_graph_oracle(
            graph=g,
            depth=int(item["depth"]),
            base_angles_mean=item["base_angles_mean"],
            sim=sim,
            seed=int(item["seed"]),
            maxfev=int(item["maxfev"]),
        )
        res_q.put(out)


def compute_or_load_per_graph_oracles(
    graphs: Sequence[WeightedGraph],
    depth: int,
    base_angles_mean: Sequence[float],
    oracle_path: Path,
    master_seed: int = 137777,
    maxfev: int = 50,
    devices: Sequence[str] | None = None,
    resume: bool = True,
) -> dict[str, dict[str, Any]]:
    """Compute or load post-hoc per-graph exact QAOA oracles using dual RTX 3080 Ti GPUs."""
    oracle_path = Path(oracle_path)
    spec_hash = config_sha256({
        "depth": depth,
        "base_angles_mean": [round(float(x), 8) for x in base_angles_mean],
        "graph_ids": [g.graph_id for g in graphs],
        "master_seed": master_seed,
        "maxfev": maxfev,
    })

    if resume and oracle_path.exists():
        existing = read_json_safe(oracle_path)
        if isinstance(existing, dict) and existing.get("oracle_hash") == spec_hash:
            return dict(existing["oracles"])

    if devices is None:
        if torch.cuda.is_available() and torch.cuda.device_count() > 0:
            devices = [f"cuda:{i}" for i in range(torch.cuda.device_count())]
        else:
            devices = ["cpu"]

    tasks = [
        {
            "graph": g.to_dict(),
            "depth": depth,
            "base_angles_mean": list(base_angles_mean),
            "seed": derive_seed(master_seed, "oracle", g.graph_id, depth),
            "maxfev": maxfev,
        }
        for g in graphs
    ]

    oracles: dict[str, dict[str, Any]] = {}
    t0 = time.perf_counter()

    if len(devices) == 1 or len(tasks) <= 4:
        sim = QAOASimulator(device=devices[0], max_graph_cache=64, max_prob_cache=64)
        for t in tasks:
            g = WeightedGraph.from_dict(t["graph"])
            res = _optimize_single_graph_oracle(g, depth, base_angles_mean, sim, int(t["seed"]), maxfev)
            oracles[res["graph_id"]] = res
    else:
        ctx = mp.get_context("spawn")
        task_q: mp.Queue = ctx.Queue()
        res_q: mp.Queue = ctx.Queue()
        for t in tasks:
            task_q.put(t)
        for _ in devices:
            task_q.put(None)
        procs = [ctx.Process(target=_oracle_worker, args=(task_q, res_q, dev)) for dev in devices]
        for p in procs:
            p.start()
        try:
            while len(oracles) < len(tasks):
                try:
                    res = res_q.get(timeout=1.0)
                    oracles[res["graph_id"]] = res
                except queue.Empty:
                    if not any(p.is_alive() for p in procs) and res_q.empty():
                        raise RuntimeError("Oracle workers exited unexpectedly.")
        finally:
            for p in procs:
                p.join(timeout=10)
                if p.is_alive():
                    p.terminate()

    payload = {
        "oracle_hash": spec_hash,
        "depth": depth,
        "devices": list(devices),
        "elapsed_seconds": float(time.perf_counter() - t0),
        "num_graphs": len(oracles),
        "oracles": oracles,
    }
    atomic_write_json(oracle_path, payload)
    return oracles
