"""Graph generation, isomorphism deduplication, weight shift sampling, and exact MaxCut solver."""

from __future__ import annotations

import math
import time
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
from numba import njit

from .io_utils import atomic_write_json, config_sha256, derive_seed, read_json_safe


@dataclass(frozen=True)
class WeightedGraph:
    """Immutable weighted undirected graph instance."""

    graph_id: str
    topology_id: str
    family: str
    n_nodes: int
    split: str
    weight_dist: str
    edges: tuple[tuple[int, int], ...]
    weights: tuple[float, ...]
    seed: int
    wl_hash: str

    @property
    def num_edges(self) -> int:
        return len(self.edges)

    @property
    def total_weight(self) -> float:
        return float(sum(self.weights))

    @property
    def mean_weight(self) -> float:
        return float(np.mean(self.weights)) if self.weights else 1.0

    @property
    def rms_weight(self) -> float:
        if not self.weights:
            return 1.0
        arr = np.asarray(self.weights, dtype=np.float64)
        return float(np.sqrt(np.mean(arr * arr)))

    @property
    def weight_cv(self) -> float:
        if not self.weights:
            return 0.0
        arr = np.asarray(self.weights, dtype=np.float64)
        mu = float(np.mean(arr))
        if mu <= 0.0:
            return 0.0
        return float(np.std(arr, ddof=1) / mu) if len(arr) > 1 else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "graph_id": self.graph_id,
            "topology_id": self.topology_id,
            "family": self.family,
            "n_nodes": self.n_nodes,
            "split": self.split,
            "weight_dist": self.weight_dist,
            "edges": [list(e) for e in self.edges],
            "weights": list(self.weights),
            "seed": self.seed,
            "wl_hash": self.wl_hash,
            "weight_mean": self.mean_weight,
            "weight_cv": self.weight_cv,
            "total_weight": self.total_weight,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WeightedGraph":
        return cls(
            graph_id=str(data["graph_id"]),
            topology_id=str(data["topology_id"]),
            family=str(data["family"]),
            n_nodes=int(data["n_nodes"]),
            split=str(data["split"]),
            weight_dist=str(data["weight_dist"]),
            edges=tuple((int(u), int(v)) for u, v in data["edges"]),
            weights=tuple(float(w) for w in data["weights"]),
            seed=int(data["seed"]),
            wl_hash=str(data["wl_hash"]),
        )


@dataclass(frozen=True)
class ExactOptimum:
    """Exact MaxCut optimum and reduced-space degeneracy metadata (kept separate from policies)."""

    graph_id: str
    topology_id: str
    n_nodes: int
    optimal_cut: float
    num_optimal_reduced: int
    reduced_space_size: int
    uniform_single_hit_prob: float
    example_optimal_bitstring: int
    enumeration_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ExactOptimum":
        return cls(
            graph_id=str(data["graph_id"]),
            topology_id=str(data["topology_id"]),
            n_nodes=int(data["n_nodes"]),
            optimal_cut=float(data["optimal_cut"]),
            num_optimal_reduced=int(data["num_optimal_reduced"]),
            reduced_space_size=int(data["reduced_space_size"]),
            uniform_single_hit_prob=float(data["uniform_single_hit_prob"]),
            example_optimal_bitstring=int(data["example_optimal_bitstring"]),
            enumeration_seconds=float(data["enumeration_seconds"]),
        )


