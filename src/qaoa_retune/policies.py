"""Policies A-E, shot-buying ledger enforcement, and source-validation selection."""

from __future__ import annotations

import math
import time
from typing import Any, Sequence

import numpy as np
from scipy.optimize import minimize

from .graphs import ExactOptimum, WeightedGraph, evaluate_bitstrings_cut
from .io_utils import derive_seed
from .ledger import RunLedger
from .simulator import QAOASimulator


class _EvalLimitReached(Exception):
    """Internal signal when local optimization consumes all allowed shot evaluations."""


class ShotBuyer:
    """Only permitted interface for quantum policies to purchase shots and log to RunLedger."""

    def __init__(
        self,
        simulator: QAOASimulator,
        ledger: RunLedger,
        graph: WeightedGraph,
        depth: int,
        scale_mode: str,
        master_seed: int,
        replicate: int,
        readout_error: float = 0.0,
        seed_policy_alias: str | None = None,
    ) -> None:
        self.simulator = simulator
        self.ledger = ledger
        self.graph = graph
        self.depth = depth
        self.scale_mode = scale_mode
        self.master_seed = master_seed
        self.replicate = replicate
        self.readout_error = readout_error
        self.seed_policy_alias = seed_policy_alias
        self._step_counter = 0

    @property
    def remaining_shots(self) -> int:
        return self.ledger.budget - self.ledger.total_shots

    def buy(
        self,
        stage_name: str,
        angles: Sequence[float],
        shots: int,
        seed_override: int | None = None,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Purchase *shots* at *angles*, record in ledger, and return (bitstrings, cuts)."""
        if shots <= 0:
            return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)
        if shots > self.remaining_shots:
            raise RuntimeError(
                f"Attempted to buy {shots} shots with only {self.remaining_shots} remaining"
            )
        gammas = angles[: self.depth]
        betas = angles[self.depth :]
        if seed_override is not None:
            seed = int(seed_override)
        else:
            seed = derive_seed(
                self.master_seed,
                self.graph.graph_id,
                self.replicate,
                self.seed_policy_alias or self.ledger.policy,
                self.depth,
                self.ledger.budget,
                stage_name,
                self._step_counter,
            )
        self._step_counter += 1
        t0 = time.perf_counter()
        samples, cuts = self.simulator.sample_shots(
            self.graph,
            gammas,
            betas,
            shots=shots,
            seed=seed,
            scale_mode=self.scale_mode,
            readout_error=self.readout_error,
        )
        elapsed = time.perf_counter() - t0
        self.ledger.record_batch(
            stage_name=stage_name,
            angles=angles,
            samples=samples,
            cuts=cuts,
            seed=seed,
            elapsed_seconds=elapsed,
        )
        return samples, cuts


def _refine_angles(
    buyer: ShotBuyer,
    start_angles: Sequence[float],
    refine_budget: int,
    batch_size: int,
    optimizer_name: str,
    stage_prefix: str = "refine",
) -> tuple[list[float], int, str]:
    """Locked shot-limited local refinement protocol shared by Policy B, Policy C, and D_retune."""
    depth = buyer.depth
    dim = 2 * depth
    x0 = np.asarray(start_angles, dtype=np.float64).copy()

    if refine_budget <= 0:
        return x0.tolist(), 0, "none"

    # Partition refine_budget into explicit batches
    max_evals = refine_budget // batch_size
    remainder = refine_budget % batch_size
    if max_evals == 0:
        # Budget smaller than one batch: spend all as one single evaluation at start_angles
        buyer.buy(f"{stage_prefix}_eval0", x0, refine_budget)
        return x0.tolist(), 1, "single_eval"

    # Decide effective optimizer: COBYLA requires >= dim + 2 evaluations to build simplex + step
    effective_opt = optimizer_name
    if optimizer_name == "cobyla" and max_evals < dim + 2:
        effective_opt = "coord_search_fallback"

    evaluated: list[tuple[float, list[float]]] = []
    eval_idx = 0

    def eval_point(theta: np.ndarray) -> float:
        nonlocal eval_idx
        if eval_idx >= max_evals:
            raise _EvalLimitReached()
        ang = np.asarray(theta, dtype=np.float64).copy()
        ang[:depth] = np.clip(ang[:depth], 0.01, math.pi)
        ang[depth:] = np.clip(ang[depth:], 0.01, math.pi / 2.0)
        shots_here = batch_size + (remainder if eval_idx == max_evals - 1 else 0)
        _, cuts = buyer.buy(f"{stage_prefix}_eval{eval_idx}", ang, shots_here)
        mean_c = float(np.mean(cuts))
        evaluated.append((mean_c, ang.tolist()))
        eval_idx += 1
        return -mean_c

    if effective_opt == "cobyla":
        try:
            minimize(
                eval_point,
                x0,
                method="COBYLA",
                options={"maxiter": max_evals, "rhobeg": 0.15, "catol": 1e-4},
            )
        except _EvalLimitReached:
            pass
    else:
        # Explicit deterministic coordinate search (evaluated sequentially up to max_evals)
        step = 0.12
        best_x = x0.copy()
        try:
            best_score = -eval_point(best_x)
            while eval_idx < max_evals:
                improved = False
                for coord in range(dim):
                    for sign in (+1.0, -1.0):
                        if eval_idx >= max_evals:
                            raise _EvalLimitReached()
                        cand = best_x.copy()
                        cand[coord] += sign * step
                        sc = -eval_point(cand)
                        if sc > best_score + 1e-12:
                            best_score = sc
                            best_x = cand
                            improved = True
                if not improved:
                    step *= 0.5
        except _EvalLimitReached:
            pass

    # If COBYLA terminated early before consuming all refine_budget, spend remaining refine shots
    # as extra evaluations at the best observed angle so total refine shots == refine_budget exactly.
    while eval_idx < max_evals:
        best_so_far = max(evaluated, key=lambda item: item[0])[1] if evaluated else x0.tolist()
        shots_here = batch_size + (remainder if eval_idx == max_evals - 1 else 0)
        _, cuts = buyer.buy(f"{stage_prefix}_pad{eval_idx}", best_so_far, shots_here)
        evaluated.append((float(np.mean(cuts)), list(best_so_far)))
        eval_idx += 1

    # Deterministic tie-break: earliest angle achieving maximum sample mean (Python max picks first!)
    best_mean = max(item[0] for item in evaluated)
    selected = next(ang for mean_v, ang in evaluated if abs(mean_v - best_mean) <= 1e-12)
    return selected, eval_idx, effective_opt


def _probe_seeds(master_seed: int, graph: WeightedGraph, depth: int, budget: int, replicate: int) -> tuple[int, int]:
    """Paired probe seeds shared identically by Policy C, D_probe_reuse, and D_probe_retune."""
    s_base = derive_seed(master_seed, graph.graph_id, replicate, "SHARED_PROBE", depth, budget, "base")
    s_cand = derive_seed(master_seed, graph.graph_id, replicate, "SHARED_PROBE", depth, budget, "cand")
    return s_base, s_cand


def run_policy_task(task: dict[str, Any], simulator: QAOASimulator) -> dict[str, Any]:
    """Execute one independent benchmark run and return finalized validated ledger dict."""
    graph = WeightedGraph.from_dict(task["graph"])
    policy = str(task["policy"])
    depth = int(task["depth"])
    budget = int(task["budget"])
    replicate = int(task["replicate"])
    config_hash = str(task["config_hash"])
    master_seed = int(task["master_seed"])
    scale_mode = str(task.get("scale_mode", "mean"))
    readout_error = float(task.get("readout_error", 0.0))

    ledger = RunLedger(
        graph=graph,
        policy=policy,
        depth=depth,
        budget=budget,
        replicate=replicate,
        config_hash=config_hash,
        device_used=simulator.device_str,
    )

    # Classical baselines (Policy E)
    if policy == "E_uniform":
        seed = derive_seed(master_seed, graph.graph_id, replicate, policy, depth, budget)
        t0 = time.perf_counter()
        rng = np.random.default_rng(seed)
        samples = rng.integers(0, 1 << graph.n_nodes, size=budget, dtype=np.int64)
        cuts = evaluate_bitstrings_cut(samples, graph.edges, graph.weights)
        elapsed = time.perf_counter() - t0
        ledger.record_batch("uniform_sampling", [], samples, cuts, seed, elapsed)
        ledger.metadata = {"classical_evals": budget}
        return ledger.finalize_and_validate()

    if policy.startswith("E_local_search"):
        eval_cap = int(task.get("classical_eval_cap", budget))
        seed = derive_seed(master_seed, graph.graph_id, replicate, policy, depth, budget, eval_cap)
        t0 = time.perf_counter()
        rng = np.random.default_rng(seed)
        n = graph.n_nodes
        # Build adjacency for fast O(degree) delta evaluation
        adj: list[list[tuple[int, float]]] = [[] for _ in range(n)]
        for (u, v), w in zip(graph.edges, graph.weights):
            adj[u].append((v, w))
            adj[v].append((u, w))

        evals_used = 0
        best_samples: list[int] = []
        best_cuts: list[float] = []
        restarts = 0
        while evals_used < eval_cap:
            restarts += 1
            bits = rng.integers(0, 2, size=n, dtype=np.int8)
            z = int(sum((int(bits[q]) << q) for q in range(n)))
            cut_val = float(evaluate_bitstrings_cut(np.array([z], dtype=np.int64), graph.edges, graph.weights)[0])
            evals_used += 1
            best_samples.append(z)
            best_cuts.append(cut_val)

            improved = True
            while improved and evals_used < eval_cap:
                improved = False
                order = rng.permutation(n)
                for q in order:
                    if evals_used >= eval_cap:
                        break
                    # Gain of flipping bit q
                    b_q = int(bits[q])
                    delta = 0.0
                    for nb, w in adj[int(q)]:
                        if int(bits[nb]) == b_q:
                            delta += w
                        else:
                            delta -= w
                    evals_used += 1
                    if delta > 1e-12:
                        bits[q] = 1 - b_q
                        cut_val += delta
                        z ^= (1 << int(q))
                        best_samples.append(z)
                        best_cuts.append(cut_val)
                        improved = True
                        break

        elapsed = time.perf_counter() - t0
        # Map classical restart solutions into ledger (keeping classical_evals distinct from quantum shots)
        # Pad ledger samples to budget length only if needed for uniform schema, OR store exact restart count
        # Wait: Section 4 states "Pisahkan biaya evaluasi klasik dari pengukuran kuantum."
        # To respect ledger shot conservation cleanly while marking quantum_shots=0, we construct
        # a classical summary directly without falsifying quantum shot count.
        best_arr = np.array(best_cuts, dtype=np.float64)
        bs_arr = np.array(best_samples, dtype=np.int64)
        best_idx = int(np.argmax(best_arr))
        return {
            "status": "OK",
            "graph_id": graph.graph_id,
            "topology_id": graph.topology_id,
            "n_nodes": graph.n_nodes,
            "split": graph.split,
            "weight_dist": graph.weight_dist,
            "weight_mean": graph.mean_weight,
            "weight_cv": graph.weight_cv,
            "policy": policy,
            "depth": depth,
            "budget": budget,
            "replicate": replicate,
            "config_hash": config_hash,
            "device_used": "cpu",
            "total_shots": 0,
            "best_cut": float(best_arr[best_idx]),
            "best_bitstring": int(bs_arr[best_idx]),
            "changepoints": [],
            "elapsed_seconds": float(elapsed),
            "metadata": {
                "classical_evals": int(evals_used),
                "classical_eval_cap": int(eval_cap),
                "restarts": int(restarts),
                "classical_cpu_seconds": float(elapsed),
            },
            "batches": [],
        }

    # Quantum policies A, B, C, D, feature_selector
    base_angles = [float(x) for x in task["base_angles"]]
    cand_angles = [float(x) for x in task.get("cand_angles", base_angles)]
    buyer = ShotBuyer(
        simulator=simulator,
        ledger=ledger,
        graph=graph,
        depth=depth,
        scale_mode=scale_mode,
        master_seed=master_seed,
        replicate=replicate,
        readout_error=readout_error,
    )

    if policy == "A_transfer":
        buyer.buy("transfer_all", base_angles, budget)
        ledger.metadata = {
            "init_name": task.get("init_name", "transfer_scaled"),
            "decision_retuned": False,
            "selected_final_angles": base_angles,
        }
        return ledger.finalize_and_validate()

    if policy == "O_oracle_retune":
        oracle_angles = [float(x) for x in task["oracle_angles"]]
        buyer.buy("oracle_all", oracle_angles, budget)
        ledger.metadata = {
            "init_name": "oracle",
            "decision_retuned": True,
            "selected_final_angles": oracle_angles,
        }
        return ledger.finalize_and_validate()

    tune_fraction = float(task.get("tune_fraction", 0.25))
    batch_size = int(task.get("refine_batch_size", 16))
    optimizer_name = str(task.get("optimizer", "cobyla"))
    tune_budget = int(round(budget * tune_fraction))

    if policy == "B_retune":
        final_angles, eff_evals, opt_used = _refine_angles(
            buyer, base_angles, tune_budget, batch_size, optimizer_name, stage_prefix="B_refine"
        )
        rem = buyer.remaining_shots
        buyer.buy("B_final", final_angles, rem)
        ledger.metadata = {
            "init_name": task.get("init_name", "transfer_scaled"),
            "tune_fraction": tune_fraction,
            "optimizer_requested": optimizer_name,
            "optimizer_used": opt_used,
            "effective_evals": eff_evals,
            "decision_retuned": True,
            "selected_final_angles": final_angles,
        }
        return ledger.finalize_and_validate()

    if policy == "C_feature_selector":
        cv_threshold = float(task["cv_threshold"])
        choose_retune = graph.weight_cv > cv_threshold
        if choose_retune:
            # Common Random Numbers (CRN): identical seed stream to B_retune
            buyer.seed_policy_alias = "B_retune"
            final_angles, eff_evals, opt_used = _refine_angles(
                buyer, base_angles, tune_budget, batch_size, optimizer_name, stage_prefix="B_refine"
            )
            buyer.buy("B_final", final_angles, buyer.remaining_shots)
        else:
            # Common Random Numbers (CRN): identical seed stream to A_transfer
            buyer.seed_policy_alias = "A_transfer"
            final_angles = base_angles
            eff_evals = 0
            opt_used = "none"
            buyer.buy("transfer_all", base_angles, buyer.remaining_shots)
        ledger.metadata = {
            "cv_threshold": cv_threshold,
            "weight_cv": graph.weight_cv,
            "decision_retuned": bool(choose_retune),
            "optimizer_used": opt_used,
            "effective_evals": eff_evals,
            "selected_final_angles": final_angles,
        }
        return ledger.finalize_and_validate()

    adaptive_tau_overrides = {
        "C_adaptive_tau0": 0.0,
        "C_adaptive_tau1": 1.0,
        "C_adaptive_tau2": 2.0,
    }
    if policy in ("C_adaptive", "C_adaptive_scale_probe", "D_probe_reuse", "D_probe_retune") or policy in adaptive_tau_overrides:
        m = max(1, budget // 16)
        if policy == "C_adaptive_scale_probe":
            # Physics-informed rescaling probe candidate along gamma
            g0 = np.asarray(base_angles[:depth], dtype=np.float64)
            b0 = np.asarray(base_angles[depth:], dtype=np.float64)
            if scale_mode == "mean":
                factor = graph.mean_weight / graph.rms_weight if graph.rms_weight > 0 else 1.0
            elif scale_mode == "none":
                factor = 3.0 / graph.mean_weight if graph.mean_weight > 0 else 1.0
            else:
                factor = 0.85
            cand_used = np.concatenate([np.clip(g0 * factor, 0.02, math.pi), b0]).tolist()
            s_base = derive_seed(master_seed, graph.graph_id, replicate, "SHARED_SCALE_PROBE", depth, budget, "base")
            s_cand = derive_seed(master_seed, graph.graph_id, replicate, "SHARED_SCALE_PROBE", depth, budget, "cand")
        else:
            cand_used = cand_angles
            s_base, s_cand = _probe_seeds(master_seed, graph, depth, budget, replicate)

        _, cuts_base = buyer.buy("probe_base", base_angles, m, seed_override=s_base)
        _, cuts_cand = buyer.buy("probe_cand", cand_used, m, seed_override=s_cand)

        total_w = graph.total_weight if graph.total_weight > 0 else 1.0
        y0 = cuts_base / total_w
        y1 = cuts_cand / total_w
        diff = float(np.mean(y1) - np.mean(y0))
        v0 = float(np.var(y0, ddof=1)) if m > 1 else 0.0
        v1 = float(np.var(y1, ddof=1)) if m > 1 else 0.0
        se = math.sqrt(v0 / m + v1 / m)

        tau = adaptive_tau_overrides.get(policy, float(task.get("tau", 1.0)))
        if se <= 1e-15:
            t_stat = float("inf") if diff > 1e-15 else (float("-inf") if diff < -1e-15 else 0.0)
            signal_retune = diff > 1e-15
        else:
            t_stat = diff / se
            signal_retune = t_stat > tau

        mean_better_tail_worse = (float(np.mean(cuts_cand)) > float(np.mean(cuts_base))) and (
            float(np.max(cuts_cand)) < float(np.max(cuts_base))
        )

        if policy == "D_probe_reuse":
            do_retune = False
        elif policy == "D_probe_retune":
            do_retune = True
        else:
            do_retune = signal_retune

        if do_retune:
            rem_tune = max(0, tune_budget - 2 * m)
            final_angles, eff_evals, opt_used = _refine_angles(
                buyer, cand_used, rem_tune, batch_size, optimizer_name, stage_prefix=f"{policy}_refine"
            )
            buyer.buy(f"{policy}_final", final_angles, buyer.remaining_shots)
        else:
            eff_evals = 0
            opt_used = "none"
            final_angles = base_angles
            buyer.buy(f"{policy}_reuse", base_angles, buyer.remaining_shots)

        ledger.metadata = {
            "init_name": task.get("init_name", "transfer_scaled"),
            "probe_m": m,
            "probe_diff_norm": diff,
            "probe_se_norm": se,
            "probe_stat_T": t_stat if math.isfinite(t_stat) else str(t_stat),
            "tau": tau,
            "signal_retune": bool(signal_retune),
            "decision_retuned": bool(do_retune),
            "mean_better_tail_worse": bool(mean_better_tail_worse),
            "optimizer_used": opt_used,
            "effective_evals": eff_evals,
            "selected_final_angles": final_angles,
        }
        return ledger.finalize_and_validate()

    raise ValueError(f"Unknown policy: {policy!r}")


def select_locked_validation_config(
    val_results: Sequence[dict[str, Any]],
    val_graphs: Sequence[WeightedGraph],
    optima_map: dict[str, ExactOptimum],
) -> dict[str, Any]:
    """Select one configuration per policy strictly on source validation graphs by mean gap g."""
    # Group results by (n_nodes, depth, budget, policy_variant_key)
    def gap_of(res: dict[str, Any]) -> float:
        opt = optima_map[res["graph_id"]].optimal_cut
        return (opt - float(res["best_cut"])) / opt if opt > 0 else 0.0

    # Group by (n_nodes, depth, budget)
    regimes: dict[tuple[int, int, int], list[dict[str, Any]]] = {}
    for r in val_results:
        key = (int(r["n_nodes"]), int(r["depth"]), int(r["budget"]))
        regimes.setdefault(key, []).append(r)

    locked: dict[str, Any] = {}
    for (n, p, b), rows in sorted(regimes.items()):
        rkey = f"n{n}_p{p}_B{b}"

        # 1. Select best Policy A initialization (prefer transfer_scaled on exact tie)
        a_groups: dict[str, list[float]] = {}
        for r in rows:
            if r["policy"] == "A_transfer":
                init_name = r["metadata"].get("init_name", "transfer_scaled")
                a_groups.setdefault(init_name, []).append(gap_of(r))
        init_order = ["transfer_scaled", "linear_ramp"] + [
            k for k in sorted(a_groups.keys()) if k not in ("transfer_scaled", "linear_ramp")
        ]
        avail_inits = [k for k in init_order if k in a_groups]
        best_init = min(avail_inits, key=lambda k: float(np.mean(a_groups[k])))
        best_a_gap = float(np.mean(a_groups[best_init]))

        # 2. Select best Policy B config (tune_fraction, optimizer) using best_init
        b_groups: dict[tuple[float, str], list[float]] = {}
        for r in rows:
            if r["policy"] == "B_retune" and r["metadata"].get("init_name", "transfer_scaled") == best_init:
                cfg_k = (float(r["metadata"]["tune_fraction"]), str(r["metadata"]["optimizer_requested"]))
                b_groups.setdefault(cfg_k, []).append(gap_of(r))
        best_b_cfg = min(sorted(b_groups.keys()), key=lambda k: float(np.mean(b_groups[k])))
        best_b_gap = float(np.mean(b_groups[best_b_cfg]))

        # 3. Best fixed policy between A and B
        best_fixed = "A_transfer" if best_a_gap <= best_b_gap else "B_retune"

        # 4. Select best Policy C threshold tau matched to best_init (ties broken by highest tau per Section 4)
        c_rows = [
            r for r in rows
            if r["policy"] == "C_adaptive" and r["metadata"].get("init_name", best_init) == best_init
        ]
        if not c_rows:
            c_rows = [r for r in rows if r["policy"] == "C_adaptive"]
        c_groups: dict[float, list[float]] = {}
        for r in c_rows:
            tau = float(r["metadata"]["tau"])
            c_groups.setdefault(tau, []).append(gap_of(r))
        # Sort descending by tau so tie-breaking favors highest tau
        best_tau = min(sorted(c_groups.keys(), reverse=True), key=lambda k: float(np.mean(c_groups[k])))
        best_c_gap = float(np.mean(c_groups[best_tau]))

        # 5. Select weight_cv threshold for zero-shot feature selector using paired A vs B on validation
        # Evaluate candidate quantiles of source validation weight_cv
        val_cvs = sorted({g.weight_cv for g in val_graphs if g.n_nodes == n and g.split == "validation"})
        cv_candidates = [float(np.quantile(val_cvs, q)) for q in (0.25, 0.50, 0.75, 0.99)] if val_cvs else [0.5]
        # Build lookup (graph_id, rep) -> gap for A and best B
        gap_a_map = {
            (r["graph_id"], r["replicate"]): gap_of(r)
            for r in rows
            if r["policy"] == "A_transfer" and r["metadata"].get("init_name", "transfer_scaled") == best_init
        }
        gap_b_map = {
            (r["graph_id"], r["replicate"]): gap_of(r)
            for r in rows
            if r["policy"] == "B_retune"
            and r["metadata"].get("init_name", "transfer_scaled") == best_init
            and float(r["metadata"]["tune_fraction"]) == best_b_cfg[0]
            and str(r["metadata"]["optimizer_requested"]) == best_b_cfg[1]
        }
        cv_map = {g.graph_id: g.weight_cv for g in val_graphs if g.n_nodes == n and g.split == "validation"}
        best_cv_thresh = cv_candidates[-1]
        best_cv_gap = float("inf")
        for thr in cv_candidates:
            gaps_thr = []
            for gk, ga in gap_a_map.items():
                gb = gap_b_map.get(gk, ga)
                use_b = cv_map.get(gk[0], 0.0) > thr
                gaps_thr.append(gb if use_b else ga)
            mg = float(np.mean(gaps_thr)) if gaps_thr else float("inf")
            if mg < best_cv_gap - 1e-12:
                best_cv_gap = mg
                best_cv_thresh = thr

        locked[rkey] = {
            "n_nodes": n,
            "depth": p,
            "budget": b,
            "best_init": best_init,
            "A_val_mean_gap": best_a_gap,
            "B_val_mean_gap": best_b_gap,
            "best_B_tune_fraction": best_b_cfg[0],
            "best_B_optimizer": best_b_cfg[1],
            "best_fixed_policy": best_fixed,
            "best_C_tau": best_tau,
            "C_val_mean_gap": best_c_gap,
            "best_cv_threshold": best_cv_thresh,
            "validation_summary": {
                "A_by_init": {k: float(np.mean(v)) for k, v in a_groups.items()},
                "B_by_cfg": {f"tf={k[0]}_opt={k[1]}": float(np.mean(v)) for k, v in b_groups.items()},
                "C_by_tau": {str(k): float(np.mean(v)) for k, v in c_groups.items()},
            },
        }
    return locked
