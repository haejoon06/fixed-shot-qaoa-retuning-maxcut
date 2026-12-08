"""QAOA statevector simulator (PyTorch CPU/CUDA) and Qiskit independent reference."""

from __future__ import annotations

import math
from collections import OrderedDict
from typing import Sequence

import numpy as np
import torch

from .graphs import WeightedGraph, compute_full_cut_vector, evaluate_bitstrings_cut


def scale_graph_cuts(cuts: np.ndarray, graph: WeightedGraph, scale_mode: str) -> np.ndarray:
    """Apply weight scaling convention to the diagonal cost operator vector."""
    if scale_mode == "mean":
        factor = graph.mean_weight
    elif scale_mode == "rms":
        factor = graph.rms_weight
    elif scale_mode == "none":
        factor = 1.0
    else:
        raise ValueError(f"Unknown scale_mode: {scale_mode!r}")
    if factor <= 0.0:
        return cuts
    return cuts / factor


class QAOASimulator:
    """Exact statevector QAOA simulator with finite-shot sequential sampling.

    Conventions (Research Plan Section 2):
    - Initial state: |+>^{otimes n}
    - Per layer l: exp(-i * gamma_l * C_tilde) then exp(-i * beta_l * sum_q X_q)
    - Measurement returns integer bitstrings in [0, 2^n - 1] and original-weight cuts.
    """

    def __init__(
        self,
        device: str = "cpu",
        max_graph_cache: int = 128,
        max_prob_cache: int = 256,
    ) -> None:
        self.device_str = device
        self.device = torch.device(device)
        self.max_graph_cache = max_graph_cache
        self.max_prob_cache = max_prob_cache
        self._graph_cache: OrderedDict[tuple[str, str], tuple[np.ndarray, torch.Tensor]] = OrderedDict()
        self._prob_cache: OrderedDict[tuple[str, str, tuple[float, ...], tuple[float, ...]], np.ndarray] = OrderedDict()

    def _get_graph_tensors(self, graph: WeightedGraph, scale_mode: str) -> tuple[np.ndarray, torch.Tensor]:
        key = (graph.graph_id, scale_mode)
        if key in self._graph_cache:
            self._graph_cache.move_to_end(key)
            return self._graph_cache[key]

        cuts_np = compute_full_cut_vector(graph.n_nodes, graph.edges, graph.weights)
        scaled_np = scale_graph_cuts(cuts_np, graph, scale_mode)
        scaled_t = torch.tensor(scaled_np, dtype=torch.float64, device=self.device)
        self._graph_cache[key] = (cuts_np, scaled_t)
        if len(self._graph_cache) > self.max_graph_cache:
            self._graph_cache.popitem(last=False)
        return cuts_np, scaled_t

    @torch.inference_mode()
    def statevector_probabilities(
        self,
        graph: WeightedGraph,
        gammas: Sequence[float],
        betas: Sequence[float],
        scale_mode: str = "mean",
    ) -> np.ndarray:
        """Compute ideal statevector measurement probabilities (float64, sums to 1.0)."""
        if len(gammas) != len(betas):
            raise ValueError("gammas and betas must have identical length")
        g_key = tuple(round(float(x), 12) for x in gammas)
        b_key = tuple(round(float(x), 12) for x in betas)
        cache_key = (graph.graph_id, scale_mode, g_key, b_key)
        if cache_key in self._prob_cache:
            self._prob_cache.move_to_end(cache_key)
            return self._prob_cache[cache_key]

        n = graph.n_nodes
        dim = 1 << n
        _, scaled_t = self._get_graph_tensors(graph, scale_mode)

        psi = torch.full((dim,), 1.0 / math.sqrt(dim), dtype=torch.complex128, device=self.device)
        for gamma, beta in zip(gammas, betas):
            g = float(gamma)
            b = float(beta)
            if g != 0.0:
                phase = torch.exp((-1j * g) * scaled_t)
                psi = psi * phase
            if b != 0.0:
                c = math.cos(b)
                s = -1j * math.sin(b)
                for q in range(n):
                    psi_v = psi.view(-1, 2, 1 << q)
                    a0 = psi_v[:, 0, :]
                    a1 = psi_v[:, 1, :]
                    psi = torch.stack((c * a0 + s * a1, s * a0 + c * a1), dim=1).reshape(dim)

        probs_t = psi.real * psi.real + psi.imag * psi.imag
        probs = probs_t.detach().cpu().numpy().astype(np.float64, copy=False)
        probs = np.maximum(probs, 0.0)
        total = float(probs.sum())
        if total <= 0.0 or not math.isfinite(total):
            raise RuntimeError(f"Invalid probability norm {total} on {graph.graph_id}")
        probs /= total

        self._prob_cache[cache_key] = probs
        if len(self._prob_cache) > self.max_prob_cache:
            self._prob_cache.popitem(last=False)
        return probs

    def exact_expectation(
        self,
        graph: WeightedGraph,
        gammas: Sequence[float],
        betas: Sequence[float],
        scale_mode: str = "mean",
    ) -> float:
        """Exact expected MaxCut E[C_G(z)] (for offline bank calibration & unit tests only)."""
        cuts_np, _ = self._get_graph_tensors(graph, scale_mode)
        probs = self.statevector_probabilities(graph, gammas, betas, scale_mode=scale_mode)
        return float(np.dot(probs, cuts_np))

    @torch.inference_mode()
    def batched_exact_expectations(
        self,
        graphs: Sequence[WeightedGraph],
        angles_batch: np.ndarray,
        scale_mode: str = "mean",
    ) -> np.ndarray:
        """Evaluate mean exact expectation across *graphs* for a batch of angle vectors (K, 2p)."""
        if angles_batch.ndim != 2 or angles_batch.shape[1] % 2 != 0:
            raise ValueError("angles_batch must have shape (K, 2*p)")
        k_cand = angles_batch.shape[0]
        p = angles_batch.shape[1] // 2
        if not graphs:
            return np.zeros(k_cand, dtype=np.float64)

        n = graphs[0].n_nodes
        dim = 1 << n
        cuts_stack = []
        scaled_stack = []
        for g in graphs:
            if g.n_nodes != n:
                raise ValueError("All graphs in batched_exact_expectations must share n_nodes")
            cuts_np, scaled_t = self._get_graph_tensors(g, scale_mode)
            cuts_stack.append(torch.tensor(cuts_np, dtype=torch.float64, device=self.device))
            scaled_stack.append(scaled_t)

        # Evaluate graph-by-graph across all K angle vectors simultaneously: shape (K, dim)
        mean_cuts = np.zeros(k_cand, dtype=np.float64)
        gammas_t = torch.tensor(angles_batch[:, :p], dtype=torch.float64, device=self.device)  # (K, p)
        betas_t = torch.tensor(angles_batch[:, p:], dtype=torch.float64, device=self.device)   # (K, p)

        for cuts_t, scaled_t in zip(cuts_stack, scaled_stack):
            psi = torch.full((k_cand, dim), 1.0 / math.sqrt(dim), dtype=torch.complex128, device=self.device)
            for layer in range(p):
                g_col = gammas_t[:, layer : layer + 1]  # (K, 1)
                b_col = betas_t[:, layer : layer + 1]  # (K, 1)
                psi = psi * torch.exp((-1j) * g_col * scaled_t.unsqueeze(0))
                c = torch.cos(b_col).to(torch.complex128).unsqueeze(-1)       # (K, 1, 1)
                s = (-1j * torch.sin(b_col)).to(torch.complex128).unsqueeze(-1)
                for q in range(n):
                    psi_v = psi.view(k_cand, -1, 2, 1 << q)
                    a0 = psi_v[:, :, 0, :]
                    a1 = psi_v[:, :, 1, :]
                    psi = torch.stack((c * a0 + s * a1, s * a0 + c * a1), dim=2).reshape(k_cand, dim)
            probs = psi.real * psi.real + psi.imag * psi.imag
            probs = probs / probs.sum(dim=1, keepdim=True)
            exp_g = (probs * cuts_t.unsqueeze(0)).sum(dim=1)
            mean_cuts += exp_g.detach().cpu().numpy()

        return mean_cuts / len(graphs)

    def sample_shots(
        self,
        graph: WeightedGraph,
        gammas: Sequence[float],
        betas: Sequence[float],
        shots: int,
        seed: int,
        scale_mode: str = "mean",
        readout_error: float = 0.0,
    ) -> tuple[np.ndarray, np.ndarray]:
        """Draw *shots* sequential bitstrings and return (samples, original_weight_cuts)."""
        if shots <= 0:
            return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64)

        probs = self.statevector_probabilities(graph, gammas, betas, scale_mode=scale_mode)
        cdf = np.cumsum(probs, dtype=np.float64)
        cdf[-1] = 1.0

        rng = np.random.default_rng(seed)
        u = rng.random(shots)
        samples = np.searchsorted(cdf, u, side="right").astype(np.int64)
        samples = np.minimum(samples, len(probs) - 1)

        if readout_error > 0.0:
            flips = rng.random((shots, graph.n_nodes)) < readout_error
            weights_pow2 = (1 << np.arange(graph.n_nodes, dtype=np.int64))
            flip_mask = (flips @ weights_pow2).astype(np.int64)
            samples = samples ^ flip_mask

        cuts = evaluate_bitstrings_cut(samples, graph.edges, graph.weights)
        return samples, cuts