@njit(cache=True)
def _compute_cuts_reduced_numba(n_nodes: int, u_arr: np.ndarray, v_arr: np.ndarray, w_arr: np.ndarray) -> np.ndarray:
    """Compute exact MaxCut values for bitstrings with bit 0 fixed to 0: z = 2*idx."""
    half = 1 << (n_nodes - 1)
    cuts = np.zeros(half, dtype=np.float64)
    m = len(u_arr)
    for e in range(m):
        u = u_arr[e]
        v = v_arr[e]
        w = w_arr[e]
        if u == 0:
            # bit 0 is always 0, so cut iff bit v is 1 -> bit (v-1) of idx is 1
            mask = 1 << (v - 1)
            for idx in range(half):
                if (idx & mask) != 0:
                    cuts[idx] += w
        elif v == 0:
            mask = 1 << (u - 1)
            for idx in range(half):
                if (idx & mask) != 0:
                    cuts[idx] += w
        else:
            mu = 1 << (u - 1)
            mv = 1 << (v - 1)
            for idx in range(half):
                bu = 1 if (idx & mu) != 0 else 0
                bv = 1 if (idx & mv) != 0 else 0
                if bu != bv:
                    cuts[idx] += w
    return cuts


def compute_cut_values_reduced(
    n_nodes: int,
    edges: tuple[tuple[int, int], ...] | list[tuple[int, int]],
    weights: tuple[float, ...] | list[float],
) -> np.ndarray:
    """Compute exact MaxCut values on the complement-reduced space (bit 0 = 0, size 2^(n-1))."""
    if n_nodes < 2:
        raise ValueError("n_nodes must be >= 2")
    u_arr = np.array([min(u, v) for u, v in edges], dtype=np.int64)
    v_arr = np.array([max(u, v) for u, v in edges], dtype=np.int64)
    w_arr = np.array(weights, dtype=np.float64)
    return _compute_cuts_reduced_numba(n_nodes, u_arr, v_arr, w_arr)


def compute_full_cut_vector(
    n_nodes: int,
    edges: tuple[tuple[int, int], ...] | list[tuple[int, int]],
    weights: tuple[float, ...] | list[float],
) -> np.ndarray:
    """Compute exact MaxCut vector of length 2^n using complement symmetry C(z) == C(~z)."""
    reduced = compute_cut_values_reduced(n_nodes, edges, weights)
    full = np.empty(1 << n_nodes, dtype=np.float64)
    # idx in reduced corresponds to bit 0 = 0, i.e., z = 2 * idx (even indices)
    full[0::2] = reduced
    # complement of z = 2*idx has bit 0 = 1 and bits 1..n-1 flipped: index ((1<<n) - 1) - 2*idx
    full[1::2] = reduced[::-1]
    return full


def evaluate_bitstrings_cut(
    bitstrings: np.ndarray,
    edges: tuple[tuple[int, int], ...] | list[tuple[int, int]],
    weights: tuple[float, ...] | list[float],
) -> np.ndarray:
    """Evaluate original-weight MaxCut C_G(z) for a 1D array of integer bitstrings."""
    bs = np.asarray(bitstrings, dtype=np.int64)
    cuts = np.zeros(bs.shape, dtype=np.float64)
    for (u, v), w in zip(edges, weights):
        bu = (bs >> u) & 1
        bv = (bs >> v) & 1
        cuts += w * (bu != bv)
    return cuts


def solve_exact_maxcut(graph: WeightedGraph, tol: float = 1e-9) -> ExactOptimum:
    """Enumerate all 2^(n-1) reduced partitions to find C_G* and optimal degeneracy k."""
    t0 = time.perf_counter()
    reduced = compute_cut_values_reduced(graph.n_nodes, graph.edges, graph.weights)
    opt_val = float(np.max(reduced)) if reduced.size else 0.0
    is_opt = reduced >= (opt_val - tol)
    k = int(np.sum(is_opt))
    first_idx = int(np.argmax(is_opt))
    example_z = first_idx << 1  # bit 0 is 0
    reduced_size = int(reduced.size)
    q = float(k / reduced_size)
    elapsed = time.perf_counter() - t0
    return ExactOptimum(
        graph_id=graph.graph_id,
        topology_id=graph.topology_id,
        n_nodes=graph.n_nodes,
        optimal_cut=opt_val,
        num_optimal_reduced=k,
        reduced_space_size=reduced_size,
        uniform_single_hit_prob=q,
        example_optimal_bitstring=example_z,
        enumeration_seconds=elapsed,
    )


