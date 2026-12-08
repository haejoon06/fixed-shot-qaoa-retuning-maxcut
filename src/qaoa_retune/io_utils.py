"""Atomic I/O, deterministic seed derivation, hashing, and environment utilities."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize *obj* canonically to UTF-8 JSON bytes for stable hashing."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def config_sha256(obj: Any) -> str:
    """Return hex SHA-256 of canonical JSON representation of *obj*."""
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def file_sha256(path: Path) -> str:
    """Return hex SHA-256 of file contents."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_json(path: Path, payload: Any, indent: int | None = 2) -> None:
    """Write JSON atomically using temp file, flush, fsync, and os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    data = json.dumps(payload, indent=indent, sort_keys=True, ensure_ascii=True)
    with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)


def atomic_write_text(path: Path, text: str) -> None:
    """Write UTF-8 text atomically using temp file, flush, fsync, and os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    with tmp_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)


def read_json_safe(path: Path) -> Any | None:
    """Read and parse JSON if valid, returning None on missing or corrupt file."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def cleanup_orphan_temps(directory: Path) -> int:
    """Remove any leftover `.tmp.*` files under *directory* after an abrupt crash."""
    directory = Path(directory)
    if not directory.exists():
        return 0
    removed = 0
    for tmp in directory.rglob("*.tmp.*"):
        if tmp.is_file():
            try:
                tmp.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def derive_seed(*parts: Any) -> int:
    """Derive a deterministic 63-bit integer seed from arbitrary hashable stream parts."""
    h = hashlib.blake2b(digest_size=8)
    for part in parts:
        token = str(part).encode("utf-8")
        h.update(len(token).to_bytes(4, "little"))
        h.update(token)
    return int.from_bytes(h.digest(), "little") & ((1 << 63) - 1)


def get_environment_info() -> dict[str, Any]:
    """Collect workstation hardware, OS, CUDA, and package version metadata."""
    import importlib

    info: dict[str, Any] = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "python_version": sys.version,
        "python_executable": sys.executable,
        "cpu_logical_count": os.cpu_count(),
    }

    # RAM & CPU details on Windows / cross-platform
    try:
        if os.name == "nt":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            info["ram_total_gb"] = round(stat.ullTotalPhys / (1024**3), 2)
    except Exception as exc:
        info["ram_error"] = repr(exc)

    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,name,memory.total,driver_version", "--format=csv,noheader"],
            text=True,
            stderr=subprocess.STDOUT,
            timeout=10,
        )
        gpus = []
        for line in out.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 4:
                gpus.append({
                    "index": int(parts[0]),
                    "name": parts[1],
                    "memory_total": parts[2],
                    "driver_version": parts[3],
                })
        info["nvidia_gpus"] = gpus
    except Exception as exc:
        info["nvidia_smi_error"] = repr(exc)

    packages = {}
    for pkg in ("numpy", "scipy", "networkx", "numba", "torch", "qiskit", "qiskit_aer", "pennylane", "matplotlib", "pandas", "seaborn"):
        try:
            mod = importlib.import_module(pkg)
            packages[pkg] = getattr(mod, "__version__", "installed")
        except Exception:
            packages[pkg] = None
    info["packages"] = packages

    try:
        import torch

        info["torch_cuda_available"] = bool(torch.cuda.is_available())
        info["torch_cuda_device_count"] = int(torch.cuda.device_count()) if torch.cuda.is_available() else 0
        info["torch_cuda_devices"] = (
            [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]
            if torch.cuda.is_available()
            else []
        )
    except Exception as exc:
        info["torch_error"] = repr(exc)

    try:
        from qiskit_aer import AerSimulator

        sim = AerSimulator()
        info["qiskit_aer_devices"] = list(sim.available_devices())
    except Exception as exc:
        info["qiskit_aer_error"] = repr(exc)

    return info