def qiskit_reference_probabilities(
    graph: WeightedGraph,
    gammas: Sequence[float],
    betas: Sequence[float],
    scale_mode: str = "mean",
) -> np.ndarray:
    """Independent Qiskit QuantumCircuit + Statevector verification implementation."""
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Statevector

    n = graph.n_nodes
    qc = QuantumCircuit(n)
    qc.h(range(n))

    if scale_mode == "mean":
        factor = graph.mean_weight
    elif scale_mode == "rms":
        factor = graph.rms_weight
    elif scale_mode == "none":
        factor = 1.0
    else:
        raise ValueError(f"Unknown scale_mode: {scale_mode!r}")

    scaled_weights = [w / factor if factor > 0.0 else w for w in graph.weights]

    # C_G(z) = sum w_e (1 - Z_u Z_v)/2 = const - 0.5 * sum w_e Z_u Z_v
    # exp(-i * gamma * C_G) = global_phase * prod exp(+i * gamma * w_e/2 * Z_u Z_v)
    # Qiskit rzz(theta) implements exp(-i * (theta/2) * Z_u Z_v), so theta = -gamma * w_e.
    # Qiskit rx(theta) implements exp(-i * (theta/2) * X), so exp(-i * beta * X) = rx(2 * beta).
    for gamma, beta in zip(gammas, betas):
        g = float(gamma)
        b = float(beta)
        for (u, v), w_tilde in zip(graph.edges, scaled_weights):
            qc.rzz(-g * w_tilde, u, v)
        for q in range(n):
            qc.rx(2.0 * b, q)

    sv = Statevector.from_instruction(qc)
    probs = np.asarray(sv.probabilities(), dtype=np.float64)
    probs = np.maximum(probs, 0.0)
    probs /= probs.sum()
    return probs
