"""Resumable, crash-safe experiment runner for Article 13 (QAOA Retuning Benchmark)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from qaoa_retune.analysis import run_stage_analysis
from qaoa_retune.bank import build_or_load_bank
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
from qaoa_retune.policies import select_locked_validation_config


def _budgets_for_size(cfg: dict[str, Any], n_nodes: int) -> list[int]:
    exp = cfg["experiment"]
    if "budgets_by_size" in exp:
        return [int(b) for b in exp["budgets_by_size"][str(n_nodes)]]
    return [int(b) for b in exp["budgets"]]


def _build_validation_tasks(
    cfg: dict[str, Any],
    val_graphs: list[WeightedGraph],
    bank_data: dict[str, Any],
    cfg_hash: str,
) -> list[dict[str, Any]]:
    exp = cfg["experiment"]
    master_seed = int(cfg["dataset"]["master_seed"])
    reps = int(exp["replicates"])
    scale_mode = str(exp.get("scale_mode", "mean"))
    batch_size = int(exp.get("refine_batch_size", 16))
    compare_ramp = bool(exp.get("compare_linear_ramp", False))
    inits = ["transfer_scaled", "linear_ramp"] if compare_ramp else ["transfer_scaled"]

    tasks: list[dict[str, Any]] = []
    for g in val_graphs:
        budgets = _budgets_for_size(cfg, g.n_nodes)
        for p in exp["depths"]:
            p = int(p)
            entry = bank_data["entries"][f"n{g.n_nodes}_p{p}"]
            for b in budgets:
                for rep in range(reps):
                    # Policy A across candidate initializations
                    for init_name in inits:
                        init_entry = entry[init_name]
                        tasks.append(
                            {
                                "run_key": f"val_{g.graph_id}_p{p}_B{b}_r{rep}_A_{init_name}",
                                "graph": g.to_dict(),
                                "policy": "A_transfer",
                                "init_name": init_name,
                                "depth": p,
                                "budget": b,
                                "replicate": rep,
                                "config_hash": cfg_hash,
                                "master_seed": master_seed,
                                "scale_mode": scale_mode,
                                "base_angles": init_entry["angles"],
                                "cand_angles": init_entry["perturbation"]["candidate_angles"],
                            }
                        )
                        # Policy B across tune_fractions and optimizers
                        for tf in exp["validation_tune_fractions"]:
                            for opt in exp["validation_optimizers"]:
                                tasks.append(
                                    {
                                        "run_key": f"val_{g.graph_id}_p{p}_B{b}_r{rep}_B_{init_name}_tf{tf}_{opt}",
                                        "graph": g.to_dict(),
                                        "policy": "B_retune",
                                        "init_name": init_name,
                                        "tune_fraction": float(tf),
                                        "optimizer": str(opt),
                                        "refine_batch_size": batch_size,
                                        "depth": p,
                                        "budget": b,
                                        "replicate": rep,
                                        "config_hash": cfg_hash,
                                        "master_seed": master_seed,
                                        "scale_mode": scale_mode,
                                        "base_angles": init_entry["angles"],
                                        "cand_angles": init_entry["perturbation"]["candidate_angles"],
                                    }
                                )
                        # Policy C across tau values matched to each candidate initialization
                        for tau in exp["validation_taus"]:
                            tasks.append(
                                {
                                    "run_key": f"val_{g.graph_id}_p{p}_B{b}_r{rep}_C_{init_name}_tau{tau}",
                                    "graph": g.to_dict(),
                                    "policy": "C_adaptive",
                                    "init_name": init_name,
                                    "tune_fraction": float(exp["validation_tune_fractions"][0]),
                                    "optimizer": str(exp["validation_optimizers"][0]),
                                    "refine_batch_size": batch_size,
                                    "tau": float(tau),
                                    "depth": p,
                                    "budget": b,
                                    "replicate": rep,
                                    "config_hash": cfg_hash,
                                    "master_seed": master_seed,
                                    "scale_mode": scale_mode,
                                    "base_angles": init_entry["angles"],
                                    "cand_angles": init_entry["perturbation"]["candidate_angles"],
                                }
                            )
    return tasks


def _build_test_tasks(
    cfg: dict[str, Any],
    test_graphs: list[WeightedGraph],
    bank_data: dict[str, Any],
    locked_val: dict[str, Any],
    cfg_hash: str,
    readout_error_override: float | None = None,
    key_prefix: str = "test",
) -> list[dict[str, Any]]:
    exp = cfg["experiment"]
    master_seed = int(cfg["dataset"]["master_seed"])
    reps = int(exp["replicates"])
    scale_mode = str(exp.get("scale_mode", "mean"))
    batch_size = int(exp.get("refine_batch_size", 16))
    ro_err = float(exp.get("readout_error", 0.0)) if readout_error_override is None else float(readout_error_override)
    policies = list(exp["test_policies"])

    tasks: list[dict[str, Any]] = []
    for g in test_graphs:
        budgets = _budgets_for_size(cfg, g.n_nodes)
        for p in exp["depths"]:
            p = int(p)
            entry = bank_data["entries"][f"n{g.n_nodes}_p{p}"]
            for b in budgets:
                rkey = f"n{g.n_nodes}_p{p}_B{b}"
                vcfg = locked_val[rkey]
                init_name = str(vcfg["best_init"])
                init_entry = entry[init_name]
                tf = float(vcfg["best_B_tune_fraction"])
                opt = str(vcfg["best_B_optimizer"])
                tau = float(vcfg["best_C_tau"])
                cv_thr = float(vcfg["best_cv_threshold"])

                for rep in range(reps):
                    for pol in policies:
                        t: dict[str, Any] = {
                            "run_key": f"{key_prefix}_{g.graph_id}_p{p}_B{b}_r{rep}_{pol}",
                            "graph": g.to_dict(),
                            "policy": pol,
                            "init_name": init_name,
                            "tune_fraction": tf,
                            "optimizer": opt,
                            "refine_batch_size": batch_size,
                            "tau": tau,
                            "cv_threshold": cv_thr,
                            "depth": p,
                            "budget": b,
                            "replicate": rep,
                            "config_hash": cfg_hash,
                            "master_seed": master_seed,
                            "scale_mode": scale_mode,
                            "readout_error": ro_err,
                            "base_angles": init_entry["angles"],
                            "cand_angles": init_entry["perturbation"]["candidate_angles"],
                        }
                        if pol == "E_local_search_1x":
                            t["classical_eval_cap"] = b
                        elif pol == "E_local_search_4x":
                            t["classical_eval_cap"] = 4 * b
                        tasks.append(t)
    return tasks


def run_stage(
    stage_name: str,
    backend: str = "hybrid",
    cpu_workers: int | None = None,
    resume: bool = True,
    analyze_after: bool = True,
    include_n20: bool = False,
) -> dict[str, Any]:
    cfg_path = ROOT / "configs" / f"{stage_name}.json"
    if not cfg_path.exists():
        raise FileNotFoundError(f"Missing stage config: {cfg_path}")

    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    if include_n20 and "optional_n20_size" in cfg["dataset"]:
        n20 = int(cfg["dataset"]["optional_n20_size"])
        if n20 not in cfg["dataset"]["sizes"]:
            cfg["dataset"]["sizes"].append(n20)

    state_dir = ROOT / "state"
    reports_dir = ROOT / "reports"
    data_dir = ROOT / "data" / "graphs"
    runs_dir = ROOT / "runs" / stage_name
    state_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    atomic_write_text(state_dir / f"{stage_name}_launcher.pid", f"{os.getpid()}\n")
    print(f"[{stage_name}] Started stage runner PID={os.getpid()} (backend={backend}, resume={resume})", flush=True)

    cleanup_orphan_temps(ROOT / "runs")
    cleanup_orphan_temps(state_dir)

    # Clear prior FAILED marker on new/resumed attempt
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
            raise RuntimeError(
                f"Config hash mismatch for stage '{stage_name}' with --resume! "
                f"Locked={prev_lock.get('config_hash')}, Current={cfg_hash}"
            )
    atomic_write_json(lock_path, {"stage_name": stage_name, "config_hash": cfg_hash, "config": cfg})

    # Choose calibration device: cuda:0 if available and size>=16 else cpu
    has_cuda = bool(env_info.get("torch_cuda_available", False))
    calib_device = "cuda:0" if (has_cuda and max(cfg["dataset"]["sizes"]) >= 16 and backend != "cpu") else "cpu"

    print(f"[{stage_name}] Building/loading graph dataset & exact optima...", flush=True)
    graphs, optima = build_stage_dataset(stage_name, cfg, data_dir, resume=resume)
    train_graphs = [g for g in graphs if g.split == "train" and g.weight_dist == "source"]
    val_graphs = [g for g in graphs if g.split == "validation" and g.weight_dist == "source"]
    test_graphs = [g for g in graphs if g.split == "test"]
    print(f"[{stage_name}] Graphs ready: train={len(train_graphs)}, val={len(val_graphs)}, test={len(test_graphs)}", flush=True)

    print(f"[{stage_name}] Calibrating/loading angle bank on train source graphs (device={calib_device})...", flush=True)
    bank_path = state_dir / f"{stage_name}_angle_bank.json"
    bank_data = build_or_load_bank(stage_name, cfg, train_graphs, bank_path, device=calib_device, resume=resume)

    # Validation sweep (source only)
    val_tasks = _build_validation_tasks(cfg, val_graphs, bank_data, cfg_hash)
    print(f"[{stage_name}] Running validation sweep ({len(val_tasks)} runs, backend={backend})...", flush=True)
    val_results = execute_tasks_resumable(
        val_tasks,
        checkpoints_dir=runs_dir / "val_checkpoints",
        progress_path=state_dir / f"{stage_name}_val_progress.json",
        stage_label=f"{stage_name}:validation",
        backend=backend,
        cpu_workers=cpu_workers,
        resume=resume,
    )

    locked_val_path = state_dir / f"{stage_name}_locked_validation.json"
    locked_val = select_locked_validation_config(val_results, val_graphs, optima)
    atomic_write_json(locked_val_path, {"config_hash": cfg_hash, "regimes": locked_val})
    print(f"[{stage_name}] Locked validation selections saved to {locked_val_path}")

    # Test evaluation
    test_tasks = _build_test_tasks(cfg, test_graphs, bank_data, locked_val, cfg_hash)
    print(f"[{stage_name}] Running test evaluation ({len(test_tasks)} runs, backend={backend})...")
    test_results = execute_tasks_resumable(
        test_tasks,
        checkpoints_dir=runs_dir / "test_checkpoints",
        progress_path=state_dir / f"{stage_name}_progress.json",
        stage_label=f"{stage_name}:test",
        backend=backend,
        cpu_workers=cpu_workers,
        resume=resume,
    )

    # Optional separate readout-error sensitivity subset (kept isolated from ideal test results)
    ro_err = float(cfg["experiment"].get("readout_sensitivity_error", 0.0))
    if ro_err > 0.0:
        ro_tasks = _build_test_tasks(
            cfg,
            test_graphs,
            bank_data,
            locked_val,
            cfg_hash,
            readout_error_override=ro_err,
            key_prefix="readout",
        )
        print(f"[{stage_name}] Running separate readout-error={ro_err} sensitivity ({len(ro_tasks)} runs)...")
        ro_results = execute_tasks_resumable(
            ro_tasks,
            checkpoints_dir=runs_dir / "readout_checkpoints",
            progress_path=state_dir / f"{stage_name}_readout_progress.json",
            stage_label=f"{stage_name}:readout_sensitivity",
            backend=backend,
            cpu_workers=cpu_workers,
            resume=resume,
        )
        if analyze_after:
            run_stage_analysis(
                f"{stage_name}_readout",
                ro_results,
                optima,
                bank_data,
                locked_val,
                ROOT / "artifacts" / "tables" / f"{stage_name}_readout",
                ROOT / "artifacts" / "figures" / f"{stage_name}_readout",
                reports_dir,
            )

    summary: dict[str, Any] = {
        "stage_name": stage_name,
        "status": "SUCCESS",
        "config_hash": cfg_hash,
        "val_runs": len(val_results),
        "test_runs": len(test_results),
    }

    if analyze_after:
        print(f"[{stage_name}] Running integrity audit, paired bootstrap, and figure generation...")
        analysis_report = run_stage_analysis(
            stage_name,
            test_results,
            optima,
            bank_data,
            locked_val,
            ROOT / "artifacts" / "tables" / stage_name,
            ROOT / "artifacts" / "figures" / stage_name,
            reports_dir,
        )
        summary["analysis"] = analysis_report

    atomic_write_text(
        state_dir / f"{stage_name}_SUCCESS",
        json.dumps({"stage_name": stage_name, "completed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "config_hash": cfg_hash}, indent=2),
    )
    print(f"[{stage_name}] DONE -> SUCCESS sentinel written.")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Article 13 Resumable QAOA Retuning Benchmark Runner")
    parser.add_argument("--stage", required=True, choices=["smoke", "pilot", "pilot_n20", "confirmation", "sensitivity"])
    parser.add_argument("--backend", default="hybrid", choices=["hybrid", "gpu", "cpu"])
    parser.add_argument("--cpu-workers", type=int, default=None)
    parser.add_argument("--resume", action="store_true", default=True)
    parser.add_argument("--no-resume", dest="resume", action="store_false")
    parser.add_argument("--analyze-after", action="store_true", default=True)
    parser.add_argument("--no-analyze", dest="analyze_after", action="store_false")
    parser.add_argument("--include-n20", action="store_true", default=False)
    args = parser.parse_args()

    try:
        run_stage(
            stage_name=args.stage,
            backend=args.backend,
            cpu_workers=args.cpu_workers,
            resume=args.resume,
            analyze_after=args.analyze_after,
            include_n20=args.include_n20,
        )
    except Exception as exc:
        state_dir = ROOT / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            state_dir / f"{args.stage}_FAILED",
            f"FAILED at {time.strftime('%Y-%m-%dT%H:%M:%S%z')}\n{traceback.format_exc()}\n{exc!r}\n",
        )
        raise


if __name__ == "__main__":
    main()
