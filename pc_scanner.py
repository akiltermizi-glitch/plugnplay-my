"""Windows PC hardware specification scanner for CekGameHDD.

Inspired by onsenturk/PCSpecs and giampaolo/psutil. Uses psutil for RAM/OS
metrics and a single fast PowerShell CIM + Registry query (with CREATE_NO_WINDOW)
to retrieve CPU and all GPUs with accurate 64-bit VRAM.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
from typing import Any

import psutil

VIRTUAL_GPU_KEYWORDS = (
    "microsoft basic display",
    "parsec",
    "virtual display",
    "citrix",
    "remote desktop",
    "rdp",
    "vnc",
    "mirage",
    "spacedesk",
    "teamviewer",
)

INTEGRATED_GPU_KEYWORDS = (
    "intel(r) uhd",
    "intel uhd",
    "intel(r) hd graphics",
    "intel hd graphics",
    "intel(r) iris",
    "intel iris",
    "amd radeon(tm) graphics",
    "amd radeon graphics",
    "vega 3",
    "vega 6",
    "vega 7",
    "vega 8",
    "vega 10",
    "vega 11",
    "radeon 610m",
    "radeon 660m",
    "radeon 680m",
    "radeon 740m",
    "radeon 760m",
    "radeon 780m",
    "radeon 880m",
    "radeon 890m",
)

DISCRETE_GPU_KEYWORDS = (
    "nvidia",
    "geforce",
    "rtx",
    "gtx",
    "quadro",
    "rx ",
    "radeon rx",
    "intel(r) arc",
    "intel arc",
)


def _round_ram_gb(total_bytes: int) -> int:
    """Convert raw RAM bytes to nearest standard marketable GB (e.g. 15.8 -> 16)."""
    raw_gb = total_bytes / (1024 ** 3)
    standard_sizes = [2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    for size in standard_sizes:
        if raw_gb <= size * 1.06:
            return size
    return max(1, round(raw_gb))


def _is_virtual_gpu(name: str) -> bool:
    low = name.lower()
    return any(kw in low for kw in VIRTUAL_GPU_KEYWORDS)


def _is_discrete_gpu(name: str) -> bool:
    low = name.lower()
    if any(kw in low for kw in INTEGRATED_GPU_KEYWORDS):
        return False
    return any(kw in low for kw in DISCRETE_GPU_KEYWORDS)


def _query_windows_hardware() -> dict[str, Any]:
    """Query CPU and GPU (CIM + 64-bit Registry VRAM) in a single PowerShell call."""
    ps_script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1 Name, NumberOfCores, NumberOfLogicalProcessors
$regVram = @{}
$regPath = 'HKLM:\SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*'
Get-ItemProperty -Path $regPath | ForEach-Object {
    $desc = $_.'DriverDesc'
    $qw = $_.'HardwareInformation.qwMemorySize'
    if ($desc -and $qw -is [ValueType]) {
        $bytes = [uint64]$qw
        if (-not $regVram.ContainsKey($desc) -or $bytes -gt $regVram[$desc]) {
            $regVram[$desc] = $bytes
        }
    }
}
$gpus = @()
Get-CimInstance Win32_VideoController | ForEach-Object {
    $name = $_.Name
    if ($name) {
        $vramBytes = [uint64]0
        if ($regVram.ContainsKey($name)) {
            $vramBytes = [uint64]$regVram[$name]
        } elseif ($_.AdapterRAM) {
            $vramBytes = [uint64]$_.AdapterRAM
        }
        $vramGb = [math]::Round($vramBytes / 1GB, 1)
        $gpus += [PSCustomObject]@{
            name = $name.Trim()
            vram_gb = $vramGb
            driver = $_.DriverVersion
        }
    }
}
[PSCustomObject]@{
    cpu = [PSCustomObject]@{
        name = if ($cpu.Name) { $cpu.Name.Trim() } else { '' }
        cores = if ($cpu.NumberOfCores) { [int]$cpu.NumberOfCores } else { 0 }
        threads = if ($cpu.NumberOfLogicalProcessors) { [int]$cpu.NumberOfLogicalProcessors } else { 0 }
    }
    gpus = $gpus
} | ConvertTo-Json -Depth 4 -Compress
"""
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        capture_output=True,
        text=True,
        timeout=10,
        creationflags=creation_flags,
    )
    output = (completed.stdout or "").strip()
    if not output:
        return {}
    return json.loads(output)


def scan_pc() -> dict[str, Any]:
    """Scan local Windows PC specifications safely and return structured info."""
    mem = psutil.virtual_memory()
    ram_gb = _round_ram_gb(mem.total)
    ram_raw_gb = round(mem.total / (1024 ** 3), 1)

    os_name = f"Windows {platform.release()}"
    try:
        win_ver = platform.version()
        build_num = int(win_ver.split(".")[-1]) if win_ver else 0
        if platform.release() == "10" and build_num >= 22000:
            os_name = "Windows 11"
        os_name = f"{os_name} ({platform.machine()})"
    except Exception:
        pass

    cpu_name = platform.processor() or "Unknown CPU"
    cpu_cores = psutil.cpu_count(logical=False) or os.cpu_count() or 4
    cpu_threads = psutil.cpu_count(logical=True) or cpu_cores
    gpus: list[dict[str, Any]] = []

    if os.name == "nt":
        try:
            hw = _query_windows_hardware()
            cpu_info = hw.get("cpu") or {}
            if cpu_info.get("name"):
                cpu_name = cpu_info["name"]
            if cpu_info.get("cores"):
                cpu_cores = int(cpu_info["cores"])
            if cpu_info.get("threads"):
                cpu_threads = int(cpu_info["threads"])

            raw_gpus = hw.get("gpus") or []
            if isinstance(raw_gpus, dict):
                raw_gpus = [raw_gpus]

            seen_names: set[str] = set()
            for g in raw_gpus:
                gname = (g.get("name") or "").strip()
                if not gname or _is_virtual_gpu(gname):
                    continue
                if gname.lower() in seen_names:
                    continue
                seen_names.add(gname.lower())
                vram_val = float(g.get("vram_gb") or 0)
                # Normalize close values e.g. 7.9 -> 8, 3.9 -> 4, 11.9 -> 12
                vram_clean = int(round(vram_val)) if abs(vram_val - round(vram_val)) <= 0.25 and vram_val >= 1 else vram_val
                gpus.append({
                    "name": gname,
                    "vram_gb": vram_clean,
                    "is_discrete": _is_discrete_gpu(gname),
                    "driver": g.get("driver") or "",
                })
        except Exception:
            pass

    if not gpus:
        gpus.append({
            "name": "Standard Display Adapter",
            "vram_gb": 1,
            "is_discrete": False,
            "driver": "",
        })

    # Prioritize discrete GPU first, then higher VRAM
    gpus.sort(key=lambda g: (1 if g["is_discrete"] else 0, g["vram_gb"]), reverse=True)

    return {
        "cpu_raw": cpu_name,
        "cpu_cores": cpu_cores,
        "cpu_threads": cpu_threads,
        "ram_gb": ram_gb,
        "ram_raw_gb": ram_raw_gb,
        "os": os_name,
        "gpus": gpus,
        "primary_gpu": gpus[0],
    }
