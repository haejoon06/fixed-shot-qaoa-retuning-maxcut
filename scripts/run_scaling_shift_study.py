"""Resumable dual-GPU runner for the Article 13 extended scaling and weight-shift benchmark."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from analyze_scaling_shift_study import analyze_scaling_shift_study
from qaoa_retune.bank import calibrate_transfer_bank, select_probe_perturbation
from qaoa_retune.executor import execute_tasks_resumable
from qaoa_retune.graphs import WeightedGraph, build_stage_dataset
from qaoa_retune.io_utils import (
    atomic_write_json,
    atomic_write_text,
    cleanup_orphan_temps,
    config_sha256,
    get_environment_info,
    read_json_safe,
)
from qaoa_retune.oracle import compute_or_load_per_graph_oracles
from qaoa_retune.policies import select_locked_validation_config
from qaoa_retune.simulator import QAOASimulator


def _build_or_load_scale_bank(
    train_graphs: list[WeightedGraph],
    depth: int,
    scale_mode: str,
    step_rad: float,
    master_seed: int,
    bank_path: Path,
    device: str,
    resume: bool,
) -> dict[str, Any]:
    spec_hash = config_sha256({
        "scale_mode": scale_mode,
        "depth": depth,
        "step_rad": step_rad,
        "master_seed": master_seed,
        "train_ids": [g.graph_id for g in train_graphs],
    })
    if resume and bank_path.exists():
        existing = read_json_safe(bank_path)
        if isinstance(existing, dict) and existing.get("bank_hash") == spec_hash:
            return existing

    sim = QAOASimulator(device=device)
    t_bank = calibrate_transfer_bank(train_graphs, depth, scale_mode, sim, seed=master_seed + 11)
    pert = select_probe_perturbation(train_graphs, t_bank["angles"], step_rad, scale_mode, sim)
    payload = {
        "bank_hash": spec_hash,
        "scale_mode": scale_mode,
        "transfer_scaled": {**t_bank, "perturbation": pert},
    }
    atomic_write_json(bank_path, payload)
    return payload


def run_scaling_shift_study(
    backend: str = "hybrid",
    cpu_workers: int | None = None,
    resume: bool = True,
    analyze_after: bool = True,
) -> dict[str, Any]:
    stage_name = "scaling_shift_study"
    cfg = json.loads((ROOT / "configs" / f"{stage_name}.json").read_text(encoding="utf-8"))
    state_dir = ROOT / "state"
    reports_dir = ROOT / "reports"
    data_dir = ROOT / "data" / "graphs"
    runs_dir = ROOT / "runs" / stage_name
    state_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    atomic_write_text(state_dir / f"{stage_name}_launcher.pid", f"{os.getpid()}\n")
    print(f"[{stage_name}] Started runner PID={os.getpid()} (backend={backend}, resume={resume})", flush=True)

    cleanup_orphan_temps(runs_dir)
    cleanup_orphan_temps(state_dir)
    failed_marker = state_dir / f"{stage_name}_FAILED"
    if failed_marker.exists():
        failed_marker.unlink()

    env_info = get_environment_info()
    atomic_write_json(reports_dir / "environment.json", env_info)

    cfg_hash = config_sha256(cfg)
    lock_path = state_dir / f"{stage_name}_config.lock.json"
    if lock_path.exists() and resume:
        prev_lock = read_json_safe(lock_path)
        if prev_lock and prev_lock.get("config_hash") != cfg_hash:
            raise RuntimeError("scaling_shift_study config hash mismatch under --resume!")
    atomic_write_json(lock_path, {"stage_name": stage_name, "config_hash": cfg_hash, "config": cfg})

    print(f"[{stage_name}] Building/loading graph dataset & exact optima...", flush=True)
    graphs, optima = build_stage_dataset(stage_name, cfg, data_dir, resume=resume)
    train_graphs = [g for g in graphs if g.split == "train" and g.weight_dist == "source"]
    val_graphs = [g for g in graphs if g.split == "validation" and g.weight_dist == "source"]
    test_graphs = [g for g in graphs if g.split == "test"]
    print(f"[{stage_name}] Graphs ready: train={len(train_graphs)}, val={len(val_graphs)}, test={len(test_graphs)}", flush=True)

    exp = cfg["experiment"]
    depth = int(exp["depths"][0])
    budget = int(exp["budgets"][0])
    reps = int(exp["replicates"])
    master_seed = int(cfg["dataset"]["master_seed"])
    batch_size = int(exp["refine_batch_size"])
    step_rad = float(exp["probe_step_rad"])
    calib_device = "cuda:0" if env_info.get("torch_cuda_available", False) and backend != "cpu" else "cpu"

    banks_by_scale: dict[str, dict[str, Any]] = {}
    locked_by_scale: dict[str, dict[str, Any]] = {}

    for reg in exp["scaling_regimes"]:
        sm = str(reg["scale_mode"])
        print(f"[{stage_name}] Calibrating/loading bank for scale_mode={sm}...", flush=True)
        bank = _build_or_load_scale_bank(
            train_graphs,
            depth,
            sm,
            step_rad,
            master_seed,
            state_dir / f"{stage_name}_bank_{sm}.json",
            calib_device,
            resume,
        )
        banks_by_scale[sm] = bank
        t_entry = bank["transfer_scaled"]

        val_tasks: list[dict[str, Any]] = []
        for g in val_graphs:
            for rep in range(reps):
                val_tasks.append({
                    "run_key": f"val_{sm}_{g.graph_id}_r{rep}_A",
                    "graph": g.to_dict(),
                    "policy": "A_transfer",
                    "init_name": "transfer_scaled",
                    "depth": depth,
                    "budget": budget,
                    "replicate": rep,
                    "config_hash": cfg_hash,
                    "master_seed": master_seed,
                    "scale_mode": sm,
                    "base_angles": t_entry["angles"],
                    "cand_angles": t_entry["perturbation"]["candidate_angles"],
                })
                for tf in exp["validation_tune_fractions"]:
                    for opt in exp["validation_optimizers"]:
                        val_tasks.append({
                            "run_key": f"val_{sm}_{g.graph_id}_r{rep}_B_tf{tf}_{opt}",
                            "graph": g.to_dict(),
                            "policy": "B_retune",
                            "init_name": "transfer_scaled",
                            "tune_fraction": float(tf),
                            "optimizer": str(opt),
                            "refine_batch_size": batch_size,
                            "depth": depth,
                            "budget": budget,
                            "replicate": rep,
                            "config_hash": cfg_hash,
                            "master_seed": master_seed,
                            "scale_mode": sm,
                            "base_angles": t_entry["angles"],
                            "cand_angles": t_entry["perturbation"]["candidate_angles"],
                        })
                for tau in exp["validation_taus"]:
                    val_tasks.append({
                        "run_key": f"val_{sm}_{g.graph_id}_r{rep}_C_tau{tau}",
                        "graph": g.to_dict(),
                        "policy": "C_adaptive",
                        "init_name": "transfer_scaled",
                        "tune_fraction": float(exp["validation_tune_fractions"][0]),
                        "optimizer": str(exp["validation_optimizers"][0]),
                        "refine_batch_size": batch_size,
                        "tau": float(tau),
                        "depth": depth,
                        "budget": budget,
                        "replicate": rep,
                        "config_hash": cfg_hash,
                        "master_seed": master_seed,
                        "scale_mode": sm,
                        "base_angles": t_entry["angles"],
                        "cand_angles": t_entry["perturbation"]["candidate_angles"],
                    })

        print(f"[{stage_name}] Validation sweep scale_mode={sm} ({len(val_tasks)} runs)...", flush=True)
        val_res = execute_tasks_resumable(
            val_tasks,
            checkpoints_dir=runs_dir / f"val_checkpoints_{sm}",
            progress_path=state_dir / f"{stage_name}_val_{sm}_progress.json",
            stage_label=f"{stage_name}:val_{sm}",
            backend=backend,
            cpu_workers=cpu_workers,
            resume=resume,
        )
        locked = select_locked_validation_config(val_res, val_graphs, optima)[f"n{val_graphs[0].n_nodes}_p{depth}_B{budget}"]
        locked_by_scale[sm] = locked
        atomic_write_json(state_dir / f"{stage_name}_locked_val_{sm}.json", locked)

    print(f"[{stage_name}] Computing/loading per-graph exact Oracles ({len(test_graphs)} test graphs)...", flush=True)
    oracles = compute_or_load_per_graph_oracles(
        test_graphs,
        depth=depth,
        base_angles_mean=banks_by_scale["mean"]["transfer_scaled"]["angles"],
        oracle_path=state_dir / f"{stage_name}_oracles.json",
        master_seed=master_seed,
        maxfev=int(exp.get("oracle_maxfev", 50)),
        devices=None if backend != "cpu" else ["cpu"],
        resume=resume,
    )

    test_tasks: list[dict[str, Any]] = []
    for reg in exp["scaling_regimes"]:
        sm = str(reg["scale_mode"])
        allowed_dists = set(reg["weight_dists"])
        pols = list(reg["test_policies"])
        t_entry = banks_by_scale[sm]["transfer_scaled"]
        vcfg = locked_by_scale[sm]
        tf = float(vcfg["best_B_tune_fraction"])
        opt = str(vcfg["best_B_optimizer"])
        tau = float(vcfg["best_C_tau"])
        cv_thr = float(vcfg["best_cv_threshold"])

        for g in test_graphs:
            if g.weight_dist not in allowed_dists:
                continue
            ora_entry = oracles[g.graph_id]
            ora_angles = ora_entry[f"angles_{sm}"]
            for rep in range(reps):
                for pol in pols:
                    test_tasks.append({
                        "run_key": f"ss_{sm}_{g.graph_id}_r{rep}_{pol}",
                        "graph": g.to_dict(),
                        "policy": pol,
                        "init_name": "transfer_scaled",
                        "tune_fraction": tf,
                        "optimizer": opt,
                        "refine_batch_size": batch_size,
                        "tau": tau,
                        "cv_threshold": cv_thr,
                        "depth": depth,
                        "budget": budget,
                        "replicate": rep,
                        "config_hash": cfg_hash,
                        "master_seed": master_seed,
                        "scale_mode": sm,
                        "base_angles": t_entry["angles"],
                        "cand_angles": t_entry["perturbation"]["candidate_angles"],
                        "oracle_angles": ora_angles,
                    })

    print(f"[{stage_name}] Running full scaling & shift test matrix ({len(test_tasks)} runs, backend={backend})...", flush=True)
    test_results = execute_tasks_resumable(
        test_tasks,
        checkpoints_dir=runs_dir / "test_checkpoints",
        progress_path=state_dir / f"{stage_name}_progress.json",
        stage_label=f"{stage_name}:test",
        backend=backend,
        cpu_workers=cpu_workers,
        resume=resume,
    )
    for rec, t in zip(test_results, test_tasks):
        rec["_run_key"] = t["run_key"]
        rec.setdefault("metadata", {})["scale_mode"] = t["scale_mode"]

    summary: dict[str, Any] = {
        "stage_name": stage_name,
        "status": "SUCCESS",
        "total_test_runs": len(test_results),
    }

    if analyze_after:
        print(f"[{stage_name}] Running headroom decomposition, bootstrap, and figures...", flush=True)
        rep = analyze_scaling_shift_study(
            test_results,
            optima,
            oracles,
            ROOT / "artifacts" / "tables" / stage_name,
            ROOT / "artifacts" / "figures" / stage_name,
            reports_dir,
        )
        summary["analysis"] = rep

    atomic_write_text(
        state_dir / f"{stage_name}_SUCCESS",
        json.dumps({"stage_name": stage_name, "completed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "config_hash": cfg_hash}, indent=2),
    )
    print(f"[{stage_name}] DONE -> {stage_name}_SUCCESS written.", flush=True)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Article 13 Extended Scaling & Weight-Shift Benchmark Runner")
    parser.add_argument("--backend", default="hybrid", choices=["hybrid", "gpu", "cpu"])
    parser.add_argument("--cpu-workers", type=int, default=None)
    parser.add_argument("--resume", action="store_true", default=True)
    parser.add_argument("--no-resume", dest="resume", action="store_false")
    parser.add_argument("--analyze-after", action="store_true", default=True)
    args = parser.parse_args()

    try:
        run_scaling_shift_study(
            backend=args.backend,
            cpu_workers=args.cpu_workers,
            resume=args.resume,
            analyze_after=args.analyze_after,
        )
    except Exception as exc:
        state_dir = ROOT / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            state_dir / "scaling_shift_study_FAILED",
            f"FAILED at {time.strftime('%Y-%m-%dT%H:%M:%S%z')}\n{traceback.format_exc()}\n{exc!r}\n",
        )
        raise


if __name__ == "__main__":
    main()
