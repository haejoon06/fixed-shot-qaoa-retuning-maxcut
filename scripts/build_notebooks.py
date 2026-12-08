"""Generate all structured Jupyter notebooks for Article 13."""

from __future__ import annotations

from pathlib import Path
import nbformat as nbf

ROOT = Path(r"D:\Quantum\article13_qaoa_retuning")
NB_DIR = ROOT / "notebooks"
NB_DIR.mkdir(parents=True, exist_ok=True)


def md(text: str):
    return nbf.v4.new_markdown_cell(text.strip())


def code(text: str):
    return nbf.v4.new_code_cell(text.strip())


def new_nb(cells: list) -> nbf.NotebookNode:
    nb = nbf.v4.new_notebook()
    nb["metadata"] = {
        "kernelspec": {
            "display_name": "Python (quantum_env)",
            "language": "python",
            "name": "python3",
        },
        "language_info": {"name": "python", "version": "3.11"},
    }
    nb["cells"] = cells
    return nb


def save_nb(name: str, cells: list) -> Path:
    out = NB_DIR / name
    nbf.write(new_nb(cells), out)
    return out


SETUP_CELL = """
from pathlib import Path
import json
import sys
import numpy as np
import pandas as pd
from IPython.display import Image, Markdown, display

ROOT = Path.cwd()
if not (ROOT / "configs" / "confirmation.json").exists():
    ROOT = Path(r"D:/Quantum/article13_qaoa_retuning")
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

print(f"Project root: {ROOT}")
print(f"Python: {sys.executable}")
"""


def build_nb01() -> Path:
    return save_nb(
        "01_Environment_Hardware_Benchmark.ipynb",
        [
            md(
                """
# 01 — Environment Audit & Dual RTX 3080 Ti + Threadripper CPU Benchmark

This notebook verifies the local workstation hardware (AMD Ryzen Threadripper PRO 5955WX 16-core/32-thread CPU, 128 GB RAM, and 2× NVIDIA GeForce RTX 3080 Ti GPUs) and documents the QAOA simulation throughput benchmark across `cpu`, `cuda:0`, and `cuda:1`.
"""
            ),
            code(SETUP_CELL),
            md("## 1. Load Recorded Hardware & Package Environment"),
            code(
                """
env_path = ROOT / "reports" / "environment.json"
if env_path.exists():
    env = json.loads(env_path.read_text(encoding="utf-8"))
    display(pd.Series({k: v for k, v in env.items() if k != "packages"}, name="value").to_frame())
    display(pd.Series(env.get("packages", {}), name="version").to_frame())
else:
    print("Run `python scripts/benchmark_hardware.py` first to generate reports/environment.json.")
"""
            ),
            md("## 2. CPU vs Dual RTX 3080 Ti Throughput Benchmark"),
            code(
                """
bench_path = ROOT / "reports" / "hardware_benchmark.json"
if bench_path.exists():
    bench = json.loads(bench_path.read_text(encoding="utf-8"))
    df_bench = pd.DataFrame(bench["benchmarks"])
    display(df_bench)
    print("Recommended hybrid allocation:")
    for k, v in bench.get("recommended_hybrid_policy", {}).items():
        print(f"  - {k}: {v}")
else:
    print("Run `python scripts/benchmark_hardware.py` first.")
"""
            ),
            md("## 3. Quick Live Verification of Both GPUs"),
            code(
                """
import torch
print("CUDA available:", torch.cuda.is_available())
print("CUDA device count:", torch.cuda.device_count())
for i in range(torch.cuda.device_count()):
    print(f"  cuda:{i} -> {torch.cuda.get_device_name(i)}")
"""
            ),
        ],
    )


