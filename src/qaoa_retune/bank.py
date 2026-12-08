"""Offline angle-bank, linear-ramp, and perturbation calibration on train source graphs."""

from __future__ import annotations

import math
import time
from typing import Any, Sequence

import numpy as np
from scipy.optimize import minimize

from .graphs import WeightedGraph
from .io_utils import atomic_write_json, config_sha256, read_json_safe
from .simulator import QAOASimulator


# Reference literature-inspired starting angles for 3-regular MaxCut under
# negative-exponent mean-scaled convention (Section 2 & Section 5.1).
# Origin: standard p=1,2 3-regular MaxCut fixed-angle centers (cf. Wurtz & Love / Shaydulin et al.
# after sign alignment to exp(-i*gamma*C_G) and exp(-i*beta*sum X)).
REFERENCE_INIT_ANGLES: dict[int, dict[str, Any]] = {
    1: {
        "gammas": [0.615],
        "betas": [0.393],
        "origin": "3-regular MaxCut p=1 literature center, negative-exponent mean-scaled",
    },
    2: {
        "gammas": [0.488, 0.897],
        "betas": [0.555, 0.293],
        "origin": "3-regular MaxCut p=2 literature center, negative-exponent mean-scaled",
    },
}


def linear_ramp_angles(depth: int, gamma_max: float, beta_max: float) -> tuple[list[float], list[float]]:
    """Construct a depth-p linear ramp schedule (Azfar & Ke control adapted to MaxCut)."""
    if depth <= 1:
        return [float(gamma_max)], [float(beta_max)]
    gammas = [float(gamma_max) * ((ell + 1) / depth) for ell in range(depth)]
    betas = [float(beta_max) * (1.0 - ell / depth) for ell in range(depth)]
    return gammas, betas


def calibrate_transfer_bank(
    train_graphs: Sequence[WeightedGraph],
    depth: int,
    scale_mode: str,
    simulator: QAOASimulator,
    seed: int = 0,
    max_evals: int = 80,
) -> dict[str, Any]:
    """Optimize a single shared transfer angle vector on train source graphs via exact expectation."""
    t0 = time.perf_counter()
    ref = REFERENCE_INIT_ANGLES[depth]
    x0 = np.array(ref["gammas"] + ref["betas"], dtype=np.float64)

    # Coarse batched random + local grid around reference center using fast GPU/CPU batching
    rng = np.random.default_rng(seed)
    n_grid = 25
    perturb = rng.normal(loc=0.0, scale=0.18, size=(n_grid - 1, 2 * depth))
    candidates = np.vstack([x0[None, :], x0[None, :] + perturb])
    candidates[:, :depth] = np.clip(candidates[:, :depth], 0.05, math.pi)
    candidates[:, depth:] = np.clip(candidates[:, depth:], 0.05, math.pi / 2.0)

    batch_vals = simulator.batched_exact_expectations(train_graphs, candidates, scale_mode=scale_mode)
    best_idx = int(np.argmax(batch_vals))
    best_x = candidates[best_idx].copy()
    best_val = float(batch_vals[best_idx])
    eval_count = int(n_grid)

    # SciPy Powell polish over exact train expectation
    remaining_budget = max(10, max_evals - eval_count)

    def objective(theta: np.ndarray) -> float:
        nonlocal eval_count, best_x, best_val
        g = np.clip(theta[:depth], 0.01, math.pi)
        b = np.clip(theta[depth:], 0.01, math.pi / 2.0)
        vals = [simulator.exact_expectation(gr, g, b, scale_mode=scale_mode) for gr in train_graphs]
        mean_v = float(np.mean(vals))
        eval_count += 1
        if mean_v > best_val:
            best_val = mean_v
            best_x = np.concatenate([g, b])
        return -mean_v

    minimize(
        objective,
        best_x,
        method="Powell",
        options={"maxfev": remaining_budget, "xtol": 1e-3, "ftol": 1e-4},
    )

    elapsed = time.perf_counter() - t0
    return {
        "init_name": "transfer_scaled",
        "depth": depth,
        "scale_mode": scale_mode,
        "reference_origin": ref["origin"],
        "reference_angles": x0.tolist(),
        "angles": best_x.tolist(),
        "gammas": best_x[:depth].tolist(),
        "betas": best_x[depth:].tolist(),
        "train_mean_expected_cut": float(best_val),
        "offline_simulator_evals": int(eval_count),
        "offline_graph_evals": int(eval_count * len(train_graphs)),
        "offline_wall_seconds": float(elapsed),
    }


