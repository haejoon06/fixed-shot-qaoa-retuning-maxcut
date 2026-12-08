"""Analysis, Oracle headroom decomposition, and publication figures for scaling_shift_study."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from qaoa_retune.analysis import paired_topology_bootstrap, records_to_dataframe
from qaoa_retune.graphs import ExactOptimum
from qaoa_retune.io_utils import atomic_write_json, read_json_safe


def _extract_scale_mode(rec: dict[str, Any]) -> str:
    meta = rec.get("metadata", {}) or {}
    if "scale_mode" in meta:
        return str(meta["scale_mode"])
    rk = str(rec.get("_run_key", ""))
    for sm in ("mean", "rms", "none"):
        if rk.startswith(f"ss_{sm}_"):
            return sm
    return "mean"


def _plot_fig1_phase_diagram(summary_df: pd.DataFrame, out_dir: Path) -> None:
    """Figure 1: Mean gap (%) across 3 scaling regimes x 4 weight distributions."""
    scales = [s for s in ("mean", "rms", "none") if s in set(summary_df["scale_mode"])]
    fig, axes = plt.subplots(1, len(scales), figsize=(4.8 * len(scales), 4.4), dpi=300, sharey=False)
    if len(scales) == 1:
        axes = [axes]

    pol_order = ["A_transfer", "B_retune", "C_adaptive", "C_adaptive_tau0", "C_adaptive_scale_probe", "C_feature_selector", "O_oracle_retune"]
    dist_order = ["source", "target_shift", "heavy_tail_shift", "scale_and_heavy_shift"]

    for ax, sm in zip(axes, scales):
        sub = summary_df[(summary_df["scale_mode"] == sm) & (summary_df["policy"].isin(pol_order))]
        piv = sub.pivot(index="weight_dist", columns="policy", values="mean_gap_pct")
        piv = piv.reindex([d for d in dist_order if d in piv.index])
        cols = [c for c in pol_order if c in piv.columns]
        piv[cols].plot(kind="bar", ax=ax, width=0.82)
        ax.set_title(f"Scaling: `{sm}`")
        ax.set_ylabel("Mean Relative Gap g (%) [lower is better]")
        ax.set_xlabel("")
        ax.tick_params(axis="x", rotation=20, labelsize=8)
        ax.legend(fontsize=6.8, loc="upper left")

    fig.suptitle("When Is Retuning Worth It? Scaling Convention x Weight Distribution Shift (20 Qubits, B=1,024)", fontsize=11)
    fig.tight_layout()
    fig.savefig(out_dir / "fig1_phase_diagram_scaling_vs_shift.png", bbox_inches="tight")
    fig.savefig(out_dir / "fig1_phase_diagram_scaling_vs_shift.pdf", bbox_inches="tight")
    plt.close(fig)


def _plot_fig2_oracle_headroom(decomp_df: pd.DataFrame, out_dir: Path) -> None:
    """Figure 2: Landscape Headroom (A - Oracle) vs Finite-Shot Tuning Tax (B - Oracle)."""
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.4), dpi=300)

    sub_mr = decomp_df[decomp_df["scale_mode"].isin(["mean", "rms"])].copy()
    sub_mr["label"] = sub_mr["scale_mode"] + "\n" + sub_mr["weight_dist"]
    x = np.arange(len(sub_mr))
    w = 0.28
    axes[0].bar(x - w, sub_mr["gap_A_pct"], width=w, label="A_transfer gap (%)", color="#4C72B0")
    axes[0].bar(x, sub_mr["gap_B_pct"], width=w, label="B_retune gap (%)", color="#DD8452")
    axes[0].bar(x + w, sub_mr["gap_Oracle_pct"], width=w, label="O_oracle_retune gap (%)", color="#009E73")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(sub_mr["label"], rotation=30, ha="right", fontsize=7.5)
    axes[0].set_ylabel("Mean Relative Gap g (%)")
    axes[0].set_title("A. Transfer vs Finite-Shot Retune vs Exact Oracle")
    axes[0].legend(fontsize=7.5)

    axes[1].axhline(0.0, color="black", linestyle="--", linewidth=0.9)
    axes[1].bar(x - 0.18, sub_mr["landscape_headroom_pp"], width=0.35, label="Landscape Headroom: gap(A) - gap(Oracle)", color="#56B4E9")
    axes[1].bar(x + 0.18, sub_mr["finite_shot_tuning_tax_pp"], width=0.35, label="Finite-Shot Tax: gap(B) - gap(Oracle)", color="#CC79A7")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(sub_mr["label"], rotation=30, ha="right", fontsize=7.5)
    axes[1].set_ylabel("Gap Difference (percentage points)")
    axes[1].set_title("B. Why Retuning Fails or Succeeds: Headroom vs Shot Tax")
    axes[1].legend(fontsize=7.5)

    fig.tight_layout()
    fig.savefig(out_dir / "fig2_oracle_headroom_vs_tuning_tax.png", bbox_inches="tight")
    fig.savefig(out_dir / "fig2_oracle_headroom_vs_tuning_tax.pdf", bbox_inches="tight")
    plt.close(fig)


def _plot_fig3_tau_and_probe(summary_df: pd.DataFrame, out_dir: Path) -> None:
    """Figure 3: Operating curve across probe thresholds tau in {0, 1, 2} and physics-informed scale probe."""
    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.3), dpi=300)

    sub = summary_df[summary_df["scale_mode"] == "mean"]
    pols = ["C_adaptive_tau0", "C_adaptive_tau1", "C_adaptive", "C_adaptive_scale_probe", "C_feature_selector", "A_transfer", "B_retune"]
    pols = [p for p in pols if p in set(sub["policy"])]
    piv_gap = sub[sub["policy"].isin(pols)].pivot(index="weight_dist", columns="policy", values="mean_gap_pct")[pols]
    piv_ret = sub[sub["policy"].isin(pols)].pivot(index="weight_dist", columns="policy", values="retune_rate")[pols] * 100.0

    piv_gap.plot(kind="bar", ax=axes[0])
    axes[0].set_ylabel("Mean Relative Gap g (%)")
    axes[0].set_xlabel("")
    axes[0].set_title("A. Adaptive Probe Threshold & Scale-Probe Comparison (`mean` scaling)")
    axes[0].tick_params(axis="x", rotation=20, labelsize=8)
    axes[0].legend(fontsize=7)

    piv_ret.plot(kind="bar", ax=axes[1])
    axes[1].set_ylabel("Retune Trigger Rate (%)")
    axes[1].set_xlabel("")
    axes[1].set_title("B. Retune Trigger Rate Across Distributions (`mean` scaling)")
    axes[1].tick_params(axis="x", rotation=20, labelsize=8)
    axes[1].legend(fontsize=7)

    fig.tight_layout()
    fig.savefig(out_dir / "fig3_tau_and_probe_operating_curve.png", bbox_inches="tight")
    fig.savefig(out_dir / "fig3_tau_and_probe_operating_curve.pdf", bbox_inches="tight")
    plt.close(fig)


def _plot_fig4_positive_control(boot_df: pd.DataFrame, out_dir: Path) -> None:
    """Figure 4: Paired topology-level bootstrap CIs across positive control (unscaled) & scaled regimes."""
    fig, ax = plt.subplots(figsize=(9.5, 5.4), dpi=300)
    sub = boot_df[boot_df["comparison_label"].isin([
        "A_transfer - B_retune",
        "A_transfer - C_adaptive_tau0",
        "A_transfer - C_adaptive_scale_probe",
        "B_retune - C_adaptive",
        "B_retune - C_feature_selector",
    ])].copy()
    sub = sub.dropna(subset=["mean_diff_pp"])
    if not sub.empty:
        sub = sub[sub["weight_dist"].isin(["target_shift", "heavy_tail_shift", "scale_and_heavy_shift"])]
        sub["label"] = sub["scale_mode"] + " | " + sub["weight_dist"] + " | " + sub["comparison_label"]
        y = np.arange(len(sub))
        means = sub["mean_diff_pp"].to_numpy()
        el = means - sub["ci_low_pp"].to_numpy()
        eh = sub["ci_high_pp"].to_numpy() - means
        ax.axvline(0.0, color="black", linestyle="--", linewidth=1.0)
        ax.axvline(1.0, color="#888888", linestyle=":", linewidth=1.0, label="1.0 pp practical threshold")
        ax.errorbar(means, y, xerr=[el, eh], fmt="o", markersize=4, color="#0072B2", ecolor="#0072B2", capsize=3)
        ax.set_yticks(y)
        ax.set_yticklabels(sub["label"], fontsize=7.0)
        ax.invert_yaxis()
        ax.set_xlabel("Paired Gap Difference (percentage points, 95% Bootstrap CI over 60 Topologies)")
        ax.set_title("Positive Control (`none`) vs Scaled Regimes (`mean`, `rms`): Paired Effects")
        ax.legend(fontsize=8)

    fig.tight_layout()
    fig.savefig(out_dir / "fig4_positive_control_and_bootstrap.png", bbox_inches="tight")
    fig.savefig(out_dir / "fig4_positive_control_and_bootstrap.pdf", bbox_inches="tight")
    plt.close(fig)


def analyze_scaling_shift_study(
    records: list[dict[str, Any]],
    optima_map: dict[str, ExactOptimum],
    oracles: dict[str, dict[str, Any]],
    tables_dir: Path,
    figures_dir: Path,
    reports_dir: Path,
) -> dict[str, Any]:
    tables_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    df = records_to_dataframe(records, optima_map)
    scale_modes = [_extract_scale_mode(r) for r in records]
    df["scale_mode"] = scale_modes
    df.to_csv(tables_dir / "per_run_results.csv", index=False)

    summary_df = (
        df.groupby(["scale_mode", "n_nodes", "depth", "budget", "weight_dist", "policy"], as_index=False)
        .agg(
            runs=("gap_pct", "count"),
            mean_gap_pct=("gap_pct", "mean"),
            std_gap_pct=("gap_pct", "std"),
            hit_opt_rate=("hit_opt", "mean"),
            uniform_theo_hit=("uniform_theoretical_hit", "mean"),
            mean_first_shot_99pct=("first_shot_99pct", "mean"),
            retune_rate=("decision_retuned", "mean"),
            mean_better_tail_worse_rate=("mean_better_tail_worse", "mean"),
            mean_elapsed_sec=("elapsed_seconds", "mean"),
            total_shots_mean=("total_shots", "mean"),
        )
    )
    summary_df.to_csv(tables_dir / "policy_summary.csv", index=False)

    decomp_rows = []
    for (sm, dist), grp in df.groupby(["scale_mode", "weight_dist"]):
        pol_means = grp.groupby("policy")["gap_pct"].mean()
        pol_hits = grp.groupby("policy")["hit_opt"].mean()
        gap_a = float(pol_means.get("A_transfer", np.nan))
        gap_b = float(pol_means.get("B_retune", np.nan))
        gap_o = float(pol_means.get("O_oracle_retune", np.nan))
        ora_vals = [v for v in oracles.values() if v["weight_dist"] == dist]
        mean_exp_gain = float(np.mean([v["expected_cut_gain"] for v in ora_vals])) if ora_vals else np.nan
        decomp_rows.append({
            "scale_mode": sm,
            "weight_dist": dist,
            "gap_A_pct": gap_a,
            "gap_B_pct": gap_b,
            "gap_Oracle_pct": gap_o,
            "hit_A": float(pol_hits.get("A_transfer", np.nan)),
            "hit_B": float(pol_hits.get("B_retune", np.nan)),
            "hit_Oracle": float(pol_hits.get("O_oracle_retune", np.nan)),
            "landscape_headroom_pp": gap_a - gap_o,
            "finite_shot_tuning_tax_pp": gap_b - gap_o,
            "net_retune_gain_pp": gap_a - gap_b,
            "oracle_exact_expected_cut_gain": mean_exp_gain,
        })
    decomp_df = pd.DataFrame(decomp_rows)
    decomp_df.to_csv(tables_dir / "oracle_headroom_decomposition.csv", index=False)

    pairs_to_test = [
        ("A_transfer", "B_retune"),
        ("A_transfer", "C_adaptive"),
        ("A_transfer", "C_adaptive_tau0"),
        ("A_transfer", "C_adaptive_scale_probe"),
        ("A_transfer", "O_oracle_retune"),
        ("B_retune", "C_adaptive"),
        ("B_retune", "C_adaptive_tau0"),
        ("B_retune", "C_feature_selector"),
        ("B_retune", "O_oracle_retune"),
        ("D_probe_reuse", "C_adaptive"),
    ]
    boot_rows = []
    for (sm, dist), grp in df.groupby(["scale_mode", "weight_dist"]):
        avail = set(grp["policy"])
        for base_p, cand_p in pairs_to_test:
            if base_p in avail and cand_p in avail:
                eff = paired_topology_bootstrap(grp, base_p, cand_p)
                eff["scale_mode"] = sm
                eff["weight_dist"] = dist
                eff["comparison_label"] = f"{base_p} - {cand_p}"
                boot_rows.append(eff)
    boot_df = pd.DataFrame(boot_rows)
    boot_df.to_csv(tables_dir / "paired_bootstrap_effects.csv", index=False)

    _plot_fig1_phase_diagram(summary_df, figures_dir)
    _plot_fig2_oracle_headroom(decomp_df, figures_dir)
    _plot_fig3_tau_and_probe(summary_df, figures_dir)
    _plot_fig4_positive_control(boot_df, figures_dir)

    report = {
        "stage_name": "scaling_shift_study",
        "total_test_runs": int(len(df)),
        "shot_conservation_all_ok": bool((df["total_shots"] == df["budget"]).all()),
        "oracle_headroom_decomposition": decomp_rows,
        "tables_dir": str(tables_dir),
        "figures_dir": str(figures_dir),
    }
    atomic_write_json(reports_dir / "scaling_shift_study_analysis.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze extended scaling and weight-shift benchmark stage.")
    parser.add_argument("--stage", default="scaling_shift_study")
    args = parser.parse_args()

    optima_raw = json.loads((ROOT / "data" / "graphs" / f"{args.stage}_exact_optima.json").read_text(encoding="utf-8"))
    optima = {k: ExactOptimum.from_dict(v) for k, v in optima_raw["optima"].items()}
    oracles = json.loads((ROOT / "state" / f"{args.stage}_oracles.json").read_text(encoding="utf-8"))["oracles"]

    ckpt_dir = ROOT / "runs" / args.stage / "test_checkpoints"
    records = []
    for p in sorted(ckpt_dir.glob("*.json")):
        d = read_json_safe(p)
        if isinstance(d, dict) and d.get("status") == "OK":
            d["_run_key"] = p.stem
            records.append(d)

    rep = analyze_scaling_shift_study(
        records,
        optima,
        oracles,
        ROOT / "artifacts" / "tables" / args.stage,
        ROOT / "artifacts" / "figures" / args.stage,
        ROOT / "reports",
    )
    print(json.dumps({"total_test_runs": rep["total_test_runs"], "shot_conservation_all_ok": rep["shot_conservation_all_ok"]}, indent=2))


if __name__ == "__main__":
    main()