def build_nb02() -> Path:
    return save_nb(
        "02_Pilot_Study_and_Day7_Gate.ipynb",
        [
            md(
                """
# 02 — 7-Day Pilot Study & Day-7 Decision Gate

Inspects the `pilot` stage (12 & 16 nodes, depths 1 & 2, budgets 256 & 1024, 12 topologies per size, 3 replicates), including:
- Exact uniform saturation bounds vs observed optimum hit rates
- Per-graph retuning benefit variance and weight-shift sensitivity
- Actual runtime & capacity extrapolation for the full confirmation matrix
- Day-7 decision criteria (Research Plan Section 7)
"""
            ),
            code(SETUP_CELL),
            code(
                """
stage = "pilot"
prog_path = ROOT / "state" / f"{stage}_progress.json"
succ_path = ROOT / "state" / f"{stage}_SUCCESS"
print("SUCCESS sentinel exists:", succ_path.exists())
if prog_path.exists():
    print(json.dumps(json.loads(prog_path.read_text(encoding="utf-8")), indent=2))
"""
            ),
            md("## Policy Summary & Saturation Check"),
            code(
                """
summary_csv = ROOT / "artifacts" / "tables" / "pilot" / "policy_summary.csv"
if summary_csv.exists():
    df_sum = pd.read_csv(summary_csv)
    display(df_sum)
else:
    print("Pilot results not yet generated. Launch detached via:")
    print("powershell -ExecutionPolicy Bypass -File scripts/launch_unattended.ps1 -Stage pilot")
"""
            ),
            md("## Day-7 Gate Diagnostics (Optimum Saturation, Retune Variance, Timing)"),
            code(
                """
per_run_csv = ROOT / "artifacts" / "tables" / "pilot" / "per_run_results.csv"
if per_run_csv.exists():
    df = pd.read_csv(per_run_csv)
    sat = df.groupby(["n_nodes", "depth", "budget", "weight_dist", "policy"])["hit_opt"].mean().unstack()
    display(sat)
    timing = df.groupby(["n_nodes", "depth", "budget", "policy"])["elapsed_seconds"].agg(["count", "mean", "sum"])
    display(timing)
    # Check >= 90% saturation threshold from Section 7
    ab = df[df["policy"].isin(["A_transfer", "B_retune"])].groupby(["n_nodes", "depth", "budget", "policy"])["hit_opt"].mean()
    print("Regimes where A or B >= 90% optimum hit rate:")
    display(ab[ab >= 0.90])
"""
            ),
        ],
    )


def build_nb03() -> Path:
    return save_nb(
        "03_Validation_and_Protocol_Lock.ipynb",
        [
            md(
                """
# 03 — Source Validation Sweep & Frozen Protocol Lock

Audits the frozen `confirmation` protocol before inspecting any locked test outcome:
- Frozen `config_hash` (`state/confirmation_config.lock.json`)
- Train-calibrated angle banks (`transfer_scaled`, `linear_ramp`) and probe perturbation (`state/confirmation_angle_bank.json`)
- Validation-only policy selection (`state/confirmation_locked_validation.json`)
- Exact offline simulator evaluation accounting
"""
            ),
            code(SETUP_CELL),
            code(
                """
stage = "confirmation"
lock_path = ROOT / "state" / f"{stage}_config.lock.json"
bank_path = ROOT / "state" / f"{stage}_angle_bank.json"
val_path = ROOT / "state" / f"{stage}_locked_validation.json"

if lock_path.exists():
    lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
    print("Locked config_hash:", lock_data["config_hash"])
if bank_path.exists():
    bank_data = json.loads(bank_path.read_text(encoding="utf-8"))
    for k, entry in bank_data.get("entries", {}).items():
        print(f"=== Bank Entry {k} ===")
        print("  transfer angles:", entry["transfer_scaled"]["angles"])
        print("  probe delta:", entry["transfer_scaled"]["perturbation"]["delta"])
        print("  offline graph evals:", entry["transfer_scaled"]["offline_graph_evals"] + entry["transfer_scaled"]["perturbation"]["offline_graph_evals"])
if val_path.exists():
    val_data = json.loads(val_path.read_text(encoding="utf-8"))
    display(pd.DataFrame(val_data["regimes"]).T)
else:
    print("Validation lock not yet created.")
"""
            ),
        ],
    )


