"""Crash-resilient hybrid multi-GPU + multi-CPU parallel task executor."""

from __future__ import annotations

import multiprocessing as mp
import os
import queue
import time
from pathlib import Path
from typing import Any

import torch

from .io_utils import atomic_write_json, cleanup_orphan_temps, read_json_safe
from .policies import run_policy_task
from .simulator import QAOASimulator

_WORKER_SIM: QAOASimulator | None = None


def _init_worker(device_str: str, cpu_threads: int) -> None:
    """Initialize per-process PyTorch device and thread count once on spawn."""
    global _WORKER_SIM
    os.environ["OMP_NUM_THREADS"] = str(cpu_threads)
    os.environ["MKL_NUM_THREADS"] = str(cpu_threads)
    try:
        torch.set_num_threads(cpu_threads)
    except RuntimeError:
        pass
    if device_str.startswith("cuda:"):
        idx = int(device_str.split(":")[1])
        torch.cuda.set_device(idx)
    _WORKER_SIM = QAOASimulator(device=device_str)


def _worker_loop(
    task_queue: mp.Queue,
    result_queue: mp.Queue,
    device_str: str,
    cpu_threads: int,
    checkpoints_dir: str,
) -> None:
    """Worker loop pulling tasks, running them, and writing atomic checkpoints before ack."""
    _init_worker(device_str, cpu_threads)
    assert _WORKER_SIM is not None
    ckpt_root = Path(checkpoints_dir)

    while True:
        try:
            task = task_queue.get(timeout=0.5)
        except queue.Empty:
            continue
        if task is None:
            break

        run_key = str(task["run_key"])
        ckpt_path = ckpt_root / f"{run_key}.json"
        t0 = time.perf_counter()
        try:
            result = run_policy_task(task, _WORKER_SIM)
            atomic_write_json(ckpt_path, result, indent=None)
            dt = time.perf_counter() - t0
            result_queue.put(("OK", run_key, device_str, dt, None))
        except Exception as exc:
            import traceback

            result_queue.put(("ERR", run_key, device_str, time.perf_counter() - t0, traceback.format_exc() + repr(exc)))


