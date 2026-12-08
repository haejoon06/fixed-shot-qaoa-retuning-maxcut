"""Ledger auditing, topology-paired bootstrap statistics, cost amortization, and publication figures."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .graphs import ExactOptimum, exact_uniform_hit_prob
from .io_utils import atomic_write_json
from .ledger import first_shot_to_target


def records_to_dataframe(
    records: list[dict[str, Any]],
    optima_map: dict[str, ExactOptimum],
) -> pd.DataFrame:
    """Convert raw checkpoint records + separate exact_optima table into an analysis DataFrame."""
    rows = []
    for r in records:
        gid = r["graph_id"]
        opt = optima_map[gid]
        opt_cut = float(opt.optimal_cut)
        best_cut = float(r["best_cut"])
        gap = (opt_cut - best_cut) / opt_cut if opt_cut > 0 else 0.0
        hit_opt = best_cut >= (opt_cut - 1e-9)
        budget = int(r["budget"])
        cp = r.get("changepoints", [])
        if cp:
            shot_99, censored_99 = first_shot_to_target(cp, 0.99 * opt_cut, budget)
            shot_opt, censored_opt = first_shot_to_target(cp, opt_cut, budget)
        else:
            shot_99, censored_99 = budget, not (best_cut >= 0.99 * opt_cut - 1e-9)
            shot_opt, censored_opt = budget, not hit_opt

        meta = r.get("metadata", {}) or {}
        rows.append(
            {
                "graph_id": gid,
                "topology_id": r["topology_id"],
                "n_nodes": int(r["n_nodes"]),
                "split": r["split"],
                "weight_dist": r["weight_dist"],
                "weight_mean": float(r.get("weight_mean", 0.0)),
                "weight_cv": float(r.get("weight_cv", 0.0)),
                "policy": r["policy"],
                "depth": int(r["depth"]),
                "budget": budget,
                "replicate": int(r["replicate"]),
                "device_used": r.get("device_used", "cpu"),
                "total_shots": int(r["total_shots"]),
                "best_cut": best_cut,
                "optimal_cut": opt_cut,
                "gap": float(gap),
                "gap_pct": float(gap * 100.0),
                "hit_opt": bool(hit_opt),
                "first_shot_99pct": int(shot_99),
                "censored_99pct": bool(censored_99),
                "first_shot_opt": int(shot_opt),
                "censored_opt": bool(censored_opt),
                "uniform_theoretical_hit": exact_uniform_hit_prob(opt.num_optimal_reduced, opt.n_nodes, budget),
                "num_optimal_reduced": opt.num_optimal_reduced,
                "elapsed_seconds": float(r.get("elapsed_seconds", 0.0)),
                "decision_retuned": bool(meta.get("decision_retuned", False)),
                "mean_better_tail_worse": bool(meta.get("mean_better_tail_worse", False)),
                "effective_evals": int(meta.get("effective_evals", 0)),
                "classical_evals": int(meta.get("classical_evals", 0)),
                "init_name": str(meta.get("init_name", "")),
                "tune_fraction": meta.get("tune_fraction", None),
                "tau": meta.get("tau", None),
                "optimizer_used": str(meta.get("optimizer_used", "")),
            }
        )
    return pd.DataFrame(rows)


def paired_topology_bootstrap(
    df: pd.DataFrame,
    baseline_policy: str,
    candidate_policy: str = "C_adaptive",
    n_boot: int = 10000,
    seed: int = 20261206,
) -> dict[str, Any]:
    """Compute topology-clustered paired bootstrap CI for (gap_baseline - gap_candidate) in percentage points."""
    sub_base = df[df["policy"] == baseline_policy].groupby("topology_id")["gap_pct"].mean()
    sub_cand = df[df["policy"] == candidate_policy].groupby("topology_id")["gap_pct"].mean()
    common = sub_base.index.intersection(sub_cand.index)
    if len(common) == 0:
        return {"n_topologies": 0, "mean_diff_pp": None, "ci_low_pp": None, "ci_high_pp": None}

    diffs = (sub_base.loc[common] - sub_cand.loc[common]).to_numpy(dtype=np.float64)
    n_topo = len(diffs)
    obs_mean = float(np.mean(diffs))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n_topo, size=(n_boot, n_topo))
    boot_means = diffs[idx].mean(axis=1)
    ci_low, ci_high = np.percentile(boot_means, [2.5, 97.5])
    return {
        "n_topologies": int(n_topo),
        "baseline_policy": baseline_policy,
        "candidate_policy": candidate_policy,
        "mean_diff_pp": obs_mean,
        "ci_low_pp": float(ci_low),
        "ci_high_pp": float(ci_high),
        "half_width_pp": float(0.5 * (ci_high - ci_low)),
        "std_topology_diff_pp": float(np.std(diffs, ddof=1)) if n_topo > 1 else 0.0,
        "frac_topologies_improved": float(np.mean(diffs > 0.0)),
    }


def _plot_fig1_shot_accounting(df_test: pd.DataFrame, out_dir: Path) -> None:
    """Figure 1: Shot budget structure and decision frequency across source vs target_shift."""
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.3), dpi=300)

    # Panel A: Online shot allocation diagram (B=1024 canonical illustration)
    policies = ["A_transfer", "B_retune", "C_adaptive (reuse)", "C_adaptive (retune)", "D_probe_reuse", "D_probe_retune"]
    probe_shots = [0, 0, 128, 128, 128, 128]
    refine_shots = [0, 256, 0, 128, 0, 128]
    final_shots = [1024, 768, 896, 768, 896, 768]
    y = np.arange(len(policies))

    axes[0].barh(y, probe_shots, color="#E69F00", label="Probe batches (2 x B/16)")
    axes[0].barh(y, refine_shots, left=probe_shots, color="#56B4E9", label="Local refinement")
    left_final = np.array(probe_shots) + np.array(refine_shots)
    axes[0].barh(y, final_shots, left=left_final, color="#009E73", label="Final angle sampling")
    axes[0].set_yticks(y)
    axes[0].set_yticklabels(policies, fontsize=8.5)
    axes[0].invert_yaxis()
    axes[0].set_xlabel("Online Shots (Normalized to B = 1,024)")
    axes[0].set_title("A. When Each Policy Spends Shots")
    axes[0].legend(loc="lower right", fontsize=7.5)

    # Panel B: Observed retune rate by distribution
    c_df = df_test[df_test["policy"] == "C_adaptive"]
    if not c_df.empty:
        rates = c_df.groupby("weight_dist")["decision_retuned"].mean() * 100.0
        bars = axes[1].bar(rates.index.tolist(), rates.values.tolist(), color=["#4C72B0", "#DD8452"], width=0.5)
        for b, v in zip(bars, rates.values):
            axes[1].text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.1f}%", ha="center", fontsize=9)
        axes[1].set_ylim(0, 112)
    axes[1].set_ylabel("Policy C Retune Rate (%)")
    axes[1].set_title("B. Adaptive Retune Trigger Rate by Distribution")

    fig.tight_layout()
    fig.savefig(out_dir / "fig1_shot_accounting.png", bbox_inches="tight")
    fig.savefig(out_dir / "fig1_shot_accounting.pdf", bbox_inches="tight")
    plt.close(fig)


def _plot_fig2_paired_gap_effects(summary_effects: list[dict[str, Any]], out_dir: Path) -> None:
    """Figure 2: Paired topology-level gap differences (baseline - C_adaptive) with 95% bootstrap CI."""
    fig, ax = plt.subplots(figsize=(8.2, 4.4), dpi=300)
    valid = [e for e in summary_effects if e.get("mean_diff_pp") is not None]
    if valid:
        labels = [f"{e['regime']} | {e['weight_dist']}\n(vs {e['baseline_policy']})" for e in valid]
        means = [e["mean_diff_pp"] for e in valid]
        err_low = [e["mean_diff_pp"] - e["ci_low_pp"] for e in valid]
        err_high = [e["ci_high_pp"] - e["mean_diff_pp"] for e in valid]
        y = np.arange(len(valid))
        ax.axvline(0.0, color="black", linestyle="--", linewidth=1.0)
        ax.axvline(1.0, color="#888888", linestyle=":", linewidth=1.0, label="1.0 pp practical threshold")
        ax.errorbar(means, y, xerr=[err_low, err_high], fmt="o", color="#0072B2", ecolor="#0072B2", capsize=4)
        ax.set_yticks(y)
        ax.set_yticklabels(labels, fontsize=8.5)
        ax.invert_yaxis()
        ax.set_xlabel("Paired Gap Reduction: Baseline - Policy C (percentage points, >0 favors C)")
        ax.set_title("Paired Topology-Level Effect Size (95% Bootstrap CI)")
        ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    fig.savefig(out_dir / "fig2_paired_gap_effects.png", bbox_inches="tight")
    fig.savefig(out_dir / "fig2_paired_gap_effects.pdf", bbox_inches="tight")
    plt.close(fig)


def _plot_fig3_heterogeneity_and_trajectories(df_test: pd.DataFrame, out_dir: Path) -> None:
    """Figure 3: Per-graph tuning benefit vs weight CV and mean gap by policy & distribution."""
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.4), dpi=300)

    # Panel A: Mean relative gap (%) across quantum policies by distribution
    q_policies = [p for p in ("A_transfer", "B_retune", "C_adaptive", "D_probe_reuse", "D_probe_retune", "C_feature_selector", "E_uniform") if p in set(df_test["policy"])]
    if q_policies:
        pivot = df_test[df_test["policy"].isin(q_policies)].groupby(["policy", "weight_dist"])["gap_pct"].mean().unstack()
        pivot = pivot.reindex(q_policies)
        pivot.plot(kind="bar", ax=axes[0], color=["#4C72B0", "#DD8452"])
        axes[0].set_ylabel("Mean Relative Gap g (%) [lower is better]")
        axes[0].set_xlabel("")
        axes[0].set_title("A. Solution Quality by Policy and Weight Shift")
        axes[0].tick_params(axis="x", rotation=30, labelsize=8)

    # Panel B: Per-graph retune benefit (A - B gap_pct) vs graph weight CV
    a_df = df_test[df_test["policy"] == "A_transfer"].groupby(["graph_id", "weight_dist", "weight_cv"])["gap_pct"].mean().reset_index()
    b_df = df_test[df_test["policy"] == "B_retune"].groupby(["graph_id", "weight_dist", "weight_cv"])["gap_pct"].mean().reset_index()
    merged = pd.merge(a_df, b_df, on=["graph_id", "weight_dist", "weight_cv"], suffixes=("_A", "_B"))
    if not merged.empty:
        merged["benefit_AB_pp"] = merged["gap_pct_A"] - merged["gap_pct_B"]
        for dist, col in (("source", "#4C72B0"), ("target_shift", "#DD8452")):
            sub = merged[merged["weight_dist"] == dist]
            if not sub.empty:
                axes[1].scatter(sub["weight_cv"], sub["benefit_AB_pp"], alpha=0.75, label=dist, color=col, s=28)
        axes[1].axhline(0.0, color="black", linestyle="--", linewidth=0.9)
        axes[1].set_xlabel("Graph Edge-Weight Coefficient of Variation (CV)")
        axes[1].set_ylabel("Per-Graph Retune Benefit: gap(A) - gap(B) (pp)")
        axes[1].set_title("B. Retune Benefit vs Weight Heterogeneity")
        axes[1].legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(out_dir / "fig3_heterogeneity_and_trajectories.png", bbox_inches="tight")
    fig.savefig(out_dir / "fig3_heterogeneity_and_trajectories.pdf", bbox_inches="tight")
    plt.close(fig)


def _plot_fig4_saturation_and_diagnostics(df_test: pd.DataFrame, out_dir: Path) -> None:
    """Figure 4: Empirical optimum hit rate vs exact uniform saturation bound 1-(1-q)^B."""
    fig, ax = plt.subplots(figsize=(8.6, 4.2), dpi=300)
    pols = [p for p in ("A_transfer", "B_retune", "C_adaptive", "E_uniform") if p in set(df_test["policy"])]
    if pols:
        sub = df_test[df_test["policy"].isin(pols)]
        hit_rates = sub.groupby(["policy", "weight_dist"])["hit_opt"].mean().unstack()
        hit_rates = hit_rates.reindex(pols)
        hit_rates.plot(kind="bar", ax=ax, color=["#4C72B0", "#DD8452"])
        # Overlay exact uniform theoretical hit rate per distribution
        theo = df_test[df_test["policy"] == pols[0]].groupby("weight_dist")["uniform_theoretical_hit"].mean()
        for dist, ls in (("source", "--"), ("target_shift", ":")):
            if dist in theo:
                ax.axhline(float(theo[dist]), linestyle=ls, color="black", linewidth=1.2, label=f"Exact uniform bound ({dist}): {theo[dist]:.3f}")
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("Empirical Optimum Hit Rate")
        ax.set_xlabel("")
        ax.set_title("Optimum Hit Rate vs Exact Uniform Saturation Bound")
        ax.tick_params(axis="x", rotation=15)
        ax.legend(fontsize=8, loc="best")
    fig.tight_layout()
    fig.savefig(out_dir / "fig4_saturation_and_diagnostics.png", bbox_inches="tight")
    fig.savefig(out_dir / "fig4_saturation_and_diagnostics.pdf", bbox_inches="tight")
    plt.close(fig)


def run_stage_analysis(
    stage_name: str,
    test_records: list[dict[str, Any]],
    optima_map: dict[str, ExactOptimum],
    bank_data: dict[str, Any],
    locked_val: dict[str, Any],
    tables_dir: Path,
    figures_dir: Path,
    reports_dir: Path,
) -> dict[str, Any]:
    """Run integrity audit, summary tables, bootstrap CIs, amortized cost table, and figures."""
    tables_dir = Path(tables_dir)
    figures_dir = Path(figures_dir)
    reports_dir = Path(reports_dir)
    tables_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    df = records_to_dataframe(test_records, optima_map)
    df.to_csv(tables_dir / "per_run_results.csv", index=False)

    # Policy summary table by (n_nodes, depth, budget, weight_dist, policy)
    summary_df = (
        df.groupby(["n_nodes", "depth", "budget", "weight_dist", "policy"], as_index=False)
        .agg(
            runs=("gap_pct", "count"),
            mean_gap_pct=("gap_pct", "mean"),
            std_gap_pct=("gap_pct", "std"),
            median_gap_pct=("gap_pct", "median"),
            hit_opt_rate=("hit_opt", "mean"),
            uniform_theo_hit=("uniform_theoretical_hit", "mean"),
            mean_first_shot_99pct=("first_shot_99pct", "mean"),
            censored_99pct_rate=("censored_99pct", "mean"),
            retune_rate=("decision_retuned", "mean"),
            mean_better_tail_worse_rate=("mean_better_tail_worse", "mean"),
            mean_elapsed_sec=("elapsed_seconds", "mean"),
            total_shots_mean=("total_shots", "mean"),
            classical_evals_mean=("classical_evals", "mean"),
        )
    )
    summary_df.to_csv(tables_dir / "policy_summary.csv", index=False)

    # Paired bootstrap analysis per regime & weight_dist
    paired_effects: list[dict[str, Any]] = []
    for rkey, vcfg in sorted(locked_val.items()):
        n = int(vcfg["n_nodes"])
        p = int(vcfg["depth"])
        b = int(vcfg["budget"])
        best_fixed = str(vcfg["best_fixed_policy"])
        sub_reg = df[(df["n_nodes"] == n) & (df["depth"] == p) & (df["budget"] == b)]
        for dist in sorted(sub_reg["weight_dist"].unique()):
            sub_d = sub_reg[sub_reg["weight_dist"] == dist]
            for base_pol in dict.fromkeys(
                [best_fixed, "A_transfer", "B_retune", "D_probe_reuse", "D_probe_retune", "C_feature_selector"]
            ):
                if base_pol in set(sub_d["policy"]) and "C_adaptive" in set(sub_d["policy"]):
                    eff = paired_topology_bootstrap(sub_d, base_pol, "C_adaptive")
                    eff["regime"] = rkey
                    eff["weight_dist"] = dist
                    eff["is_primary_fixed_comparison"] = (base_pol == best_fixed and dist == "target_shift")
                    paired_effects.append(eff)

    pd.DataFrame(paired_effects).to_csv(tables_dir / "paired_bootstrap_effects.csv", index=False)

    # Amortized cost table at horizons H in {1, 10, 100} (Section 5.5)
    offline_rows = []
    for entry_key, entry in bank_data.get("entries", {}).items():
        t_evals = entry["transfer_scaled"]["offline_graph_evals"]
        p_evals = entry["transfer_scaled"]["perturbation"]["offline_graph_evals"]
        t_wall = entry["transfer_scaled"]["offline_wall_seconds"] + entry["transfer_scaled"]["perturbation"]["offline_wall_seconds"]
        for horizon in (1, 10, 100):
            offline_rows.append(
                {
                    "entry": entry_key,
                    "horizon_H": horizon,
                    "offline_graph_evals_total": t_evals + p_evals,
                    "amortized_offline_evals_per_graph": (t_evals + p_evals) / horizon,
                    "offline_wall_seconds_total": t_wall,
                    "amortized_offline_seconds_per_graph": t_wall / horizon,
                }
            )
    pd.DataFrame(offline_rows).to_csv(tables_dir / "amortized_offline_costs.csv", index=False)

    # Generate Figures 1-4
    _plot_fig1_shot_accounting(df, figures_dir)
    primary_plot_effects = [
        e for e in paired_effects if e["baseline_policy"] in ("A_transfer", "B_retune", "D_probe_reuse")
    ]
    _plot_fig2_paired_gap_effects(primary_plot_effects[:12], figures_dir)
    _plot_fig3_heterogeneity_and_trajectories(df, figures_dir)
    _plot_fig4_saturation_and_diagnostics(df, figures_dir)

    report = {
        "stage_name": stage_name,
        "total_test_runs": int(len(df)),
        "shot_conservation_all_quantum_ok": bool(
            (df[~df["policy"].str.startswith("E_local_search")]["total_shots"] == df[~df["policy"].str.startswith("E_local_search")]["budget"]).all()
        ),
        "locked_validation_summary": locked_val,
        "paired_effects": paired_effects,
        "tables_dir": str(tables_dir),
        "figures_dir": str(figures_dir),
    }
    atomic_write_json(reports_dir / f"{stage_name}_analysis.json", report)
    return report