def build_nb04() -> Path:
    return save_nb(
        "04_Confirmation_Analysis_and_Figures.ipynb",
        [
            md(
                """
# 04 — Confirmation Test Analysis, Paired Bootstrap, and Publication Figures

Reports the locked `confirmation` test results (20 nodes after Day-7 saturation gate, depth 2, budget 1,024, 60 unseen topologies × 2 weight distributions × 5 replicates):
- Shot conservation and ledger audit
- Primary paired topology-level bootstrap effect $\\Delta g = g_{\\text{best\\_fixed}} - g_C$ (percentage points)
- Amortized offline + online cost across horizons $H \\in \\{1, 10, 100\\}$
- Publication Figures 1–4
"""
            ),
            code(SETUP_CELL),
            code(
                """
stage = "confirmation"
analysis_path = ROOT / "reports" / f"{stage}_analysis.json"
tables_dir = ROOT / "artifacts" / "tables" / stage
figs_dir = ROOT / "artifacts" / "figures" / stage

if analysis_path.exists():
    rep = json.loads(analysis_path.read_text(encoding="utf-8"))
    print("Total test runs:", rep["total_test_runs"])
    print("Shot conservation OK:", rep["shot_conservation_all_quantum_ok"])
    display(pd.read_csv(tables_dir / "policy_summary.csv"))
    display(pd.read_csv(tables_dir / "paired_bootstrap_effects.csv"))
    display(pd.read_csv(tables_dir / "amortized_offline_costs.csv"))
else:
    print("Confirmation analysis not yet complete. Launch detached via:")
    print("powershell -ExecutionPolicy Bypass -File scripts/launch_unattended.ps1 -Stage confirmation")
"""
            ),
            md("## Publication Figures"),
            code(
                """
for fname in [
    "fig1_shot_accounting.png",
    "fig2_paired_gap_effects.png",
    "fig3_heterogeneity_and_trajectories.png",
    "fig4_saturation_and_diagnostics.png",
]:
    fpath = figs_dir / fname
    if fpath.exists():
        display(Markdown(f"### `{fname}`"))
        display(Image(filename=str(fpath)))
"""
            ),
        ],
    )


def build_nb05() -> Path:
    return save_nb(
        "05_Scaling_Shift_Oracle_and_Literature.ipynb",
        [
            md(
                """
# 05 — Scaling Conventions, Heavy-Tail Shifts, Per-Graph Oracle, and Literature Reproduction

This notebook documents the complete extended scaling and weight-shift benchmark (`runs/scaling_shift_study/`):
1. External literature reproduction (`Shaydulin et al. 2023` RMS rescaling, `Hao et al. 2025` shot-limited COBYLA, and `Comm. Phys. 2025` 16-node Hamiltonian cross-check)
2. 3×4 Phase Diagram at 20 qubits ($B = 1,024$, 60 unseen paired topologies): `mean`, `rms`, and `none` scaling across `source`, `target_shift`, `heavy_tail_shift`, and `scale_and_heavy_shift`
3. Per-graph exact QAOA Oracle decomposition (`Landscape Headroom` vs `Finite-Shot Tuning Tax`)
4. Adaptive threshold operating curve (`tau in {0, 1, 2}`), physics-informed `C_adaptive_scale_probe`, and Common-Random-Number `C_feature_selector`
"""
            ),
            code(SETUP_CELL),
            md("## 1. External Literature Reproduction"),
            code(
                """
lit_path = ROOT / "reports" / "literature_reproduction.json"
if lit_path.exists():
    lit = json.loads(lit_path.read_text(encoding="utf-8"))
    print("Hao et al. (2025) repo:", lit["hao_repo"])
    print("Comm. Phys. (2025) Hamiltonian max diff vs Qiskit:", lit["comm_physics_2025_16node_hamiltonian_crosscheck"])
    display(Markdown("### Shaydulin et al. (2023) Weight Rescaling (n=16, p=2)"))
    display(pd.DataFrame(lit["shaydulin_2023_rescaling_reproduction"]["results"]))
    display(Markdown("### Hao et al. (2025) Shot-Limited COBYLA Fine-Tuning (B=1024)"))
    display(pd.DataFrame(lit["hao_2025_cobyla_reproduction"]["results"]))
"""
            ),
            md("## 2. Oracle Headroom Decomposition (`Landscape Headroom` vs `Finite-Shot Tuning Tax`)"),
            code(
                """
ss_tables = ROOT / "artifacts" / "tables" / "scaling_shift_study"
ss_figs = ROOT / "artifacts" / "figures" / "scaling_shift_study"
display(pd.read_csv(ss_tables / "oracle_headroom_decomposition.csv"))
display(pd.read_csv(ss_tables / "policy_summary.csv"))
display(pd.read_csv(ss_tables / "paired_bootstrap_effects.csv"))
"""
            ),
            md("## 3. Publication Figures"),
            code(
                """
for fname in [
    "fig1_phase_diagram_scaling_vs_shift.png",
    "fig2_oracle_headroom_vs_tuning_tax.png",
    "fig3_tau_and_probe_operating_curve.png",
    "fig4_positive_control_and_bootstrap.png",
]:
    fp = ss_figs / fname
    if fp.exists():
        display(Markdown(f"### `{fname}`"))
        display(Image(filename=str(fp)))
"""
            ),
        ],
    )


