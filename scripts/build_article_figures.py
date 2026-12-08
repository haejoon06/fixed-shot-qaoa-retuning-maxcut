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
    style: str = "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;strokeColor=#475569;strokeWidth=1.5;endArrow=block;endFill=1;fontFamily=Helvetica;fontSize=10;",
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
    """Fig 1: End-to-End Experimental Architecture (4 uniform grid-aligned stage columns)."""
    base_card = "rounded=1;arcSize=8;whiteSpace=wrap;html=1;fontFamily=Helvetica;fontSize=10.5;fontColor=#0F172A;spacingLeft=8;spacingRight=8;spacingTop=4;spacingBottom=4;"
    box_blue = f"{base_card}fillColor=#EFF6FF;strokeColor=#2563EB;strokeWidth=1.4;"
    box_teal = f"{base_card}fillColor=#F0FDFA;strokeColor=#0D9488;strokeWidth=1.4;"
    box_amber = f"{base_card}fillColor=#FFFBEB;strokeColor=#D97706;strokeWidth=1.4;"
    box_green = f"{base_card}fillColor=#F0FDF4;strokeColor=#16A34A;strokeWidth=1.4;"
    box_slate = f"{base_card}fillColor=#F8FAFC;strokeColor=#64748B;strokeWidth=1.3;"

    lane_bg = "rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=#F8FAFC;strokeColor=#CBD5E1;strokeWidth=1.2;dashed=1;dashPattern=5 4;"
    hdr_base = "rounded=1;arcSize=12;whiteSpace=wrap;html=1;fontFamily=Helvetica;fontSize=11.5;fontStyle=1;fontColor=#FFFFFF;strokeWidth=0;"
    hdr1 = f"{hdr_base}fillColor=#1E3A8A;"
    hdr2 = f"{hdr_base}fillColor=#0F766E;"
    hdr3 = f"{hdr_base}fillColor=#B45309;"
    hdr4 = f"{hdr_base}fillColor=#166534;"

    # 4 columns: lane_x in (14, 282, 550, 818), lane_w=240, gutter=28; card_x = lane_x + 8, card_w = 224
    # Uniform rows across all columns: hdr y=14 h=38 | R1 y=68 h=102 | R2 y=198 h=102 | R3 y=328 h=102 | R4 y=458 h=76
    cells = [
        # Lane backdrops
        _mx_cell("lane1", "", 14, 14, 240, 534, lane_bg),
        _mx_cell("lane2", "", 282, 14, 240, 534, lane_bg),
        _mx_cell("lane3", "", 550, 14, 240, 534, lane_bg),
        _mx_cell("lane4", "", 818, 14, 240, 534, lane_bg),

        # Stage headers
        _mx_cell("h1", "1. Graph &amp; Shift Ensembles", 14, 14, 240, 38, hdr1),
        _mx_cell("h2", "2. Scaling &amp; Validation Lock", 282, 14, 240, 38, hdr2),
        _mx_cell("h3", "3. Hybrid GPU + CPU Executor", 550, 14, 240, 38, hdr3),
        _mx_cell("h4", "4. Post-Hoc Oracle &amp; Audit", 818, 14, 240, 38, hdr4),

        # Stage 1 cards (x=22, w=224)
        _mx_cell("g1", "<b>Connected 3-Regular Graphs</b><br/><i>n</i> ∈ {12, 16, 20}, depth <i>p</i> ∈ {1, 2}<br/>WL hash + isomorphism deduplication", 22, 68, 224, 102, box_blue),
        _mx_cell("g2", "<b>Train &amp; Validation (Source Only)</b><br/><i>w<sub>ij</sub></i> ~ Uniform{1, 2, 3, 4, 5}<br/>Mean = 3.0, RMS = 3.32, CV ≈ 0.43", 22, 198, 224, 102, box_blue),
        _mx_cell("g3", "<b>Locked Test Shifts (60 Pairs)</b><br/>source {1..5} &amp; target {1, 9}<br/>heavy_tail {0.5, 25.5} &amp; lognormal", 22, 328, 224, 102, box_amber),
        _mx_cell("g4", "<b>Isolated Exact Optima Table</b><br/>2<sup><i>n</i>−1</sup> enumeration (<i>C<sub>G</sub></i><sup>*</sup> &amp; degeneracy <i>k</i>)<br/>Hidden from all policies &amp; tuners", 22, 458, 224, 76, box_slate),

        # Stage 2 cards (x=290, w=224)
        _mx_cell("s1", "<b>Cost-Operator Weight Scaling</b><br/>• <i>none</i>: unscaled <i>w<sub>ij</sub></i><br/>• <i>mean</i>: <i>w<sub>ij</sub></i> / mean(<i>w</i>)<br/>• <i>rms</i>: <i>w<sub>ij</sub></i> / rms(<i>w</i>) (Shaydulin)", 290, 68, 224, 102, box_teal),
        _mx_cell("s2", "<b>Source Angle Calibration</b><br/>Shared transfer bank (<i>γ</i><sup>*</sup>, <i>β</i><sup>*</sup>)<br/>Linear ramp &amp; ±0.1 rad probe step", 290, 198, 224, 102, box_teal),
        _mx_cell("s3", "<b>Validation Sweep &amp; Hash Lock</b><br/>Selects fixed baseline, optimizer, <i>τ</i>, CV thr<br/>SHA-256 locked before test split opens", 290, 328, 224, 102, box_teal),
        _mx_cell("s4", "<b>Solver Parity Cross-Check</b><br/>PyTorch vs. Qiskit diff ≤ 4.34 × 10<sup>−18</sup><br/>Shaydulin &amp; Hao literature checks", 290, 458, 224, 76, box_slate),

        # Stage 3 cards (x=558, w=224)
        _mx_cell("e1", "<b>Hybrid Hardware Scheduler</b><br/>• <i>n</i> ≤ 12: 14 Threadripper CPU workers<br/>• <i>n</i> = 16: 2× RTX 3080 Ti + 10 CPUs<br/>• <i>n</i> = 20: 2× RTX 3080 Ti (cuda:0, cuda:1)", 558, 68, 224, 102, box_blue),
        _mx_cell("e2", "<b>Strict ShotBuyer &amp; RunLedger</b><br/>Blake2b seeds (graph, rep, policy)<br/>Enforces Σ shots = <i>B</i>; tracks running best", 558, 198, 224, 102, box_amber),
        _mx_cell("e3", "<b>Atomic Checkpoint Persistence</b><br/>JSON → <i>fsync()</i> → <i>os.replace()</i><br/>38,520+ audited runs completed", 558, 328, 224, 102, box_slate),
        _mx_cell("e4", "<b>Sensitivity &amp; Readout Matrix</b><br/><i>B</i> ∈ {256, 1,024, 4,096} &amp; 2% bit-flip<br/>Isolated from primary confirmation", 558, 458, 224, 76, box_slate),

        # Stage 4 cards (x=826, w=224)
        _mx_cell("a1", "<b>Exact Per-Graph QAOA Oracles</b><br/>240 depth-2 oracles on dual GPUs<br/>Splits headroom vs. finite-shot tax", 826, 68, 224, 102, box_green),
        _mx_cell("a2", "<b>Topology-Clustered Bootstrap</b><br/>Averages 5 replicates per graph first<br/>10,000 resamples (CI half-width ≤ 0.14 pp)", 826, 198, 224, 102, box_blue),
        _mx_cell("a3", "<b>Saturation &amp; Tail Diagnostics</b><br/>Exact uniform bound <i>P</i><sub>unif</sub> &amp; E[Cut] vs. best<br/>Amortized offline cost (<i>H</i> = 1, 10, 100)", 826, 328, 224, 102, box_amber),
        _mx_cell("a4", "<b>Publication Artifacts</b><br/>ACM TQC paper, booktabs tables, 6 SVGs<br/>GitHub repo, 39 refs &amp; 6 notebooks", 826, 458, 224, 76, box_slate),
    ]

    v_solid = "edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#475569;strokeWidth=1.5;endArrow=block;endFill=1;"
    v_dashed = "edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0.5;entryY=0;strokeColor=#64748B;strokeWidth=1.3;dashed=1;dashPattern=4 3;endArrow=block;endFill=1;"
    h_stage = "edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=1;exitY=0.455;entryX=0;entryY=0.455;strokeColor=#0F172A;strokeWidth=2.2;endArrow=block;endFill=1;"

    for s, d in [("g1", "g2"), ("g2", "g3"), ("s1", "s2"), ("s2", "s3"), ("e1", "e2"), ("e2", "e3"), ("a1", "a2"), ("a2", "a3")]:
        cells.append(_mx_edge(f"v_{s}_{d}", s, d, style=v_solid))
    for s, d in [("g3", "g4"), ("s3", "s4"), ("e3", "e4"), ("a3", "a4")]:
        cells.append(_mx_edge(f"vd_{s}_{d}", s, d, style=v_dashed))
    for i, (s, d) in enumerate([("lane1", "lane2"), ("lane2", "lane3"), ("lane3", "lane4")], 1):
        cells.append(_mx_edge(f"hl_{i}", s, d, style=h_stage))

    out_drawio = DRAWIO_DIR / "fig1_experimental_architecture.drawio"
    out_drawio.write_text(_wrap_drawio("ExperimentalArchitecture", 1072, 562, cells), encoding="utf-8")
    return out_drawio