def exact_uniform_hit_prob(k: int, n_nodes: int, shots: int) -> float:
    """Exact probability 1 - (1 - k / 2^(n-1))^B of hitting an optimum in B uniform draws."""
    if shots <= 0 or k <= 0:
        return 0.0
    reduced_size = 1 << (n_nodes - 1)
    if k >= reduced_size:
        return 1.0
    q = k / reduced_size
    return float(-math.expm1(shots * math.log1p(-q)))


def to_networkx(n_nodes: int, edges: tuple[tuple[int, int], ...] | list[tuple[int, int]]) -> nx.Graph:
    """Construct an unweighted NetworkX graph from sorted edges."""
    g = nx.Graph()
    g.add_nodes_from(range(n_nodes))
    g.add_edges_from(edges)
    return g


def _is_duplicate_topology(
    candidate: nx.Graph,
    wl_hash: str,
    buckets: dict[str, list[nx.Graph]],
) -> bool:
    for existing in buckets.get(wl_hash, ()):
        if nx.is_isomorphic(candidate, existing):
            return True
    return False


def generate_unique_topologies(
    n_nodes: int,
    count: int,
    seed: int,
    degree: int = 3,
    existing_topologies: list[tuple[str, nx.Graph]] | None = None,
    id_prefix: str = "topo",
) -> list[dict[str, Any]]:
    """Generate simple, connected, d-regular graphs deduplicated up to graph isomorphism."""
    buckets: dict[str, list[nx.Graph]] = {}
    if existing_topologies:
        for wl, g in existing_topologies:
            buckets.setdefault(wl, []).append(g)

    rng = np.random.default_rng(seed)
    results: list[dict[str, Any]] = []
    attempts = 0
    max_attempts = max(200, count * 200)

    while len(results) < count and attempts < max_attempts:
        attempts += 1
        cand_seed = int(rng.integers(1, (1 << 31) - 1))
        g = nx.random_regular_graph(degree, n_nodes, seed=cand_seed)
        if not nx.is_connected(g):
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            wl = nx.weisfeiler_lehman_graph_hash(g, iterations=4)
        if _is_duplicate_topology(g, wl, buckets):
            continue
        buckets.setdefault(wl, []).append(g)
        edges = tuple(sorted((min(u, v), max(u, v)) for u, v in g.edges()))
        idx = len(results)
        results.append({
            "topology_id": f"{id_prefix}_n{n_nodes}_{idx:04d}",
            "n_nodes": n_nodes,
            "degree": degree,
            "family": f"connected_{degree}_regular",
            "edges": edges,
            "wl_hash": wl,
            "topo_seed": cand_seed,
            "nx_graph": g,
        })

    if len(results) < count:
        raise RuntimeError(
            f"Could only generate {len(results)}/{count} unique {degree}-regular topologies of size {n_nodes} in {max_attempts} attempts"
        )
    return results


def sample_weights(num_edges: int, dist_name: str, seed: int) -> tuple[float, ...]:
    """Sample positive edge weights for source or target_shift distributions."""
    rng = np.random.default_rng(seed)
    if dist_name == "source":
        vals = rng.integers(1, 6, size=num_edges)
        return tuple(float(x) for x in vals)
    if dist_name == "target_shift":
        vals = rng.choice(np.array([1.0, 9.0], dtype=np.float64), size=num_edges, p=[0.75, 0.25])
        return tuple(float(x) for x in vals)
    if dist_name == "heavy_tail_shift":
        # Bimodal shift with exact theoretical mean 3.0 (0.90*0.5 + 0.10*25.5 = 3.0), RMS ~ 8.08, CV ~ 2.50
        vals = rng.choice(np.array([0.5, 25.5], dtype=np.float64), size=num_edges, p=[0.90, 0.10])
        return tuple(float(x) for x in vals)
    if dist_name == "scale_and_heavy_shift":
        # Combined scale + heavy-tail lognormal shift: exp(N(1.5, 1.1))
        vals = np.round(np.exp(rng.normal(loc=1.5, scale=1.1, size=num_edges)), 4)
        vals = np.maximum(vals, 0.01)
        return tuple(float(x) for x in vals)
    if dist_name == "unit":
        return tuple(1.0 for _ in range(num_edges))
    raise ValueError(f"Unknown weight distribution: {dist_name!r}")


