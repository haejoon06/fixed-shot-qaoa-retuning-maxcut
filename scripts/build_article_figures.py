"""Generate draw.io workflow/architecture diagrams and Matplotlib data figures in both SVG and 300 DPI PNG."""

from __future__ import annotations

import json
import subprocess
import sys
import xml.sax.saxutils as sax
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
DRAWIO_EXE = Path(r"D:\Quantum\article12_budgeting\.tmp_drawio\app\draw.io.exe")
FIG_DIR = ROOT / "article" / "figures"
DRAWIO_DIR = FIG_DIR / "drawio"
FIG_DIR.mkdir(parents=True, exist_ok=True)
DRAWIO_DIR.mkdir(parents=True, exist_ok=True)


def _mx_cell(
    cid: str,
    value: str,
    x: int,
    y: int,
    w: int,
    h: int,
    style: str,
    parent: str = "1",
) -> str:
    html_val = value.replace("\n", "<br/>") if "html=1" in style else value
    esc = sax.escape(html_val, {'"': "&quot;"})
    return (
        f'<mxCell id="{cid}" value="{esc}" style="{style}" vertex="1" parent="{parent}">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'
        f"</mxCell>"
    )


def _mx_edge(
    eid: str,
    src: str,
    dst: str,
    label: str = "",
    style: str = "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;strokeColor=#334155;strokeWidth=1.5;endArrow=block;endFill=1;fontFamily=Times New Roman;fontSize=11;",
) -> str:
    esc = sax.escape(label, {'"': "&quot;"})
    return (
        f'<mxCell id="{eid}" value="{esc}" style="{style}" edge="1" parent="1" source="{src}" target="{dst}">'
        f'<mxGeometry relative="1" as="geometry"/>'
        f"</mxCell>"
    )


def _wrap_drawio(name: str, width: int, height: int, cells: list[str]) -> str:
    body = "\n        ".join(cells)
    return f"""<mxfile host="app.diagrams.net" modified="2026-12-08T00:00:00.000Z" agent="Article13Builder" version="24.0.0">
  <diagram id="{name}" name="{name}">
    <mxGraphModel dx="{width}" dy="{height}" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{width}" pageHeight="{height}" background="#FFFFFF" math="0" shadow="0">
      <root>
        <mxCell id="0"/>
        <mxCell id="1" parent="0"/>
        {body}
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
"""