def build_drawio_fig2() -> Path:
    """Fig 2: Fixed-Shot Policy & Budget Accounting Architecture (B = 1,024, clean parallel routing)."""
    hdr_pill = "rounded=1;arcSize=15;whiteSpace=wrap;html=1;fillColor=#0F172A;strokeColor=#0F172A;fontFamily=Helvetica;fontSize=12;fontStyle=1;fontColor=#FFFFFF;"
    leg_base = "rounded=1;arcSize=18;whiteSpace=wrap;html=1;fontFamily=Helvetica;fontSize=10;fontStyle=1;fontColor=#0F172A;strokeWidth=1.2;"
    label_box = "rounded=1;arcSize=10;whiteSpace=wrap;html=1;fillColor=#F8FAFC;strokeColor=#475569;strokeWidth=1.3;fontFamily=Helvetica;fontSize=10.5;fontColor=#0F172A;"

    blk_base = "rounded=1;arcSize=6;whiteSpace=wrap;html=1;fontFamily=Helvetica;fontSize=10.5;fontColor=#0F172A;strokeWidth=1.4;"
    blk_probe = f"{blk_base}fillColor=#FEF3C7;strokeColor=#D97706;"
    blk_tune = f"{blk_base}fillColor=#DBEAFE;strokeColor=#2563EB;"
    blk_final = f"{blk_base}fillColor=#D1FAE5;strokeColor=#059669;"
    blk_dec = "rhombus;whiteSpace=wrap;html=1;fillColor=#F3E8FF;strokeColor=#7C3AED;strokeWidth=1.4;fontFamily=Helvetica;fontSize=10.5;fontStyle=1;fontColor=#0F172A;"
    blk_ora = f"{blk_base}fillColor=#E0E7FF;strokeColor=#4338CA;"
    blk_cls = f"{blk_base}fillColor=#F1F5F9;strokeColor=#64748B;"
    blk_sink = "rounded=1;arcSize=6;whiteSpace=wrap;html=1;fillColor=#F8FAFC;strokeColor=#0F172A;strokeWidth=1.7;fontFamily=Helvetica;fontSize=11;fontColor=#0F172A;spacingLeft=10;spacingRight=10;"

    cells = [
        # Top title pill + compact legend bar (y=12, h=36)
        _mx_cell("title", "Fixed-Shot Budget Allocation Architecture (<i>B</i> = 1,024 Shots)", 20, 12, 460, 36, hdr_pill),
        _mx_cell("leg1", "Probe Batches", 500, 15, 108, 30, f"{leg_base}fillColor=#FEF3C7;strokeColor=#D97706;"),
        _mx_cell("leg2", "Tuning / Refine", 618, 15, 114, 30, f"{leg_base}fillColor=#DBEAFE;strokeColor=#2563EB;"),
        _mx_cell("leg3", "Final Sampling", 742, 15, 114, 30, f"{leg_base}fillColor=#D1FAE5;strokeColor=#059669;"),
        _mx_cell("leg4", "Per-Graph Oracle", 866, 15, 122, 30, f"{leg_base}fillColor=#E0E7FF;strokeColor=#4338CA;"),
        _mx_cell("leg5", "Classical", 998, 15, 102, 30, f"{leg_base}fillColor=#F1F5F9;strokeColor=#64748B;"),

        # Row A (y=66, h=54, cy=93)
        _mx_cell("la", "<b>A. Direct Transfer</b><br/>(0 Tuning Shots)", 20, 66, 175, 54, label_box),
        _mx_cell("ba1", "1,024 Shots at Frozen Source Angles <i>θ</i><sub>0</sub> &nbsp;(<i>mean</i>, <i>rms</i>, or <i>none</i> scaling)", 220, 66, 655, 54, blk_final),

        # Row B (y=136, h=54, cy=163)
        _mx_cell("lb", "<b>B. Always Retune</b><br/>(25% Tuning Share)", 20, 136, 175, 54, label_box),
        _mx_cell("bb1", "256 Tuning Shots<br/>16 Evals × 16 Shots (COBYLA / CoordSearch)", 220, 136, 255, 54, blk_tune),
        _mx_cell("bb2", "768 Final Shots at Best Sample-Mean <i>θ</i><sub>best</sub> (Σ = 1,024)", 501, 136, 374, 54, blk_final),

        # Row C (y=206..316, h=110; upper cy=232, lower cy=290)
        _mx_cell("lc", "<b>C. Per-Graph Probe</b><br/>Generic ±0.1 rad or<br/>Physics Scale-Probe", 20, 214, 175, 94, label_box),
        _mx_cell("bc1", "Probe <i>θ</i><sub>0</sub><br/>(64 shots)", 220, 236, 114, 50, blk_probe),
        _mx_cell("bc2", "Probe <i>θ</i><sub>cand</sub><br/>(64 shots)", 358, 236, 122, 50, blk_probe),
        _mx_cell("bc3", "<i>T</i> &gt; <i>τ</i> ?", 504, 228, 76, 66, blk_dec),
        _mx_cell("bc_yes", "Yes: 128 Refine<br/>(8 × 16 shots)", 612, 210, 128, 44, blk_tune),
        _mx_cell("bc_yes_f", "768 at <i>θ</i><sub>best</sub><br/>(Σ = 1,024)", 764, 210, 111, 44, blk_final),
        _mx_cell("bc_no", "No: 896 Reuse Shots at <i>θ</i><sub>0</sub> &nbsp;(Σ = 1,024)", 612, 268, 263, 44, blk_final),

        # Row D (y=332, h=54, cy=359)
        _mx_cell("ld", "<b>D. Probe Controls</b><br/>(Paired Probe Seeds)", 20, 332, 175, 54, label_box),
        _mx_cell("bd1", "Identical 2 × 64 Probe Shots as Policy C", 220, 332, 255, 54, blk_probe),
        _mx_cell("bd2", "<b>D_reuse:</b> 896 at <i>θ</i><sub>0</sub> &nbsp;|&nbsp; <b>D_retune:</b> 128 Refine + 768 Final", 501, 332, 374, 54, blk_final),

        # Row F (y=402, h=54, cy=429)
        _mx_cell("lf", "<b>F. Zero-Shot Selector</b><br/>(CRN CV(<i>w</i>) &gt; thr)", 20, 402, 175, 54, label_box),
        _mx_cell("bf1", "0 Probe Shots: Exact CRN Bitstream of <b>A_transfer</b> (CV ≤ thr) or <b>B_retune</b> (CV &gt; thr)", 220, 402, 655, 54, blk_tune),

        # Row O (y=472, h=54, cy=499)
        _mx_cell("lo", "<b>O. Exact Oracle</b><br/>(Post-Hoc Bound)", 20, 472, 175, 54, label_box),
        _mx_cell("bo1", "<b>O_oracle_retune:</b> 1,024 Shots at Exact Per-Graph Depth-<i>p</i> Optimal Angles <i>θ</i><sub><i>G</i></sub><sup>*</sup>", 220, 472, 655, 54, blk_ora),

        # Row E (y=542, h=56, cy=570)
        _mx_cell("le", "<b>E. Classical Refs</b><br/>(Evaluation Matched)", 20, 542, 175, 56, label_box),
        _mx_cell("be1", "<b>E_uniform:</b> 1,024 Random Bitstrings", 220, 542, 315, 56, blk_cls),
        _mx_cell("be2", "<b>E_local_search:</b> Multi-Start 1-Flip (1× / 4× Cap)", 560, 542, 315, 56, blk_cls),

        # Right Sink Panel (x=910, y=66, w=190, h=532)
        _mx_cell(
            "sink",
            "<b>Per-Run Audit &amp;<br/>User Objective</b><br/><br/>"
            "<b>Best Cut:</b><br/>max<sub><i>t</i>≤<i>B</i></sub> <i>C<sub>G</sub></i>(<i>z<sub>t</sub></i>)<br/><br/>"
            "<b>Relative Gap:</b><br/><i>g</i> = (<i>C<sub>G</sub></i><sup>*</sup> − best) / <i>C<sub>G</sub></i><sup>*</sup><br/><br/>"
            "All <i>B</i> = 1,024 shots<br/>scored strictly with<br/>unscaled weights <i>w<sub>ij</sub></i>",
            910,
            66,
            190,
            532,
            blk_sink,
        ),
    ]

    e_flow = "edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=1;exitY=0.5;entryX=0;entryY=0.5;strokeColor=#334155;strokeWidth=1.5;endArrow=block;endFill=1;fontFamily=Helvetica;fontSize=10;"
    e_label = "edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=1;exitY=0.5;entryX=0;entryY=0.5;strokeColor=#94A3B8;strokeWidth=1.2;endArrow=block;endFill=1;"
    e_yes = "edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=0;entryX=0;entryY=0.5;strokeColor=#2563EB;strokeWidth=1.5;endArrow=block;endFill=1;fontFamily=Helvetica;fontSize=10;fontStyle=1;fontColor=#1D4ED8;labelBackgroundColor=#FFFFFF;"
    e_no = "edgeStyle=orthogonalEdgeStyle;rounded=0;exitX=0.5;exitY=1;entryX=0;entryY=0.5;strokeColor=#059669;strokeWidth=1.5;endArrow=block;endFill=1;fontFamily=Helvetica;fontSize=10;fontStyle=1;fontColor=#047857;labelBackgroundColor=#FFFFFF;"

    # Label -> first block connectors
    for src, dst in [("la", "ba1"), ("lb", "bb1"), ("lc", "bc1"), ("ld", "bd1"), ("lf", "bf1"), ("lo", "bo1"), ("le", "be1")]:
        cells.append(_mx_edge(f"el_{src}", src, dst, style=e_label))

    # Intra-row horizontal connections (>= 24px gap)
    for src, dst in [("bb1", "bb2"), ("bc1", "bc2"), ("bc2", "bc3"), ("bc_yes", "bc_yes_f"), ("bd1", "bd2"), ("be1", "be2")]:
        cells.append(_mx_edge(f"ef_{src}_{dst}", src, dst, style=e_flow))

    # Branching from T > tau?
    cells.append(_mx_edge("eb_yes", "bc3", "bc_yes", label="Yes", style=e_yes))
    cells.append(_mx_edge("eb_no", "bc3", "bc_no", label="No", style=e_no))

    # Parallel straight horizontal arrows into sink (exact entryY matching row centers, ZERO overlap!)
    sink_targets = [
        ("ba1", 0.0508),
        ("bb2", 0.1823),
        ("bc_yes_f", 0.3120),
        ("bc_no", 0.4211),
        ("bd2", 0.5508),
        ("bf1", 0.6823),
        ("bo1", 0.8139),
        ("be2", 0.9474),
    ]
    for src, ey in sink_targets:
        st = f"edgeStyle=none;exitX=1;exitY=0.5;entryX=0;entryY={ey};strokeColor=#334155;strokeWidth=1.5;endArrow=block;endFill=1;"
        cells.append(_mx_edge(f"es_{src}", src, "sink", style=st))

    out_drawio = DRAWIO_DIR / "fig2_shot_budget_policies.drawio"
    out_drawio.write_text(_wrap_drawio("FixedShotPolicies", 1120, 616, cells), encoding="utf-8")
    return out_drawio


def export_drawio_to_svg_and_png(drawio_path: Path, stem: str) -> tuple[Path, Path]:
    svg_path = FIG_DIR / f"{stem}.svg"
    png_path = FIG_DIR / f"{stem}.png"
    subprocess.check_call(
        [str(DRAWIO_EXE), "--export", "--format", "svg", "--border", "12", "--output", str(svg_path), str(drawio_path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=60,
    )
    subprocess.check_call(
        [str(DRAWIO_EXE), "--export", "--format", "png", "--scale", "3", "--border", "12", "--output", str(png_path), str(drawio_path)],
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
