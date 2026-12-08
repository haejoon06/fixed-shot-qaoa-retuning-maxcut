"""Reproduce external literature baselines: Shaydulin et al. (2023), Hao et al. (2025), and Comm. Phys. (2025)."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from qaoa_retune.bank import REFERENCE_INIT_ANGLES, calibrate_transfer_bank
from qaoa_retune.graphs import WeightedGraph, generate_unique_topologies, sample_weights, solve_exact_maxcut
from qaoa_retune.io_utils import atomic_write_json, atomic_write_text
from qaoa_retune.policies import run_policy_task
from qaoa_retune.simulator import QAOASimulator, qiskit_reference_probabilities


def try_clone_hao_repo(target_dir: Path) -> dict[str, Any]:
    """Attempt shallow clone of Hao et al. (2025) official repository if git & network allow."""
    repo_url = "https://github.com/jpmorganchase/End-to-End_Protocol_for_High-Quality_QAOA_Parameters.git"
    if (target_dir / ".git").exists():
        try:
            commit = subprocess.check_output(["git", "-C", str(target_dir), "rev-parse", "HEAD"], text=True, timeout=10).strip()
            return {"cloned": True, "path": str(target_dir), "commit": commit, "url": repo_url}
        except Exception as exc:
            return {"cloned": True, "path": str(target_dir), "error": repr(exc), "url": repo_url}
    try:
        subprocess.check_call(
            ["git", "clone", "--depth", "1", repo_url, str(target_dir)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        commit = subprocess.check_output(["git", "-C", str(target_dir), "rev-parse", "HEAD"], text=True, timeout=10).strip()
        return {"cloned": True, "path": str(target_dir), "commit": commit, "url": repo_url}
    except Exception as exc:
        return {"cloned": False, "reason": repr(exc), "url": repo_url}


def main() -> None:
    t0 = time.perf_counter()
    sim = QAOASimulator(device="cuda:0" if __import__("torch").cuda.is_available() else "cpu")

    hao_repo_status = try_clone_hao_repo(ROOT / "references" / "hao_2025")

    # 1. Shaydulin et al. (2023) RMS vs mean vs unscaled weight rescaling check (n=16, p=2)
    train_topos = generate_unique_topologies(16, count=10, seed=5001, id_prefix="lit_train")
    train_graphs = [
        WeightedGraph(
            graph_id=f"lit_tr_{i}",
            topology_id=t["topology_id"],
            family=t["family"],
            n_nodes=16,
            split="train",
            weight_dist="source",
            edges=t["edges"],
            weights=sample_weights(len(t["edges"]), "source", seed=6000 + i),
            seed=6000 + i,
            wl_hash=t["wl_hash"],
        )
        for i, t in enumerate(train_topos)
    ]
    bank_mean = calibrate_transfer_bank(train_graphs, depth=2, scale_mode="mean", simulator=sim, seed=10)
    bank_rms = calibrate_transfer_bank(train_graphs, depth=2, scale_mode="rms", simulator=sim, seed=10)
    bank_none = calibrate_transfer_bank(train_graphs, depth=2, scale_mode="none", simulator=sim, seed=10)

    test_topos = generate_unique_topologies(
        16, count=10, seed=5002, existing_topologies=[(t["wl_hash"], t["nx_graph"]) for t in train_topos], id_prefix="lit_test"
    )
    shaydulin_rows = []
    for dist in ("source", "target_shift", "heavy_tail_shift", "scale_and_heavy_shift"):
        approx_none, approx_mean, approx_rms = [], [], []
        for i, t in enumerate(test_topos):
            g = WeightedGraph(
                graph_id=f"lit_te_{dist}_{i}",
                topology_id=t["topology_id"],
                family=t["family"],
                n_nodes=16,
                split="test",
                weight_dist=dist,
                edges=t["edges"],
                weights=sample_weights(len(t["edges"]), dist, seed=7000 + i),
                seed=7000 + i,
                wl_hash=t["wl_hash"],
            )
            opt = solve_exact_maxcut(g).optimal_cut
            e_none = sim.exact_expectation(g, bank_none["gammas"], bank_none["betas"], scale_mode="none")
            e_mean = sim.exact_expectation(g, bank_mean["gammas"], bank_mean["betas"], scale_mode="mean")
            e_rms = sim.exact_expectation(g, bank_rms["gammas"], bank_rms["betas"], scale_mode="rms")
            approx_none.append(e_none / opt)
            approx_mean.append(e_mean / opt)
            approx_rms.append(e_rms / opt)
        shaydulin_rows.append({
            "weight_dist": dist,
            "mean_approx_ratio_none": float(np.mean(approx_none)),
            "mean_approx_ratio_mean": float(np.mean(approx_mean)),
            "mean_approx_ratio_rms": float(np.mean(approx_rms)),
        })

    # 2. Hao et al. (2025) shot-limited COBYLA tuning reproduction on 10 graphs (16 nodes, p=2, B=1024)
    hao_rows = []
    for i, t in enumerate(test_topos[:5]):
        g = WeightedGraph(
            graph_id=f"hao_{i}",
            topology_id=t["topology_id"],
            family=t["family"],
            n_nodes=16,
            split="test",
            weight_dist="scale_and_heavy_shift",
            edges=t["edges"],
            weights=sample_weights(len(t["edges"]), "scale_and_heavy_shift", seed=8000 + i),
            seed=8000 + i,
            wl_hash=t["wl_hash"],
        )
        opt = solve_exact_maxcut(g).optimal_cut
        e_init = sim.exact_expectation(g, bank_rms["gammas"], bank_rms["betas"], scale_mode="rms")
        res_a = run_policy_task(
            {
                "run_key": f"hao_a_{i}",
                "graph": g.to_dict(),
                "policy": "A_transfer",
                "depth": 2,
                "budget": 1024,
                "replicate": 0,
                "config_hash": "lit",
                "master_seed": 42,
                "scale_mode": "rms",
                "base_angles": bank_rms["angles"],
            },
            sim,
        )
        res_b = run_policy_task(
            {
                "run_key": f"hao_b_{i}",
                "graph": g.to_dict(),
                "policy": "B_retune",
                "depth": 2,
                "budget": 1024,
                "replicate": 0,
                "config_hash": "lit",
                "master_seed": 42,
                "scale_mode": "rms",
                "base_angles": bank_rms["angles"],
                "tune_fraction": 0.25,
                "optimizer": "cobyla",
                "refine_batch_size": 16,
            },
            sim,
        )
        fin_ang = res_b["metadata"]["selected_final_angles"]
        e_tuned = sim.exact_expectation(g, fin_ang[:2], fin_ang[2:], scale_mode="rms")
        hao_rows.append({
            "graph_id": g.graph_id,
            "optimal_cut": opt,
            "expected_ratio_transfer": float(e_init / opt),
            "expected_ratio_cobyla_tuned": float(e_tuned / opt),
            "expected_ratio_gain": float((e_tuned - e_init) / opt),
            "best_cut_gap_A_pct": float((opt - res_a["best_cut"]) / opt * 100.0),
            "best_cut_gap_B_pct": float((opt - res_b["best_cut"]) / opt * 100.0),
        })

    # 3. Communications Physics (2025, s42005-025-02423-4) 16-node 3-regular Hamiltonian cross-check vs Qiskit Statevector
    g16 = WeightedGraph(
        graph_id="comm_phys_16_crosscheck",
        topology_id=test_topos[0]["topology_id"],
        family="connected_3_regular",
        n_nodes=16,
        split="crosscheck",
        weight_dist="source",
        edges=test_topos[0]["edges"],
        weights=sample_weights(len(test_topos[0]["edges"]), "source", seed=9999),
        seed=9999,
        wl_hash=test_topos[0]["wl_hash"],
    )
    p_sim = sim.statevector_probabilities(g16, bank_mean["gammas"], bank_mean["betas"], scale_mode="mean")
    p_qiskit = qiskit_reference_probabilities(g16, bank_mean["gammas"], bank_mean["betas"], scale_mode="mean")
    max_abs_prob_diff = float(np.max(np.abs(p_sim - p_qiskit)))

    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "device": sim.device_str,
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "hao_repo": hao_repo_status,
        "shaydulin_2023_rescaling_reproduction": {
            "n_nodes": 16,
            "depth": 2,
            "n_test_topologies": len(test_topos),
            "results": shaydulin_rows,
        },
        "hao_2025_cobyla_reproduction": {
            "budget": 1024,
            "tune_fraction": 0.25,
            "batch_size": 16,
            "optimizer": "COBYLA",
            "modifications_from_original": (
                "Fixed total shot budget B=1024 (256 tuning shots + 768 final shots); "
                "all tuning shots are eligible for best-cut tracking rather than discarded."
            ),
            "results": hao_rows,
        },
        "comm_physics_2025_16node_hamiltonian_crosscheck": {
            "doi": "10.1038/s42005-025-02423-4",
            "n_nodes": 16,
            "max_abs_probability_diff_vs_qiskit": max_abs_prob_diff,
            "passed_atol_1e_11": bool(max_abs_prob_diff < 1e-11),
        },
    }
    atomic_write_json(ROOT / "reports" / "literature_reproduction.json", report)

    md_lines = [
        "# Literature Baseline Reproduction & Convention Verification",
        "",
        f"- **Device:** `{sim.device_str}` | **Elapsed:** `{report['elapsed_seconds']} s`",
        f"- **Hao et al. (2025) repo clone:** `{hao_repo_status.get('cloned')}` (`{hao_repo_status.get('commit', hao_repo_status.get('reason', ''))}`)",
        "",
        "## 1. Shaydulin et al. (2023) Weight Rescaling (`n=16, p=2`, Exact Expected Approximation Ratio)",
        "",
        "| Weight Distribution | Unscaled (`none`) | Mean-Scaled (`mean`) | Shaydulin RMS (`rms`) |",
        "|---|---|---|---|",
    ]
    for r in shaydulin_rows:
        md_lines.append(
            f"| `{r['weight_dist']}` | {r['mean_approx_ratio_none']:.4f} | {r['mean_approx_ratio_mean']:.4f} | {r['mean_approx_ratio_rms']:.4f} |"
        )
    md_lines.extend([
        "",
        "## 2. Hao et al. (2025) Shot-Limited COBYLA Fine-Tuning (`n=16, p=2, B=1024, scale_and_heavy_shift`)",
        "",
        f"- **Modifications from original protocol:** {report['hao_2025_cobyla_reproduction']['modifications_from_original']}",
        "",
        "| Graph | E[Cut]/Opt (Transfer) | E[Cut]/Opt (COBYLA) | Best-Cut Gap A (%) | Best-Cut Gap B (%) |",
        "|---|---|---|---|---|",
    ])
    for r in hao_rows:
        md_lines.append(
            f"| `{r['graph_id']}` | {r['expected_ratio_transfer']:.4f} | {r['expected_ratio_cobyla_tuned']:.4f} | {r['best_cut_gap_A_pct']:.3f}% | {r['best_cut_gap_B_pct']:.3f}% |"
        )
    md_lines.extend([
        "",
        "## 3. Communications Physics (2025) 16-Node 3-Regular Hamiltonian Cross-Check",
        "",
        f"- Max `|P_torch - P_qiskit|` = `{max_abs_prob_diff:.3e}` (`passed < 1e-11`: `{report['comm_physics_2025_16node_hamiltonian_crosscheck']['passed_atol_1e_11']}`).",
    ])
    atomic_write_text(ROOT / "references" / "LITERATURE_REPRODUCTION.md", "\n".join(md_lines) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