def build_drawio_fig1() -> Path:
    """Fig 1: End-to-End Experimental Architecture & Preregistered Workflow."""
    box_hdr = "rounded=1;whiteSpace=wrap;html=1;fillColor=#E2E8F0;strokeColor=#334155;strokeWidth=1.6;fontFamily=Times New Roman;fontSize=12;fontStyle=1;fontColor=#0F172A;"
    box_blue = "rounded=1;whiteSpace=wrap;html=1;fillColor=#EFF6FF;strokeColor=#1D4ED8;strokeWidth=1.4;fontFamily=Times New Roman;fontSize=11;fontColor=#0F172A;"
    box_teal = "rounded=1;whiteSpace=wrap;html=1;fillColor=#F0FDFA;strokeColor=#0F766E;strokeWidth=1.4;fontFamily=Times New Roman;fontSize=11;fontColor=#0F172A;"
    box_amber = "rounded=1;whiteSpace=wrap;html=1;fillColor=#FFFBEB;strokeColor=#B45309;strokeWidth=1.4;fontFamily=Times New Roman;fontSize=11;fontColor=#0F172A;"
    box_slate = "rounded=1;whiteSpace=wrap;html=1;fillColor=#F8FAFC;strokeColor=#475569;strokeWidth=1.4;fontFamily=Times New Roman;fontSize=11;fontColor=#0F172A;"
    lane = "rounded=1;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor=#CBD5E1;strokeWidth=1.2;dashed=1;verticalAlign=top;fontFamily=Times New Roman;fontSize=12;fontStyle=1;fontColor=#334155;"

    cells = [
        # Title banner
        _mx_cell("title", "Preregistered Fixed-Shot QAOA Retuning Architecture (Zero Data Leakage & Atomic Checkpointing)", 20, 15, 1080, 34, box_hdr),

        # Column 1: Graphs & Shifts
        _mx_cell("lane1", "1. Split-Isolated Graph & Shift Ensembles", 20, 65, 250, 445, lane),
        _mx_cell("g1", "3-Regular Connected Topologies\nn ∈ {12, 16, 20}, p ∈ {1, 2}\nWL + Exact Isomorphism Deduplication", 35, 105, 220, 75, box_blue),
        _mx_cell("g2", "Train & Validation Splits (Source Only)\nSource: w_ij ~ Uniform{1, 2, 3, 4, 5}\n(Mean = 3.0, RMS = 3.32, CV ≈ 0.43)", 35, 200, 220, 75, box_blue),
        _mx_cell("g3", "Locked Unseen Test Topologies (60 Pairs)\n1) source  2) target_shift {1, 9}\n3) heavy_tail_shift {0.5, 25.5}\n4) scale_and_heavy_shift exp(N(1.5, 1.1))", 35, 295, 220, 95, box_amber),
        _mx_cell("g4", "Separate Exact MaxCut Table\n2^(n-1) Reduced Enumeration (Numba)\nStores C_G* and Degeneracy k (Unseen by Policies)", 35, 410, 220, 80, box_slate),

        # Column 2: Scaling & Validation Lock
        _mx_cell("lane2", "2. Scaling & Source Validation Lock", 290, 65, 255, 445, lane),
        _mx_cell("s1", "Three Cost-Operator Scaling Modes\n• none: H_C = C_G\n• mean: H_C = C_G / mean(w)\n• rms (Shaydulin): H_C = C_G / rms(w)", 305, 105, 225, 95, box_teal),
        _mx_cell("s2", "Train Bank Calibration (CUDA)\nShared Transfer Angles (γ*, β*)\nLinear Ramp Baseline + ±0.1 rad Probe", 305, 220, 225, 80, box_teal),
        _mx_cell("s3", "Validation Sweep & Config Lock\nSelects Best Fixed (A vs B), Optimizer,\nProbe Threshold τ ∈ {0,1,2}, CV Threshold\nSHA-256 Locked Before Test Opening", 305, 320, 225, 100, box_teal),
        _mx_cell("s4", "Literature Parity Cross-Checks\nQiskit Statevector (max diff 4.3e-18)\nHao et al. (2025) & Shaydulin (2023)", 305, 435, 225, 60, box_slate),

        # Column 3: Hybrid Execution Engine
        _mx_cell("lane3", "3. Hybrid Dual-GPU + CPU Executor", 565, 65, 265, 445, lane),
        _mx_cell("e1", "Workstation Hardware Scheduler\n• n ≤ 12: 14 Threadripper CPU Workers\n• n = 16: 2× RTX 3080 Ti + 10 CPU Workers\n• n = 20: 2× RTX 3080 Ti (cuda:0, cuda:1)", 580, 105, 235, 95, box_blue),
        _mx_cell("e2", "Strict ShotBuyer & RunLedger\nIsolated Blake2b Seeds (graph, rep, policy)\nEvery Shot Tracked (Σ shots = B)\nTracks Running Best Cut max_{t≤B} C_G(z_t)", 580, 220, 235, 95, box_amber),
        _mx_cell("e3", "Crash-Resilient Atomic Checkpoints\nWrite JSON → fsync() → os.replace()\nOrphan .tmp Cleanup & Idempotent --resume\n(38,520+ Validated Runs Completed)", 580, 335, 235, 95, box_slate),
        _mx_cell("e4", "Sensitivity & Noise Isolation\nB ∈ {256, 1024, 4096} & 2% Readout Flip\nStored Strictly Outside Primary Matrix", 580, 445, 235, 50, box_slate),

        # Column 4: Post-Hoc Oracle & Audit
        _mx_cell("lane4", "4. Post-Hoc Oracle & Audit", 850, 65, 250, 445, lane),
        _mx_cell("a1", "Per-Graph Exact QAOA Oracle\n240 Test Graphs Optimized on Dual GPUs\nDecomposes Landscape Headroom vs\nFinite-Shot Tuning Tax", 865, 105, 220, 95, box_teal),
        _mx_cell("a2", "Topology-Clustered Bootstrap\nAverage Within-Topology Replicates First\n10,000 Resamples Over 60 Topologies\n95% CI Half-Width ≤ 0.14 pp", 865, 220, 220, 95, box_blue),
        _mx_cell("a3", "Saturation & Objective Diagnostics\nUniform Exact Bound 1 - (1 - k/2^(n-1))^B\nE[Cut] vs Best-of-B Tail Divergence\nAmortized Offline Cost (H = 1, 10, 100)", 865, 335, 220, 95, box_amber),
        _mx_cell("a4", "Manuscript Outputs\nVerified Tables, SVG & 300 DPI Figures,\nReproducible Jupyter Notebooks", 865, 445, 220, 50, box_slate),

        # Flow arrows: clean intra-lane vertical + inter-lane horizontal (zero box crossings)
        _mx_edge("v1a", "g1", "g2", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#475569;strokeWidth=1.4;endArrow=block;endFill=1;"),
        _mx_edge("v1b", "g2", "g3", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#475569;strokeWidth=1.4;endArrow=block;endFill=1;"),
        _mx_edge("v2a", "s1", "s2", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#0F766E;strokeWidth=1.4;endArrow=block;endFill=1;"),
        _mx_edge("v2b", "s2", "s3", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#0F766E;strokeWidth=1.4;endArrow=block;endFill=1;"),
        _mx_edge("v3a", "e1", "e2", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#1D4ED8;strokeWidth=1.4;endArrow=block;endFill=1;"),
        _mx_edge("v3b", "e2", "e3", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#1D4ED8;strokeWidth=1.4;endArrow=block;endFill=1;"),
        _mx_edge("v4a", "a1", "a2", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#0F766E;strokeWidth=1.4;endArrow=block;endFill=1;"),
        _mx_edge("v4b", "a2", "a3", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#0F766E;strokeWidth=1.4;endArrow=block;endFill=1;"),
        _mx_edge("l12", "lane1", "lane2", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=1;exitY=0.5;entryX=0;entryY=0.5;strokeColor=#0F172A;strokeWidth=2.0;endArrow=block;endFill=1;"),
        _mx_edge("l23", "lane2", "lane3", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=1;exitY=0.5;entryX=0;entryY=0.5;strokeColor=#0F172A;strokeWidth=2.0;endArrow=block;endFill=1;"),
        _mx_edge("l34", "lane3", "lane4", style="edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=1;exitY=0.5;entryX=0;entryY=0.5;strokeColor=#0F172A;strokeWidth=2.0;endArrow=block;endFill=1;"),
    ]
    out_drawio = DRAWIO_DIR / "fig1_experimental_architecture.drawio"
    out_drawio.write_text(_wrap_drawio("ExperimentalArchitecture", 1120, 530, cells), encoding="utf-8")
    return out_drawio


def build_drawio_fig2() -> Path:
    """Fig 2: Fixed-Shot Policy & Budget Accounting Architecture (B = 1,024)."""
    hdr = "rounded=1;whiteSpace=wrap;html=1;fillColor=#E2E8F0;strokeColor=#334155;strokeWidth=1.6;fontFamily=Times New Roman;fontSize=12;fontStyle=1;fontColor=#0F172A;"
    label_box = "rounded=1;whiteSpace=wrap;html=1;fillColor=#F8FAFC;strokeColor=#475569;strokeWidth=1.3;fontFamily=Times New Roman;fontSize=11;fontStyle=1;fontColor=#0F172A;"
    blk_probe = "rounded=0;whiteSpace=wrap;html=1;fillColor=#FEF3C7;strokeColor=#D97706;strokeWidth=1.3;fontFamily=Times New Roman;fontSize=10.5;fontColor=#0F172A;"
    blk_tune = "rounded=0;whiteSpace=wrap;html=1;fillColor=#DBEAFE;strokeColor=#2563EB;strokeWidth=1.3;fontFamily=Times New Roman;fontSize=10.5;fontColor=#0F172A;"
    blk_final = "rounded=0;whiteSpace=wrap;html=1;fillColor=#D1FAE5;strokeColor=#059669;strokeWidth=1.3;fontFamily=Times New Roman;fontSize=10.5;fontColor=#0F172A;"
    blk_dec = "rhombus;whiteSpace=wrap;html=1;fillColor=#F3E8FF;strokeColor=#7C3AED;strokeWidth=1.3;fontFamily=Times New Roman;fontSize=10;fontColor=#0F172A;"
    blk_ora = "rounded=0;whiteSpace=wrap;html=1;fillColor=#E0E7FF;strokeColor=#4338CA;strokeWidth=1.3;fontFamily=Times New Roman;fontSize=10.5;fontColor=#0F172A;"
    blk_sink = "rounded=1;whiteSpace=wrap;html=1;fillColor=#F1F5F9;strokeColor=#0F172A;strokeWidth=1.5;fontFamily=Times New Roman;fontSize=11;fontStyle=1;fontColor=#0F172A;"

    cells = [
        _mx_cell("t", "Fixed-Shot Policy Comparison Under Identical Total Budget (B = 1,024 Shots; All Samples Eligible for Best Cut)", 20, 15, 1080, 34, hdr),

        # Row A
        _mx_cell("la", "A. Direct Transfer\n(0 Tuning Shots)", 20, 70, 175, 50, label_box),
        _mx_cell("ba1", "1,024 Shots at Frozen Source Angles θ_0\n(mean, rms, or unscaled)", 215, 70, 680, 50, blk_final),

        # Row B
        _mx_cell("lb", "B. Always Retune\n(25% Tuning Cap)", 20, 138, 175, 50, label_box),
        _mx_cell("bb1", "256 Tuning Shots\n16 Evals × 16 Shots (COBYLA / CoordSearch)", 215, 138, 230, 50, blk_tune),
        _mx_cell("bb2", "768 Final Shots at Best Sample-Mean Angles θ_hat", 460, 138, 435, 50, blk_final),

        # Row C
        _mx_cell("lc", "C. Per-Graph Probe\n(Generic ±0.1 rad or\nPhysics Scale-Probe)", 20, 206, 175, 86, label_box),
        _mx_cell("bc1", "Probe Base θ_0\n(m = 64 shots)", 215, 224, 120, 50, blk_probe),
        _mx_cell("bc2", "Probe Cand θ_cand\n(m = 64 shots)", 345, 224, 125, 50, blk_probe),
        _mx_cell("bc3", "T > τ ?", 485, 214, 75, 70, blk_dec),
        _mx_cell("bc_yes", "Yes: 128 Refine Shots\n(8 Evals × 16 Shots)", 580, 204, 135, 42, blk_tune),
        _mx_cell("bc_yes_f", "768 Final Shots at θ_hat\n(Σ = 1,024)", 725, 204, 170, 42, blk_final),
        _mx_cell("bc_no", "No: 896 Reuse Shots at θ_0 (Σ = 1,024)", 580, 254, 315, 40, blk_final),

        # Row D
        _mx_cell("ld", "D. Probe Controls\n(Paired Probe Seeds)", 20, 310, 175, 56, label_box),
        _mx_cell("bd1", "Identical 2 × 64 Probe Observations as Policy C", 215, 310, 255, 56, blk_probe),
        _mx_cell("bd2", "D_reuse: 896 at θ_0  |  D_retune: 128 Refine + 768 Final", 485, 310, 410, 56, blk_final),

        # Row F (Zero-shot CRN)
        _mx_cell("lf", "F. Zero-Shot Selector\n(CRN CV(w) > thr)", 20, 384, 175, 52, label_box),
        _mx_cell("bf1", "0 Probe Shots: Exact CRN Stream of A_transfer (if CV ≤ thr) or B_retune (if CV > thr)", 215, 384, 680, 52, blk_tune),

        # Row O & E
        _mx_cell("lo", "O. Exact Oracle &\nE. Classical Refs", 20, 454, 175, 52, label_box),
        _mx_cell("bo1", "O_oracle_retune: 1,024 Shots at Exact Per-Graph θ*_G (Post-Hoc Upper Bound)", 215, 454, 415, 52, blk_ora),
        _mx_cell("be1", "E_uniform (1,024 draws)\nE_local_search (1×/4×)", 645, 454, 250, 52, label_box),

        # Right sink
        _mx_cell("sink", "Per-Run Audit &\nUser Objective\n\nBest Cut:\nmax_{t≤B} C_G(z_t)\n\nRelative Gap:\ng = (C* - best) / C*\n\nAll B Shots\nCounted Equally", 920, 70, 180, 436, blk_sink),

        _mx_edge("e_a", "ba1", "sink"),
        _mx_edge("e_b1", "bb1", "bb2"),
        _mx_edge("e_b2", "bb2", "sink"),
        _mx_edge("e_c1", "bc1", "bc2"),
        _mx_edge("e_c2", "bc2", "bc3"),
        _mx_edge("e_c3", "bc3", "bc_yes"),
        _mx_edge("e_c4", "bc3", "bc_no"),
        _mx_edge("e_c5", "bc_yes", "bc_yes_f"),
        _mx_edge("e_c6", "bc_yes_f", "sink"),
        _mx_edge("e_c7", "bc_no", "sink"),
        _mx_edge("e_d1", "bd1", "bd2"),
        _mx_edge("e_d2", "bd2", "sink"),
        _mx_edge("e_f", "bf1", "sink"),
        _mx_edge("e_e", "be1", "sink"),
    ]
    out_drawio = DRAWIO_DIR / "fig2_shot_budget_policies.drawio"
    out_drawio.write_text(_wrap_drawio("FixedShotPolicies", 1120, 525, cells), encoding="utf-8")
    return out_drawio


def export_drawio_to_svg_and_png(drawio_path: Path, stem: str) -> tuple[Path, Path]:
    svg_path = FIG_DIR / f"{stem}.svg"
    png_path = FIG_DIR / f"{stem}.png"
    subprocess.check_call(
        [str(DRAWIO_EXE), "--export", "--format", "svg", "--border", "10", "--output", str(svg_path), str(drawio_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=60,
    )
    subprocess.check_call(
        [str(DRAWIO_EXE), "--export", "--format", "png", "--scale", "3", "--border", "10", "--output", str(png_path), str(drawio_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=60,
    )
    # Stamp 300 DPI metadata onto high-resolution PNG
    with Image.open(png_path) as im:
        im.save(png_path, dpi=(300, 300))
    return svg_path, png_path


def _save_mpl_dual(fig: plt.Figure, stem: str) -> tuple[Path, Path]:
    svg_path = FIG_DIR / f"{stem}.svg"
    png_path = FIG_DIR / f"{stem}.png"
    fig.savefig(svg_path, bbox_inches="tight")
    fig.savefig(png_path, dpi=300, bbox_inches="tight")
    plt.close(fig)
    with Image.open(png_path) as im:
        dpi = im.info.get("dpi", (0, 0))
        if round(dpi[0]) != 300 or round(dpi[1]) != 300:
            im.save(png_path, dpi=(300, 300))
    return svg_path, png_path


def build_data_figures() -> None:
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "DejaVu Serif"],
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.labelsize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 7.5,
        "svg.fonttype": "none",
    })

    ss_sum = pd.read_csv(ROOT / "artifacts" / "tables" / "scaling_shift_study" / "policy_summary.csv")
    ss_dec = pd.read_csv(ROOT / "artifacts" / "tables" / "scaling_shift_study" / "oracle_headroom_decomposition.csv")
    ss_boot = pd.read_csv(ROOT / "artifacts" / "tables" / "scaling_shift_study" / "paired_bootstrap_effects.csv")
    conf_boot = pd.read_csv(ROOT / "artifacts" / "tables" / "confirmation" / "paired_bootstrap_effects.csv")
    sens_sum = pd.read_csv(ROOT / "artifacts" / "tables" / "sensitivity" / "policy_summary.csv")
    ro_sum = pd.read_csv(ROOT / "artifacts" / "tables" / "sensitivity_readout" / "policy_summary.csv")

    # Fig 3: Phase Diagram across 3 scaling conventions x 4 weight shifts
    scales = ["mean", "rms", "none"]
    pols = ["A_transfer", "B_retune", "C_adaptive", "C_adaptive_scale_probe", "C_feature_selector", "O_oracle_retune"]
    pol_labels = {
        "A_transfer": "A: Transfer",
        "B_retune": "B: Always Retune",
        "C_adaptive": "C: Generic Probe",
        "C_adaptive_scale_probe": "C: Scale Probe",
        "C_feature_selector": "F: CV Selector",
        "O_oracle_retune": "O: Per-Graph Oracle",
    }
    dists = ["source", "target_shift", "heavy_tail_shift", "scale_and_heavy_shift"]
    dist_labels = {
        "source": "Source\n{1..5}",
        "target_shift": "Target\n{1, 9}",
        "heavy_tail_shift": "Heavy-Tail\n{0.5, 25.5}",
        "scale_and_heavy_shift": "Scale+Heavy\nLogNormal",
    }
    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.3), dpi=300)
    for ax, sm in zip(axes, scales):
        sub = ss_sum[(ss_sum["scale_mode"] == sm) & (ss_sum["policy"].isin(pols))]
        piv = sub.pivot(index="weight_dist", columns="policy", values="mean_gap_pct")
        piv = piv.reindex([d for d in dists if d in piv.index])
        cols = [p for p in pols if p in piv.columns]
        piv = piv[cols].rename(index=dist_labels, columns=pol_labels)
        piv.plot(kind="bar", ax=ax, width=0.82)
        ax.set_title(f"Cost Scaling: `{sm}`")
        ax.set_ylabel("Mean Relative Gap g (%)")
        ax.set_xlabel("")
        ax.tick_params(axis="x", rotation=18)
        ax.legend(fontsize=6.8, loc="upper left", frameon=True)
        ax.grid(axis="y", linestyle=":", alpha=0.5)
    fig.tight_layout()
    _save_mpl_dual(fig, "fig3_phase_diagram_scaling_vs_shift")

    # Fig 4: Oracle Headroom vs Finite-Shot Tuning Tax
    fig, axes = plt.subplots(1, 2, figsize=(11.4, 4.3), dpi=300)
    sub_mr = ss_dec[ss_dec["scale_mode"].isin(["mean", "rms"])].copy()
    order_idx = [
        (sm, d) for sm in ("mean", "rms") for d in ("source", "target_shift", "heavy_tail_shift", "scale_and_heavy_shift")
    ]
    sub_mr["key"] = list(zip(sub_mr["scale_mode"], sub_mr["weight_dist"]))
    sub_mr = sub_mr.set_index("key").reindex(order_idx).reset_index()
    labels = [f"{sm}\n{d.replace('_shift', '')}" for sm, d in order_idx]
    x = np.arange(len(sub_mr))
    w = 0.27
    axes[0].bar(x - w, sub_mr["gap_A_pct"], width=w, label="A: Direct Transfer", color="#2B5C8F")
    axes[0].bar(x, sub_mr["gap_B_pct"], width=w, label="B: Always Retune", color="#D96B27")
    axes[0].bar(x + w, sub_mr["gap_Oracle_pct"], width=w, label="O: Per-Graph Oracle", color="#1B9E77")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(labels, rotation=28, ha="right", fontsize=7.5)
    axes[0].set_ylabel("Mean Relative Gap g (%)")
    axes[0].set_title("A. Observed Gap vs Exact Per-Graph Oracle")
    axes[0].legend(fontsize=7.5)
    axes[0].grid(axis="y", linestyle=":", alpha=0.5)

    axes[1].axhline(0.0, color="black", linestyle="--", linewidth=0.9)
    axes[1].bar(x - 0.18, sub_mr["landscape_headroom_pp"], width=0.35, label="Landscape Headroom: g(A) - g(Oracle)", color="#3B82F6")
    axes[1].bar(x + 0.18, sub_mr["finite_shot_tuning_tax_pp"], width=0.35, label="Finite-Shot Tax: g(B) - g(Oracle)", color="#9333EA")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(labels, rotation=28, ha="right", fontsize=7.5)
    axes[1].set_ylabel("Gap Difference (percentage points)")
    axes[1].set_title("B. Landscape Headroom vs Finite-Shot Tuning Tax")
    axes[1].legend(fontsize=7.5)
    axes[1].grid(axis="y", linestyle=":", alpha=0.5)
    fig.tight_layout()
    _save_mpl_dual(fig, "fig4_oracle_headroom_vs_tuning_tax")

    # Fig 5: Operating Curve across tau in {0, 1, 2} & Scale-Probe
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.3), dpi=300)
    sub_m = ss_sum[ss_sum["scale_mode"] == "mean"]
    op_pols = ["A_transfer", "C_adaptive", "C_adaptive_tau1", "C_adaptive_tau0", "C_adaptive_scale_probe", "C_feature_selector", "B_retune"]
    op_names = {
        "A_transfer": "A (Transfer)",
        "C_adaptive": "C (tau=2)",
        "C_adaptive_tau1": "C (tau=1)",
        "C_adaptive_tau0": "C (tau=0)",
        "C_adaptive_scale_probe": "C (Scale Probe)",
        "C_feature_selector": "F (CV Selector)",
        "B_retune": "B (Retune)",
    }
    piv_g = sub_m[sub_m["policy"].isin(op_pols)].pivot(index="weight_dist", columns="policy", values="mean_gap_pct").reindex(dists)[op_pols]
    piv_r = (sub_m[sub_m["policy"].isin(op_pols)].pivot(index="weight_dist", columns="policy", values="retune_rate").reindex(dists)[op_pols]) * 100.0
    piv_g.rename(index=dist_labels, columns=op_names).plot(kind="bar", ax=axes[0], width=0.82)
    axes[0].set_ylabel("Mean Relative Gap g (%)")
    axes[0].set_xlabel("")
    axes[0].set_title("A. Gap Across Probe Thresholds & Selectors (`mean`)")
    axes[0].tick_params(axis="x", rotation=18)
    axes[0].legend(fontsize=6.8)
    axes[0].grid(axis="y", linestyle=":", alpha=0.5)

    piv_r.rename(index=dist_labels, columns=op_names).plot(kind="bar", ax=axes[1], width=0.82)
    axes[1].set_ylabel("Retune Trigger Rate (%)")
    axes[1].set_xlabel("")
    axes[1].set_title("B. Retune Trigger Rate Across Shifts (`mean`)")
    axes[1].tick_params(axis="x", rotation=18)
    axes[1].legend(fontsize=6.8)
    axes[1].grid(axis="y", linestyle=":", alpha=0.5)
    fig.tight_layout()
    _save_mpl_dual(fig, "fig5_tau_and_probe_operating_curve")

    # Fig 6: Paired Bootstrap CIs + Readout Sensitivity
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.6), dpi=300, gridspec_kw={"width_ratios": [1.5, 1.0]})
    sel_comp = [
        ("none", "scale_and_heavy_shift", "A_transfer - C_adaptive_scale_probe"),
        ("none", "scale_and_heavy_shift", "A_transfer - B_retune"),
        ("mean", "heavy_tail_shift", "A_transfer - B_retune"),
        ("mean", "heavy_tail_shift", "A_transfer - C_adaptive_scale_probe"),
        ("mean", "heavy_tail_shift", "B_retune - C_adaptive"),
        ("mean", "scale_and_heavy_shift", "A_transfer - B_retune"),
        ("mean", "target_shift", "B_retune - C_adaptive"),
        ("rms", "heavy_tail_shift", "A_transfer - B_retune"),
        ("rms", "scale_and_heavy_shift", "A_transfer - B_retune"),
        ("rms", "target_shift", "A_transfer - B_retune"),
    ]
    rows_p = []
    for sm, wd, cl in sel_comp:
        m = ss_boot[(ss_boot["scale_mode"] == sm) & (ss_boot["weight_dist"] == wd) & (ss_boot["comparison_label"] == cl)]
        if not m.empty:
            rows_p.append(m.iloc[0].to_dict())
    # Add locked confirmation primary effect
    conf_pri = conf_boot[(conf_boot["weight_dist"] == "target_shift") & (conf_boot["baseline_policy"] == "B_retune")].iloc[0].to_dict()
    conf_pri["scale_mode"] = "locked_conf(mean)"
    conf_pri["comparison_label"] = "B_retune - C_adaptive"
    rows_p.append(conf_pri)
    bp = pd.DataFrame(rows_p)
    y = np.arange(len(bp))
    means = bp["mean_diff_pp"].to_numpy()
    el = means - bp["ci_low_pp"].to_numpy()
    eh = bp["ci_high_pp"].to_numpy() - means
    lbls = [f"{r['scale_mode']} | {r['weight_dist'].replace('_shift', '')} | {r['comparison_label']}" for _, r in bp.iterrows()]
    axes[0].axvline(0.0, color="black", linestyle="--", linewidth=0.9)
    axes[0].axvline(1.0, color="#64748B", linestyle=":", linewidth=1.0, label="1.0 pp practical threshold")
    axes[0].errorbar(means, y, xerr=[el, eh], fmt="o", markersize=4.5, color="#1D4ED8", ecolor="#1D4ED8", capsize=3)
    axes[0].set_yticks(y)
    axes[0].set_yticklabels(lbls, fontsize=7.2)
    axes[0].invert_yaxis()
    axes[0].set_xlabel("Paired Gap Reduction (pp, 95% Bootstrap CI, 60 Topologies)")
    axes[0].set_title("A. Paired Bootstrap Effects Across Scaling & Shifts")
    axes[0].legend(fontsize=7.2, loc="lower right")
    axes[0].grid(axis="x", linestyle=":", alpha=0.5)

    # Panel B: Ideal vs 2% Readout Error at n=20, B=1024 (target_shift)
    pol_ro = ["A_transfer", "B_retune", "C_adaptive", "C_feature_selector"]
    id20 = sens_sum[(sens_sum["n_nodes"] == 20) & (sens_sum["weight_dist"] == "target_shift") & (sens_sum["policy"].isin(pol_ro))].set_index("policy")["hit_opt_rate"].reindex(pol_ro) * 100.0
    no20 = ro_sum[(ro_sum["n_nodes"] == 20) & (ro_sum["weight_dist"] == "target_shift") & (ro_sum["policy"].isin(pol_ro))].set_index("policy")["hit_opt_rate"].reindex(pol_ro) * 100.0
    x2 = np.arange(len(pol_ro))
    axes[1].bar(x2 - 0.18, id20.values, width=0.35, label="Ideal Sampling (0% Readout)", color="#0F766E")
    axes[1].bar(x2 + 0.18, no20.values, width=0.35, label="2% Independent Readout Flip", color="#DC2626")
    axes[1].set_xticks(x2)
    axes[1].set_xticklabels(["A_transfer", "B_retune", "C_adaptive", "F_CV"], rotation=15, fontsize=8)
    axes[1].set_ylim(0, 95)
    axes[1].set_ylabel("Optimum Attainment Rate (%)")
    axes[1].set_title("B. Readout Sensitivity (n=20, B=1,024, target_shift)")
    axes[1].legend(fontsize=7.2)
    axes[1].grid(axis="y", linestyle=":", alpha=0.5)
    fig.tight_layout()
    _save_mpl_dual(fig, "fig6_paired_bootstrap_and_readout")


def main() -> None:
    d1 = build_drawio_fig1()
    d2 = build_drawio_fig2()
    s1, p1 = export_drawio_to_svg_and_png(d1, "fig1_experimental_architecture")
    s2, p2 = export_drawio_to_svg_and_png(d2, "fig2_shot_budget_policies")
    build_data_figures()

    # Verify all 6 SVG and 300 DPI PNG files
    expected = [
        "fig1_experimental_architecture",
        "fig2_shot_budget_policies",
        "fig3_phase_diagram_scaling_vs_shift",
        "fig4_oracle_headroom_vs_tuning_tax",
        "fig5_tau_and_probe_operating_curve",
        "fig6_paired_bootstrap_and_readout",
    ]
    report = []
    for stem in expected:
        sp = FIG_DIR / f"{stem}.svg"
        pp = FIG_DIR / f"{stem}.png"
        if not sp.exists() or sp.stat().st_size == 0:
            raise RuntimeError(f"Missing/empty SVG: {sp}")
        if not pp.exists() or pp.stat().st_size == 0:
            raise RuntimeError(f"Missing/empty PNG: {pp}")
        with Image.open(pp) as im:
            dpi = im.info.get("dpi", (0, 0))
            w, h = im.size
        report.append({"figure": stem, "svg_bytes": sp.stat().st_size, "png_size": [w, h], "png_dpi": [round(dpi[0]), round(dpi[1])]})
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