def calibrate_linear_ramp(
    train_graphs: Sequence[WeightedGraph],
    depth: int,
    scale_mode: str,
    simulator: QAOASimulator,
    seed: int = 0,
    max_evals: int = 60,
) -> dict[str, Any]:
    """Tune 2-parameter linear ramp (gamma_max, beta_max) on train source graphs."""
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed + 17)
    n_grid = 25
    g_cand = rng.uniform(0.3, 1.4, size=n_grid)
    b_cand = rng.uniform(0.2, 0.8, size=n_grid)
    angle_rows = []
    for gm, bm in zip(g_cand, b_cand):
        gs, bs = linear_ramp_angles(depth, float(gm), float(bm))
        angle_rows.append(gs + bs)
    batch_vals = simulator.batched_exact_expectations(
        train_graphs, np.array(angle_rows, dtype=np.float64), scale_mode=scale_mode
    )
    best_idx = int(np.argmax(batch_vals))
    best_params = np.array([g_cand[best_idx], b_cand[best_idx]], dtype=np.float64)
    best_val = float(batch_vals[best_idx])
    eval_count = int(n_grid)

    def objective(ab: np.ndarray) -> float:
        nonlocal eval_count, best_params, best_val
        gm = float(np.clip(ab[0], 0.05, math.pi))
        bm = float(np.clip(ab[1], 0.05, math.pi / 2.0))
        gs, bs = linear_ramp_angles(depth, gm, bm)
        mean_v = float(np.mean([simulator.exact_expectation(gr, gs, bs, scale_mode=scale_mode) for gr in train_graphs]))
        eval_count += 1
        if mean_v > best_val:
            best_val = mean_v
            best_params = np.array([gm, bm], dtype=np.float64)
        return -mean_v

    minimize(
        objective,
        best_params,
        method="Nelder-Mead",
        options={"maxfev": max(10, max_evals - eval_count), "xatol": 1e-3, "fatol": 1e-4},
    )
    gs, bs = linear_ramp_angles(depth, float(best_params[0]), float(best_params[1]))
    elapsed = time.perf_counter() - t0
    return {
        "init_name": "linear_ramp",
        "depth": depth,
        "scale_mode": scale_mode,
        "ramp_params": {"gamma_max": float(best_params[0]), "beta_max": float(best_params[1])},
        "angles": gs + bs,
        "gammas": gs,
        "betas": bs,
        "train_mean_expected_cut": float(best_val),
        "offline_simulator_evals": int(eval_count),
        "offline_graph_evals": int(eval_count * len(train_graphs)),
        "offline_wall_seconds": float(elapsed),
    }