def build_stage_dataset(
    stage_name: str,
    stage_cfg: dict[str, Any],
    data_dir: Path,
    resume: bool = True,
) -> tuple[list[WeightedGraph], dict[str, ExactOptimum]]:
    """Build or load stage graph manifest and separate exact-optima table atomically."""
    data_dir = Path(data_dir)
    manifest_path = data_dir / f"{stage_name}_manifest.json"
    optima_path = data_dir / f"{stage_name}_exact_optima.json"
    ds_spec = {
        "stage_name": stage_name,
        "dataset": stage_cfg["dataset"],
    }
    ds_hash = config_sha256(ds_spec)

    if resume and manifest_path.exists() and optima_path.exists():
        manifest_data = read_json_safe(manifest_path)
        optima_data = read_json_safe(optima_path)
        if (
            isinstance(manifest_data, dict)
            and isinstance(optima_data, dict)
            and manifest_data.get("dataset_hash") == ds_hash
            and optima_data.get("dataset_hash") == ds_hash
        ):
            graphs = [WeightedGraph.from_dict(g) for g in manifest_data["graphs"]]
            optima = {k: ExactOptimum.from_dict(v) for k, v in optima_data["optima"].items()}
            return graphs, optima

    master_seed = int(stage_cfg["dataset"]["master_seed"])
    sizes = [int(s) for s in stage_cfg["dataset"]["sizes"]]
    splits_cfg = stage_cfg["dataset"]["splits"]
    existing_by_size: dict[int, list[tuple[str, nx.Graph]]] = {n: [] for n in sizes}
    graphs: list[WeightedGraph] = []

    for n in sizes:
        for split_name in ("train", "validation", "test"):
            scfg = splits_cfg.get(split_name)
            if not scfg:
                continue
            count = int(scfg["count_per_size"])
            if count <= 0:
                continue
            dists = list(scfg["weight_dists"])
            topo_seed = derive_seed(master_seed, stage_name, "topo", n, split_name)
            topos = generate_unique_topologies(
                n_nodes=n,
                count=count,
                seed=topo_seed,
                degree=3,
                existing_topologies=existing_by_size[n],
                id_prefix=f"{stage_name}_{split_name}",
            )
            for t in topos:
                existing_by_size[n].append((t["wl_hash"], t["nx_graph"]))
                for dist_name in dists:
                    w_seed = derive_seed(master_seed, stage_name, "weights", t["topology_id"], dist_name)
                    weights = sample_weights(len(t["edges"]), dist_name, w_seed)
                    gid = f"{t['topology_id']}__{dist_name}"
                    graphs.append(
                        WeightedGraph(
                            graph_id=gid,
                            topology_id=t["topology_id"],
                            family=t["family"],
                            n_nodes=n,
                            split=split_name,
                            weight_dist=dist_name,
                            edges=t["edges"],
                            weights=weights,
                            seed=w_seed,
                            wl_hash=t["wl_hash"],
                        )
                    )

    optima: dict[str, ExactOptimum] = {}
    for g in graphs:
        optima[g.graph_id] = solve_exact_maxcut(g)

    manifest_payload = {
        "stage_name": stage_name,
        "dataset_hash": ds_hash,
        "num_graphs": len(graphs),
        "graphs": [g.to_dict() for g in graphs],
    }
    optima_payload = {
        "stage_name": stage_name,
        "dataset_hash": ds_hash,
        "num_graphs": len(optima),
        "optima": {gid: opt.to_dict() for gid, opt in optima.items()},
    }
    atomic_write_json(manifest_path, manifest_payload)
    atomic_write_json(optima_path, optima_payload)
    return graphs, optima
