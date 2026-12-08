"""Standalone analysis script to re-audit checkpoints and regenerate tables/figures offline."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from qaoa_retune.analysis import run_stage_analysis
from qaoa_retune.graphs import ExactOptimum
from qaoa_retune.io_utils import read_json_safe


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze completed/partial Article 13 checkpoints.")
    parser.add_argument("--stage", required=True, choices=["smoke", "pilot", "pilot_n20", "confirmation", "sensitivity"])
    args = parser.parse_args()

    stage = args.stage
    optima_raw = json.loads((ROOT / "data" / "graphs" / f"{stage}_exact_optima.json").read_text(encoding="utf-8"))
    optima = {k: ExactOptimum.from_dict(v) for k, v in optima_raw["optima"].items()}
    bank_data = json.loads((ROOT / "state" / f"{stage}_angle_bank.json").read_text(encoding="utf-8"))
    locked_val = json.loads((ROOT / "state" / f"{stage}_locked_validation.json").read_text(encoding="utf-8"))["regimes"]

    ckpt_dir = ROOT / "runs" / stage / "test_checkpoints"
    records = []
    for p in sorted(ckpt_dir.glob("*.json")):
        data = read_json_safe(p)
        if isinstance(data, dict) and data.get("status") == "OK":
            records.append(data)

    if not records:
        raise RuntimeError(f"No completed test checkpoints found in {ckpt_dir}")

    report = run_stage_analysis(
        stage,
        records,
        optima,
        bank_data,
        locked_val,
        ROOT / "artifacts" / "tables" / stage,
        ROOT / "artifacts" / "figures" / stage,
        ROOT / "reports",
    )
    print(json.dumps({"stage": stage, "total_test_runs": report["total_test_runs"], "shot_conservation": report["shot_conservation_all_quantum_ok"]}, indent=2))


if __name__ == "__main__":
    main()