def _detect_devices(backend: str, n_nodes: int, cpu_workers: int | None) -> list[tuple[str, int]]:
    """Select optimal worker pool (device_str, torch_threads) for the host PC and qubit size."""
    cuda_count = torch.cuda.device_count() if torch.cuda.is_available() else 0
    logical = os.cpu_count() or 8
    phys_guess = max(2, logical // 2)  # 16 physical cores on Threadripper PRO 5955WX

    if backend == "gpu":
        if cuda_count == 0:
            raise RuntimeError("GPU backend requested but torch.cuda.is_available() is False")
        return [(f"cuda:{i}", 2) for i in range(cuda_count)]

    if backend == "cpu":
        n_cpu = cpu_workers if cpu_workers is not None else max(2, phys_guess - 2)
        return [("cpu", 1) for _ in range(n_cpu)]

    if backend == "hybrid":
        if n_nodes <= 12:
            # At n=12 CPU statevector eval (2.0 ms) beats CUDA launch overhead (4.7 ms)
            n_cpu = cpu_workers if cpu_workers is not None else max(2, phys_guess - 2)
            return [("cpu", 1) for _ in range(n_cpu)]
        if n_nodes <= 16:
            # Use BOTH RTX 3080 Ti GPUs + parallel Threadripper CPU workers simultaneously!
            workers: list[tuple[str, int]] = [(f"cuda:{i}", 2) for i in range(cuda_count)]
            n_cpu = cpu_workers if cpu_workers is not None else max(2, phys_guess - 6)
            workers.extend(("cpu", 1) for _ in range(n_cpu))
            return workers
        # At n >= 20, GPUs are >13x faster per eval than CPU: dedicate both RTX 3080 Ti cards
        if cuda_count > 0:
            return [(f"cuda:{i}", 2) for i in range(cuda_count)]
        n_cpu = cpu_workers if cpu_workers is not None else max(2, phys_guess - 2)
        return [("cpu", 1) for _ in range(n_cpu)]

    raise ValueError(f"Unknown backend: {backend!r}")


def load_completed_checkpoints(
    tasks: list[dict[str, Any]],
    checkpoints_dir: Path,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Scan existing atomic checkpoints matching expected config_hash; return (done_map, pending_tasks)."""
    checkpoints_dir = Path(checkpoints_dir)
    checkpoints_dir.mkdir(parents=True, exist_ok=True)
    cleanup_orphan_temps(checkpoints_dir)

    done: dict[str, dict[str, Any]] = {}
    pending: list[dict[str, Any]] = []
    for task in tasks:
        rk = str(task["run_key"])
        ckpt = checkpoints_dir / f"{rk}.json"
        if ckpt.exists():
            data = read_json_safe(ckpt)
            if (
                isinstance(data, dict)
                and data.get("status") == "OK"
                and data.get("config_hash") == task.get("config_hash")
                and int(data.get("budget", -1)) == int(task.get("budget", -2))
            ):
                done[rk] = data
                continue
        pending.append(task)
    return done, pending


def execute_tasks_resumable(
    tasks: list[dict[str, Any]],
    checkpoints_dir: Path,
    progress_path: Path | None = None,
    stage_label: str = "run",
    backend: str = "hybrid",
    cpu_workers: int | None = None,
    resume: bool = True,
) -> list[dict[str, Any]]:
    """Run all *tasks* with atomic per-run checkpointing and hybrid multi-GPU/CPU parallelism."""
    checkpoints_dir = Path(checkpoints_dir)
    checkpoints_dir.mkdir(parents=True, exist_ok=True)
    cleanup_orphan_temps(checkpoints_dir)

    if resume:
        done_map, pending = load_completed_checkpoints(tasks, checkpoints_dir)
    else:
        done_map = {}
        pending = list(tasks)

    total_tasks = len(tasks)
    if progress_path is not None:
        atomic_write_json(
            progress_path,
            {
                "stage": stage_label,
                "status": "RUNNING" if pending else "COMPLETE",
                "total_tasks": total_tasks,
                "completed_tasks": len(done_map),
                "pending_tasks": len(pending),
                "backend": backend,
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            },
        )

    if not pending:
        return [done_map[str(t["run_key"])] for t in tasks]

    # Group pending tasks by n_nodes so each size uses optimal hardware topology
    by_size: dict[int, list[dict[str, Any]]] = {}
    for t in pending:
        by_size.setdefault(int(t["graph"]["n_nodes"]), []).append(t)

    t_start = time.perf_counter()
    completed_now = 0
    total_pending = len(pending)
    device_counts: dict[str, int] = {}
    ctx = mp.get_context("spawn")

    for n_nodes, size_tasks in sorted(by_size.items()):
        # Small task batches don't need full pool startup overhead
        worker_specs = _detect_devices(backend, n_nodes, cpu_workers)
        if len(size_tasks) < len(worker_specs):
            worker_specs = worker_specs[: max(1, len(size_tasks))]

        if len(worker_specs) == 1 and len(size_tasks) <= 4:
            # Fast inline execution for tiny smoke slices
            dev_str, thr = worker_specs[0]
            sim = QAOASimulator(device=dev_str)
            for t in size_tasks:
                rk = str(t["run_key"])
                res = run_policy_task(t, sim)
                atomic_write_json(checkpoints_dir / f"{rk}.json", res, indent=None)
                done_map[rk] = res
                completed_now += 1
                device_counts[dev_str] = device_counts.get(dev_str, 0) + 1
            continue

        task_q: mp.Queue = ctx.Queue()
        res_q: mp.Queue = ctx.Queue()
        for t in size_tasks:
            task_q.put(t)
        for _ in worker_specs:
            task_q.put(None)

        procs: list[mp.Process] = []
        for dev_str, thr in worker_specs:
            p = ctx.Process(
                target=_worker_loop,
                args=(task_q, res_q, dev_str, thr, str(checkpoints_dir)),
            )
            p.start()
            procs.append(p)

        finished_size = 0
        errors: list[str] = []
        last_progress_write = time.perf_counter()

        try:
            while finished_size < len(size_tasks):
                try:
                    status, rk, dev_str, dt, err = res_q.get(timeout=1.0)
                except queue.Empty:
                    if not any(p.is_alive() for p in procs) and res_q.empty():
                        raise RuntimeError("All worker processes exited unexpectedly before finishing tasks.")
                    continue

                finished_size += 1
                if status != "OK":
                    errors.append(f"Task {rk} on {dev_str} failed:\n{err}")
                else:
                    completed_now += 1
                    device_counts[dev_str] = device_counts.get(dev_str, 0) + 1
                    loaded = read_json_safe(checkpoints_dir / f"{rk}.json")
                    if loaded is not None:
                        done_map[rk] = loaded

                now = time.perf_counter()
                if progress_path is not None and (now - last_progress_write >= 2.0 or finished_size == len(size_tasks)):
                    elapsed = now - t_start
                    rate = completed_now / elapsed if elapsed > 0 else 0.0
                    rem = total_pending - completed_now
                    eta = rem / rate if rate > 0 else None
                    atomic_write_json(
                        progress_path,
                        {
                            "stage": stage_label,
                            "status": "RUNNING",
                            "total_tasks": total_tasks,
                            "completed_tasks": len(done_map),
                            "pending_tasks": rem,
                            "completed_this_session": completed_now,
                            "elapsed_seconds": round(elapsed, 2),
                            "eta_seconds": round(eta, 1) if eta is not None else None,
                            "workers": [w[0] for w in worker_specs],
                            "device_completed_counts": device_counts,
                            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                        },
                    )
                    last_progress_write = now
        finally:
            for p in procs:
                p.join(timeout=10)
                if p.is_alive():
                    p.terminate()

        if errors:
            raise RuntimeError("\n\n".join(errors[:3]))

    if progress_path is not None:
        atomic_write_json(
            progress_path,
            {
                "stage": stage_label,
                "status": "COMPLETE",
                "total_tasks": total_tasks,
                "completed_tasks": len(done_map),
                "pending_tasks": 0,
                "completed_this_session": completed_now,
                "elapsed_seconds": round(time.perf_counter() - t_start, 2),
                "device_completed_counts": device_counts,
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            },
        )

    return [done_map[str(t["run_key"])] for t in tasks]