def select_probe_perturbation(
    train_graphs: Sequence[WeightedGraph],
    base_angles: Sequence[float],
    step_rad: float,
    scale_mode: str,
    simulator: QAOASimulator,
) -> dict[str, Any]:
    """Select the single best +-step_rad coordinate perturbation on train source graphs."""
    t0 = time.perf_counter()
    base = np.asarray(base_angles, dtype=np.float64)
    dim = len(base)
    cands = []
    meta = []
    for coord in range(dim):
        for sign in (+1.0, -1.0):
            cand = base.copy()
            cand[coord] += sign * step_rad
            cands.append(cand)
            meta.append((coord, sign))

    batch = np.array(cands, dtype=np.float64)
    scores = simulator.batched_exact_expectations(train_graphs, batch, scale_mode=scale_mode)
    best_idx = int(np.argmax(scores))
    best_coord, best_sign = meta[best_idx]
    delta = np.zeros(dim, dtype=np.float64)
    delta[best_coord] = best_sign * step_rad

    elapsed = time.perf_counter() - t0
    return {
        "step_rad": float(step_rad),
        "coord_index": int(best_coord),
        "sign": float(best_sign),
        "delta": delta.tolist(),
        "candidate_angles": (base + delta).tolist(),
        "train_mean_expected_cut": float(scores[best_idx]),
        "all_candidate_scores": [
            {"coord": int(c), "sign": float(s), "mean_expected_cut": float(sc)}
            for (c, s), sc in zip(meta, scores.tolist())
        ],
        "offline_simulator_evals": int(len(cands)),
        "offline_graph_evals": int(len(cands) * len(train_graphs)),
        "offline_wall_seconds": float(elapsed),
    }


def build_or_load_bank(
    stage_name: str,
    stage_cfg: dict[str, Any],
    train_graphs: Sequence[WeightedGraph],
    bank_path: Path,
    device: str = "cpu",
    resume: bool = True,
) -> dict[str, Any]:
    """Calibrate (or load cached) angle banks and probe perturbations on train source graphs."""
    bank_spec = {
        "stage_name": stage_name,
        "depths": stage_cfg["experiment"]["depths"],
        "sizes": stage_cfg["dataset"]["sizes"],
        "scale_mode": stage_cfg["experiment"].get("scale_mode", "mean"),
        "probe_step_rad": stage_cfg["experiment"].get("probe_step_rad", 0.1),
        "train_graph_ids": [g.graph_id for g in train_graphs if g.split == "train" and g.weight_dist == "source"],
        "master_seed": stage_cfg["dataset"]["master_seed"],
    }
    bank_hash = config_sha256(bank_spec)

    if resume and bank_path.exists():
        existing = read_json_safe(bank_path)
        if isinstance(existing, dict) and existing.get("bank_hash") == bank_hash:
            return existing

    sim = QAOASimulator(device=device)
    scale_mode = str(stage_cfg["experiment"].get("scale_mode", "mean"))
    step_rad = float(stage_cfg["experiment"].get("probe_step_rad", 0.1))
    master_seed = int(stage_cfg["dataset"]["master_seed"])
    compare_ramp = bool(stage_cfg["experiment"].get("compare_linear_ramp", False))

    entries: dict[str, Any] = {}
    for n in stage_cfg["dataset"]["sizes"]:
        n_train = [g for g in train_graphs if g.n_nodes == int(n) and g.split == "train" and g.weight_dist == "source"]
        if not n_train:
            continue
        for p in stage_cfg["experiment"]["depths"]:
            p = int(p)
            key = f"n{n}_p{p}"
            t_bank = calibrate_transfer_bank(n_train, p, scale_mode, sim, seed=master_seed + int(n) * 10 + p)
            pert_transfer = select_probe_perturbation(n_train, t_bank["angles"], step_rad, scale_mode, sim)
            entry: dict[str, Any] = {
                "n_nodes": int(n),
                "depth": p,
                "transfer_scaled": {
                    **t_bank,
                    "perturbation": pert_transfer,
                },
            }
            if compare_ramp:
                r_bank = calibrate_linear_ramp(n_train, p, scale_mode, sim, seed=master_seed + int(n) * 10 + p)
                pert_ramp = select_probe_perturbation(n_train, r_bank["angles"], step_rad, scale_mode, sim)
                entry["linear_ramp"] = {
                    **r_bank,
                    "perturbation": pert_ramp,
                }
            entries[key] = entry

    payload = {
        "stage_name": stage_name,
        "bank_hash": bank_hash,
        "device_calibrated": device,
        "entries": entries,
    }
    atomic_write_json(bank_path, payload)
    return payload
