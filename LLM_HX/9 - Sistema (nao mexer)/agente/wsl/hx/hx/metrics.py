"""Monitoramento de recursos. Preferência: números do Windows enviados pela ponte (CPU, RAM,
GPU e VRAM reais do Predator). Sem ponte: o que o Linux enxerga (psutil + nvidia-smi do WSL)."""

from __future__ import annotations

import shutil
import subprocess
import time
from typing import Any

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]

from .hostbridge import HostBridge


def _nvidia_smi() -> list[dict[str, Any]]:
    exe = shutil.which("nvidia-smi") or ("/usr/lib/wsl/lib/nvidia-smi" if shutil.which("/usr/lib/wsl/lib/nvidia-smi") else None)
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    gpus = []
    for line in out.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 4:
            def num(v: str) -> float | None:
                try:
                    return float(v)
                except ValueError:
                    return None
            gpus.append({"name": p[0], "util": num(p[1]), "vram_used_mb": num(p[2]), "vram_total_mb": num(p[3]),
                         "temp_c": num(p[4]) if len(p) > 4 else None, "power_w": num(p[5]) if len(p) > 5 else None})
    return gpus


_cache: dict[str, Any] = {"ts": 0.0, "data": {}}


def local_metrics() -> dict[str, Any]:
    if time.time() - _cache["ts"] < 2:
        return _cache["data"]
    data: dict[str, Any] = {"source": "linux", "ts": time.time()}
    if psutil:
        vm = psutil.virtual_memory()
        data.update({"cpu_percent": psutil.cpu_percent(interval=None), "cpu_count": psutil.cpu_count(),
                     "ram_used_gb": round((vm.total - vm.available) / 2**30, 2), "ram_total_gb": round(vm.total / 2**30, 2),
                     "ram_percent": vm.percent})
    data["gpus"] = _nvidia_smi()
    _cache.update(ts=time.time(), data=data)
    return data


def current_metrics(bridge: HostBridge | None) -> dict[str, Any]:
    if bridge is not None and bridge.metrics and time.time() - bridge.metrics_at < 15:
        m = dict(bridge.metrics)
        m["source"] = "windows"
        m["linux"] = local_metrics()
        return m
    return local_metrics()