def build_master_nb() -> Path:
    return save_nb(
        "Article13_Complete_Workflow.ipynb",
        [
            md(
                """
# Article 13 — Complete Reproducible Workflow Overview

**Working title:** *When Is It Worth Retuning QAOA? A Fixed-Shot Benchmark for Weighted MaxCut under Weight Distribution Shift*

This master notebook summarizes the entire reproducible pipeline across `smoke`, `pilot`, `pilot_n20`, `confirmation`, and `sensitivity` stages, including live checkpoint progress inspection so interrupted runs can be audited and resumed safely.
"""
            ),
            code(SETUP_CELL),
            md("## 1. Stage Completion & Checkpoint Status"),
            code(
                """
rows = []
for st in ("smoke", "pilot", "pilot_n20", "confirmation", "sensitivity", "scaling_shift_study"):
    succ = (ROOT / "state" / f"{st}_SUCCESS").exists()
    fail = (ROOT / "state" / f"{st}_FAILED").exists()
    prog_f = ROOT / "state" / f"{st}_progress.json"
    prog = json.loads(prog_f.read_text(encoding="utf-8")) if prog_f.exists() else {}
    rows.append({
        "stage": st,
        "success": succ,
        "failed": fail,
        "status": prog.get("status", "NOT_STARTED"),
        "completed_tasks": prog.get("completed_tasks", 0),
        "total_tasks": prog.get("total_tasks", 0),
        "elapsed_seconds": prog.get("elapsed_seconds", None),
    })
display(pd.DataFrame(rows))
"""
            ),
            md("## 2. Latest Available Analysis Summary (All Stages Including Readout Sensitivity)"),
            code(
                """
for st in ("scaling_shift_study", "confirmation", "pilot_n20", "pilot", "sensitivity", "sensitivity_readout", "smoke"):
    ap = ROOT / "reports" / f"{st}_analysis.json"
    if ap.exists():
        display(Markdown(f"### Stage `{st}` — Policy Summary"))
        display(pd.read_csv(ROOT / "artifacts" / "tables" / st / "policy_summary.csv"))
        display(Markdown(f"### Stage `{st}` — Paired Bootstrap Effects"))
        display(pd.read_csv(ROOT / "artifacts" / "tables" / st / "paired_bootstrap_effects.csv"))
        for fig_name in (
            "fig1_shot_accounting.png",
            "fig2_paired_gap_effects.png",
            "fig3_heterogeneity_and_trajectories.png",
            "fig4_saturation_and_diagnostics.png",
            "fig1_phase_diagram_scaling_vs_shift.png",
            "fig2_oracle_headroom_vs_tuning_tax.png",
            "fig3_tau_and_probe_operating_curve.png",
            "fig4_positive_control_and_bootstrap.png",
        ):
            fp = ROOT / "artifacts" / "figures" / st / fig_name
            if fp.exists():
                display(Image(filename=str(fp)))
"""
            ),
        ],
    )


def main() -> None:
    paths = [
        build_nb01(),
        build_nb02(),
        build_nb03(),
        build_nb04(),
        build_nb05(),
        build_master_nb(),
    ]
    for p in paths:
        print(f"Generated: {p}")


if __name__ == "__main__":
    main()
