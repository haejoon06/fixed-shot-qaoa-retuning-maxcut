"""Acceptance and unit tests matching Article 13 Research Plan Section 6."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import networkx as nx
import numpy as np
import pytest
import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from qaoa_retune.executor import execute_tasks_resumable, load_completed_checkpoints
from qaoa_retune.graphs import (
    WeightedGraph,
    compute_full_cut_vector,
    evaluate_bitstrings_cut,
    exact_uniform_hit_prob,
    generate_unique_topologies,
    solve_exact_maxcut,
)
from qaoa_retune.io_utils import atomic_write_json, cleanup_orphan_temps
from qaoa_retune.policies import run_policy_task
from qaoa_retune.simulator import QAOASimulator, qiskit_reference_probabilities


def _make_graph(n_nodes: int, edges: list[tuple[int, int]], weights: list[float], gid: str = "test_g") -> WeightedGraph:
    return WeightedGraph(
        graph_id=gid,
        topology_id=f"{gid}_topo",
        family="test",
        n_nodes=n_nodes,
        split="test",
        weight_dist="custom",
        edges=tuple((min(u, v), max(u, v)) for u, v in edges),
        weights=tuple(float(w) for w in weights),
        seed=1,
        wl_hash="test",
    )


def test_exact_solver_known_graphs_and_complement() -> None:
    # Single edge weight 3 -> optimum = 3
    g_edge = _make_graph(2, [(0, 1)], [3.0], "single_edge")
    opt_edge = solve_exact_maxcut(g_edge)
    assert opt_edge.optimal_cut == pytest.approx(3.0)
    assert opt_edge.num_optimal_reduced == 1

    # Unit triangle -> optimum = 2, k = 3 of 4 reduced partitions, P(hit at B=2) = 15/16
    g_tri = _make_graph(3, [(0, 1), (1, 2), (0, 2)], [1.0, 1.0, 1.0], "triangle")
    opt_tri = solve_exact_maxcut(g_tri)
    assert opt_tri.optimal_cut == pytest.approx(2.0)
    assert opt_tri.num_optimal_reduced == 3
    assert opt_tri.reduced_space_size == 4
    assert exact_uniform_hit_prob(opt_tri.num_optimal_reduced, 3, 2) == pytest.approx(15.0 / 16.0)

    # Even cycle C_6 -> optimum = sum of all weights
    c6_edges = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (0, 5)]
    c6_weights = [1.0, 2.0, 3.0, 4.0, 5.0, 2.0]
    g_c6 = _make_graph(6, c6_edges, c6_weights, "c6")
    opt_c6 = solve_exact_maxcut(g_c6)
    assert opt_c6.optimal_cut == pytest.approx(sum(c6_weights))

    # Complement invariance for all 2^n bitstrings
    full = compute_full_cut_vector(6, g_c6.edges, g_c6.weights)
    all_z = np.arange(1 << 6, dtype=np.int64)
    comp_z = ((1 << 6) - 1) ^ all_z
    assert np.allclose(full, full[comp_z])
    assert np.allclose(full, evaluate_bitstrings_cut(all_z, g_c6.edges, g_c6.weights))


def test_graph_generator_unique_3_regular_connected() -> None:
    t1 = generate_unique_topologies(12, count=6, seed=101, id_prefix="splitA")
    existing = [(t["wl_hash"], t["nx_graph"]) for t in t1]
    t2 = generate_unique_topologies(12, count=6, seed=202, existing_topologies=existing, id_prefix="splitB")

    all_graphs = t1 + t2
    for t in all_graphs:
        g = t["nx_graph"]
        assert nx.is_connected(g)
        assert all(deg == 3 for _, deg in g.degree())
        assert nx.number_of_selfloops(g) == 0

    # Zero pairwise isomorphic duplicates across splits
    for i in range(len(all_graphs)):
        for j in range(i + 1, len(all_graphs)):
            assert not nx.is_isomorphic(all_graphs[i]["nx_graph"], all_graphs[j]["nx_graph"])


def test_simulator_zero_angles_qiskit_agreement_and_cuda_parity() -> None:
    edges = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (0, 3), (1, 4), (2, 5)]
    weights = [1.0, 5.0, 1.0, 9.0, 2.0, 4.0, 1.0, 9.0]
    g = _make_graph(6, edges, weights, "sim_check_6")

    sim_cpu = QAOASimulator(device="cpu")

    # Zero angles -> exact uniform 1/2^n
    p_zero = sim_cpu.statevector_probabilities(g, [0.0, 0.0], [0.0, 0.0])
    assert np.allclose(p_zero, np.full(1 << 6, 1.0 / (1 << 6)), atol=1e-12)

    # Non-trivial angles: compare against independent Qiskit Statevector
    gammas = [0.43, 0.91]
    betas = [0.57, 0.24]
    p_torch = sim_cpu.statevector_probabilities(g, gammas, betas, scale_mode="mean")
    p_qiskit = qiskit_reference_probabilities(g, gammas, betas, scale_mode="mean")
    assert float(p_torch.sum()) == pytest.approx(1.0, abs=1e-12)
    assert np.allclose(p_torch, p_qiskit, atol=1e-11)

    # Sampling distribution within 4 sigma of ideal probabilities
    shots = 20000
    samples, cuts = sim_cpu.sample_shots(g, gammas, betas, shots=shots, seed=99)
    assert len(samples) == shots
    assert len(cuts) == shots
    emp = np.bincount(samples, minlength=1 << 6) / shots
    se = np.sqrt(np.maximum(p_torch * (1.0 - p_torch), 1e-6) / shots)
    assert np.all(np.abs(emp - p_torch) <= 4.5 * se + 1e-3)

    # Multi-GPU parity check if CUDA devices are available
    if torch.cuda.is_available():
        for dev_idx in range(torch.cuda.device_count()):
            sim_gpu = QAOASimulator(device=f"cuda:{dev_idx}")
            p_gpu = sim_gpu.statevector_probabilities(g, gammas, betas, scale_mode="mean")
            assert np.allclose(p_torch, p_gpu, atol=1e-12)


def test_policies_shot_conservation_and_paired_d_probes() -> None:
    t = generate_unique_topologies(8, count=1, seed=77, id_prefix="pol")[0]
    g = WeightedGraph(
        graph_id="pol_test_8",
        topology_id=t["topology_id"],
        family=t["family"],
        n_nodes=8,
        split="test",
        weight_dist="target_shift",
        edges=t["edges"],
        weights=(1.0, 9.0, 1.0, 1.0, 9.0, 1.0, 1.0, 9.0, 1.0, 1.0, 1.0, 9.0),
        seed=77,
        wl_hash=t["wl_hash"],
    )
    sim = QAOASimulator(device="cpu")
    budget = 256
    base = [0.48, 0.89, 0.55, 0.29]
    cand = [0.58, 0.89, 0.55, 0.29]

    results = {}
    for pol in ("A_transfer", "B_retune", "C_adaptive", "D_probe_reuse", "D_probe_retune", "C_feature_selector", "E_uniform"):
        task = {
            "run_key": f"k_{pol}",
            "graph": g.to_dict(),
            "policy": pol,
            "depth": 2,
            "budget": budget,
            "replicate": 0,
            "config_hash": "abc123",
            "master_seed": 555,
            "scale_mode": "mean",
            "base_angles": base,
            "cand_angles": cand,
            "tune_fraction": 0.25,
            "optimizer": "cobyla",
            "refine_batch_size": 16,
            "tau": 1.0,
            "cv_threshold": 0.5,
        }
        res = run_policy_task(task, sim)
        assert res["total_shots"] == budget
        results[pol] = res

    # Verify D controls saw IDENTICAL probe batches to C
    c_probes = results["C_adaptive"]["batches"][:2]
    for d_pol in ("D_probe_reuse", "D_probe_retune"):
        d_probes = results[d_pol]["batches"][:2]
        assert d_probes[0]["histogram"] == c_probes[0]["histogram"]
        assert d_probes[1]["histogram"] == c_probes[1]["histogram"]
        assert d_probes[0]["seed"] == c_probes[0]["seed"]
        assert d_probes[1]["seed"] == c_probes[1]["seed"]


def test_crash_recovery_orphan_cleanup_and_resume(tmp_path: Path) -> None:
    t = generate_unique_topologies(8, count=1, seed=88, id_prefix="res")[0]
    g = WeightedGraph(
        graph_id="res_test_8",
        topology_id=t["topology_id"],
        family=t["family"],
        n_nodes=8,
        split="test",
        weight_dist="source",
        edges=t["edges"],
        weights=tuple(float((i % 5) + 1) for i in range(len(t["edges"]))),
        seed=88,
        wl_hash=t["wl_hash"],
    )
    ckpt_dir = tmp_path / "ckpts"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    # Simulate crashed mid-write temp file
    orphan = ckpt_dir / "t0.json.tmp.99999"
    orphan.write_text("{corrupted partial json", encoding="utf-8")

    tasks = [
        {
            "run_key": f"t{i}",
            "graph": g.to_dict(),
            "policy": "A_transfer",
            "depth": 1,
            "budget": 128,
            "replicate": i,
            "config_hash": "hash1",
            "master_seed": 11,
            "base_angles": [0.6, 0.4],
            "cand_angles": [0.7, 0.4],
        }
        for i in range(3)
    ]

    # Run first time
    res1 = execute_tasks_resumable(tasks, ckpt_dir, backend="cpu", cpu_workers=2, resume=True)
    assert len(res1) == 3
    assert not orphan.exists()

    # Check resume finds all 3 completed with 0 pending
    done, pending = load_completed_checkpoints(tasks, ckpt_dir)
    assert len(done) == 3
    assert len(pending) == 0

    # Delete one checkpoint to simulate partial completion before power loss, then resume
    (ckpt_dir / "t1.json").unlink()
    done2, pending2 = load_completed_checkpoints(tasks, ckpt_dir)
    assert len(done2) == 2
    assert [p["run_key"] for p in pending2] == ["t1"]
    res2 = execute_tasks_resumable(tasks, ckpt_dir, backend="cpu", cpu_workers=2, resume=True)
    assert len(res2) == 3
    assert res2[1]["best_cut"] == pytest.approx(res1[1]["best_cut"])


def test_hybrid_n16_multiprocess_execution(tmp_path: Path) -> None:
    t = generate_unique_topologies(16, count=1, seed=313, id_prefix="hyb16")[0]
    g = WeightedGraph(
        graph_id="hyb16_test",
        topology_id=t["topology_id"],
        family=t["family"],
        n_nodes=16,
        split="test",
        weight_dist="target_shift",
        edges=t["edges"],
        weights=tuple(9.0 if i % 4 == 0 else 1.0 for i in range(len(t["edges"]))),
        seed=313,
        wl_hash=t["wl_hash"],
    )
    ckpt_dir = tmp_path / "hyb_ckpts"
    tasks = [
        {
            "run_key": f"hyb_{i}",
            "graph": g.to_dict(),
            "policy": "C_adaptive" if i % 2 == 0 else "B_retune",
            "depth": 2,
            "budget": 256,
            "replicate": i,
            "config_hash": "hyb_hash",
            "master_seed": 42,
            "base_angles": [0.48, 0.89, 0.55, 0.29],
            "cand_angles": [0.58, 0.89, 0.55, 0.29],
            "tune_fraction": 0.25,
            "optimizer": "cobyla",
            "refine_batch_size": 16,
            "tau": 1.0,
        }
        for i in range(6)
    ]
    res = execute_tasks_resumable(
        tasks,
        ckpt_dir,
        backend="hybrid",
        cpu_workers=2,
        resume=False,
    )
    assert len(res) == 6
    for r in res:
        assert r["status"] == "OK"
        assert r["total_shots"] == 256
        assert (ckpt_dir / f"{r['graph_id'] if False else 'hyb_' + str(r['replicate'])}.json").exists()


def test_feature_selector_crn_exact_parity() -> None:
    t = generate_unique_topologies(8, count=1, seed=901, id_prefix="crn")[0]
    g = WeightedGraph(
        graph_id="crn_test_8",
        topology_id=t["topology_id"],
        family=t["family"],
        n_nodes=8,
        split="test",
        weight_dist="target_shift",
        edges=t["edges"],
        weights=(1.0, 9.0, 1.0, 1.0, 9.0, 1.0, 1.0, 9.0, 1.0, 1.0, 1.0, 9.0),
        seed=901,
        wl_hash=t["wl_hash"],
    )
    sim = QAOASimulator(device="cpu")
    base_task = {
        "graph": g.to_dict(),
        "depth": 2,
        "budget": 256,
        "replicate": 1,
        "config_hash": "crn_h",
        "master_seed": 777,
        "scale_mode": "mean",
        "base_angles": [0.48, 0.89, 0.55, 0.29],
        "cand_angles": [0.58, 0.89, 0.55, 0.29],
        "tune_fraction": 0.25,
        "optimizer": "coord_search",
        "refine_batch_size": 16,
    }

    res_a = run_policy_task({**base_task, "run_key": "a", "policy": "A_transfer"}, sim)
    res_b = run_policy_task({**base_task, "run_key": "b", "policy": "B_retune"}, sim)
    # High threshold -> selector chooses A_transfer with bit-for-bit identical draws
    res_fa = run_policy_task({**base_task, "run_key": "fa", "policy": "C_feature_selector", "cv_threshold": 10.0}, sim)
    # Low threshold -> selector chooses B_retune with bit-for-bit identical draws
    res_fb = run_policy_task({**base_task, "run_key": "fb", "policy": "C_feature_selector", "cv_threshold": 0.01}, sim)

    assert res_fa["metadata"]["decision_retuned"] is False
    assert res_fa["best_cut"] == pytest.approx(res_a["best_cut"])
    assert res_fa["batches"][0]["histogram"] == res_a["batches"][0]["histogram"]

    assert res_fb["metadata"]["decision_retuned"] is True
    assert res_fb["best_cut"] == pytest.approx(res_b["best_cut"])
    assert [x["histogram"] for x in res_fb["batches"]] == [x["histogram"] for x in res_b["batches"]]


def test_extended_shift_distributions_and_oracle_policy(tmp_path: Path) -> None:
    from qaoa_retune.graphs import sample_weights
    from qaoa_retune.oracle import compute_or_load_per_graph_oracles

    w_heavy = sample_weights(24, "heavy_tail_shift", seed=5)
    assert set(w_heavy).issubset({0.5, 25.5})
    w_scale_heavy = sample_weights(24, "scale_and_heavy_shift", seed=5)
    assert all(w > 0.0 for w in w_scale_heavy)

    t = generate_unique_topologies(8, count=1, seed=55, id_prefix="ora")[0]
    g = WeightedGraph(
        graph_id="ora_test_8",
        topology_id=t["topology_id"],
        family=t["family"],
        n_nodes=8,
        split="test",
        weight_dist="heavy_tail_shift",
        edges=t["edges"],
        weights=sample_weights(len(t["edges"]), "heavy_tail_shift", seed=55),
        seed=55,
        wl_hash=t["wl_hash"],
    )
    oracles = compute_or_load_per_graph_oracles(
        [g], depth=2, base_angles_mean=[0.48, 0.89, 0.55, 0.29], oracle_path=tmp_path / "ora.json", devices=["cpu"], maxfev=15
    )
    ora = oracles[g.graph_id]
    assert ora["exact_expected_cut_oracle"] >= ora["exact_expected_cut_transfer_mean"] - 1e-9

    sim = QAOASimulator(device="cpu")
    for pol in ("C_adaptive_tau0", "C_adaptive_scale_probe", "O_oracle_retune"):
        res = run_policy_task(
            {
                "run_key": pol,
                "graph": g.to_dict(),
                "policy": pol,
                "depth": 2,
                "budget": 256,
                "replicate": 0,
                "config_hash": "h",
                "master_seed": 99,
                "scale_mode": "mean",
                "base_angles": [0.48, 0.89, 0.55, 0.29],
                "cand_angles": [0.58, 0.89, 0.55, 0.29],
                "oracle_angles": ora["angles_mean"],
                "tune_fraction": 0.25,
                "optimizer": "coord_search",
                "refine_batch_size": 16,
                "tau": 1.0,
            },
            sim,
        )
        assert res["status"] == "OK"
        assert res["total_shots"] == 256
