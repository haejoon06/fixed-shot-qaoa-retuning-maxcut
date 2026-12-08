# When Is It Worth Retuning QAOA? A Fixed-Shot Benchmark for Weighted MaxCut Under Weight Distribution Shift

Reproducible code, split-isolated graph manifests, summary CSV ledgers, exact 20-qubit per-graph QAOA oracles, vector figures (SVG + 300 DPI PNG + `draw.io` sources), CrossRef-verified bibliography, Jupyter notebooks, and manuscript deliverables for:

> **Fajri Yanuar Shiddiq Juanda\*, Kiki Ahmad Baihaqi** (2026). *When Is It Worth Retuning QAOA? A Fixed-Shot Benchmark for Weighted MaxCut Under Weight Distribution Shift*. Prepared for *Computer Physics Communications* (Elsevier).  
> \*Corresponding author: `fajriyanuar1@gmail.com` | ORCID: [0009-0007-8894-0265](https://orcid.org/0009-0007-8894-0265) / [0000-0002-2430-9235](https://orcid.org/0000-0002-2430-9235)

---

## Core Findings

Under a strict total shot budget $B = 1{,}024$ where **every purchased bitstring** (including initial probes and optimization shots) counts toward the user's running best cut $\max_{t \le B} C_G(z_t)$:

1. **Shaydulin RMS Scaling Eliminates Retuning Gain ($\le 0.032$ pp Headroom):**  
   Across all four edge-weight shift regimes (source uniform $\{1\dots 5\}$, bimodal $\{1, 9\}$, heavy-tail $\{0.5, 25.5\}$, and combined scale-plus-heavy lognormal), applying root-mean-square weight normalization ($\tilde{w} = w / \sqrt{\mathrm{mean}(w^2)}$) collapses per-graph depth-2 QAOA landscape headroom to $\le 0.032$ percentage points (pp). Consequently, the finite-shot tuning tax exceeds any recoverable gain, and direct transfer (`A_transfer`) consistently beats per-instance retuning by `0.065–0.088 pp`.
2. **When Retuning Actually Pays Off:**  
   - **Unscaled circuits (`none`) + lognormal shift:** transfer degrades to `6.100%` gap against a `0.371%` exact oracle (`+5.729 pp` headroom); fixed retuning recovers `+3.129 pp` (`95% CI [+2.353, +3.898] pp`), and a physics-informed scale probe (`C_adaptive_scale_probe`) recovers `+4.418 pp` (`95% CI [+3.580, +5.258] pp`).
   - **Mean scaling (`mean`) + heavy-tail `{0.5, 25.5}` shift:** fixed retuning and a zero-shot classical edge-weight $\mathrm{CV}(w)$ selector reduce relative gap from `1.663%` to `0.890%` (`+0.773 pp`, `95% CI [+0.510, +1.057] pp`).
3. **Why Generic Online Probing Underperforms:**  
   In the locked 20-qubit confirmation (`60` unseen topologies, `5` replicates, `10,000` bootstrap resamples under `mean` scaling on `{1, 9}`), generic $\pm 0.1\text{ rad}$ probing (`C_adaptive`) yields `-0.007 pp` (`95% CI [-0.119, +0.107] pp`) against fixed retuning (`B_retune`), is beaten by the zero-shot classical $\mathrm{CV}(w)$ selector, and suffers from mean-vs-tail inversion on `7.7%` of target runs.

---

## Repository Layout

- `src/qaoa_retune/` — Modular benchmark engine (`io_utils.py`, `graphs.py`, `simulator.py`, `ledger.py`, `bank.py`, `policies.py`, `executor.py`, `analysis.py`).
- `configs/` — Locked stage configurations (`smoke.json`, `pilot.json`, `pilot_n20.json`, `confirmation.json`, `sensitivity.json`, `scaling_shift_study.json`).
- `data/` — Deduplicated 3-regular connected graph manifests (`WL` + isomorphism verified) and exact $2^{n-1}$ optimum tables.
- `scripts/` — Hardware benchmark, unattended hybrid CPU+GPU runner, stage analyzer, figure/manuscript builders (`build_bibliography.py`, `build_article_figures.py`, `build_manuscript_acm.py`).
- `notebooks/` — Six reproducible Jupyter notebooks (`01`–`05` plus `Article13_Complete_Workflow.ipynb`).
- `tests/` — Unit and Qiskit statevector cross-validation tests (`test_core.py`).
- `artifacts/` & `reports/` — Aggregated summary CSV tables, oracle decomposition tables, bootstrap CIs, and JSON audit reports.
- `state/` — Locked angle banks, validation selections, exact 20-qubit oracle tables (`scaling_shift_study_oracles.json`), and stage completion sentinels.
- `article/` — Submission packages (including `elsevier_cpc/` for *Computer Physics Communications* and legacy `ACM_TQC` drafts), CrossRef-verified bibliography (43 refs, 2021–2026), `draw.io` architecture diagrams, and SVG / 300 DPI PNG figures.

*(Note: Raw per-run checkpoint JSON caches in `runs/` are excluded from Git via `.gitignore`; all summary tables and exact oracle ledgers needed to reproduce figures and statistical tests are included in `artifacts/`, `state/`, and `reports/`.)*

---

## Reproducibility Quickstart

```powershell
# 1. Verify Qiskit-vs-PyTorch statevector parity & CRN invariants (8 tests)
python -m pytest -v

# 2. Rebuild CrossRef-verified 2021-2026 bibliography (43 references, incl. 4 CPC & 6 ACM TQC)
python scripts/build_bibliography.py

# 3. Regenerate SVG + 300 DPI PNG figures
python scripts/build_article_figures.py

# 4. Rebuild Elsevier Computer Physics Communications submission package
python scripts/build_manuscript_elsevier_cpc.py
```

---

## Citation & License

Licensed under the [MIT License](./LICENSE). Citation metadata is provided in [CITATION.cff](./CITATION.cff) and [.zenodo.json](./.zenodo.json).
