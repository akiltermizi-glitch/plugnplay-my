"""Build compact, clean CPU and GPU benchmark JSON databases for CekGameHDD.

Fetches open-source benchmark datasets from GitHub (via jsDelivr CDN with raw
fallback) and merges curated modern desktop/laptop CPU & GPU entries so both
older and 2023-2026 hardware are represented accurately.
"""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
WEB_DATA_DIR = ROOT_DIR / "web" / "data"

GPU_URLS = [
    "https://cdn.jsdelivr.net/gh/gradedSystem/GPU_Price_Specs@main/GPU_benchmarks_v7.csv",
    "https://raw.githubusercontent.com/gradedSystem/GPU_Price_Specs/main/GPU_benchmarks_v7.csv",
]

CPU_URLS = [
    "https://cdn.jsdelivr.net/gh/felixsteinke/cpu-spec-dataset@main/dataset/benchmark-cpus.csv",
    "https://raw.githubusercontent.com/felixsteinke/cpu-spec-dataset/main/dataset/benchmark-cpus.csv",
]


def fetch_text(urls: list[str], timeout: int = 15) -> str | None:
    """Download text from the first reachable URL in the list."""
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CekGameHDD-Builder/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            print(f"[WARN] Gagal muat turun {url}: {exc}")
    return None


def estimate_gpu_vram(name: str, score: int) -> int:
    """Estimate VRAM in GB from known GPU model names when not explicitly specified."""
    low = name.lower()

    explicit_gb = re.search(r"\b(2|3|4|6|8|10|11|12|16|20|24|32|48)\s*gb\b", low)
    if explicit_gb:
        return int(explicit_gb.group(1))

    # Specific well-known models
    rules: list[tuple[str, int]] = [
        (r"rtx\s*5090", 32),
        (r"rtx\s*4090|rtx\s*3090|rx\s*7900\s*xtx|titan\s*rtx", 24),
        (r"rx\s*7900\s*xt(?!x)", 20),
        (r"rtx\s*5080|rtx\s*4080|rtx\s*4070\s*ti\s*super|rx\s*7900\s*gre|rx\s*7800\s*xt|rx\s*6950|rx\s*6900|rx\s*6800|rx\s*9070|arc\s*a770", 16),
        (r"rtx\s*5070(?!\s*ti)|rtx\s*4070|rtx\s*3080\s*ti|rtx\s*3060(?!\s*ti)|rx\s*7700\s*xt|rx\s*6750|rx\s*6700\s*xt|arc\s*b580", 12),
        (r"rtx\s*3080(?!\s*ti)", 10),
        (r"rtx\s*2080\s*ti|gtx\s*1080\s*ti", 11),
        (r"rtx\s*5060|rtx\s*4060|rtx\s*3070|rtx\s*3060\s*ti|rtx\s*3050\s*8gb|rtx\s*2080|rtx\s*2070|rtx\s*2060\s*super|gtx\s*1080|gtx\s*1070|rx\s*7600|rx\s*6650|rx\s*6600|rx\s*5700|rx\s*580|rx\s*570|rx\s*480|arc\s*a750|arc\s*a580", 8),
        (r"rtx\s*4050|rtx\s*3050|rtx\s*2060|gtx\s*1660|arc\s*a380", 6),
        (r"gtx\s*1650|gtx\s*1060\s*3gb", 4 if "1650" in low else 3),
        (r"gtx\s*1060", 6),
        (r"gtx\s*1050\s*ti|gtx\s*970|gtx\s*960|rx\s*6500|rx\s*6400|rx\s*560|rx\s*550|mx450|mx550|rtx\s*2050", 4),
        (r"gtx\s*1050|gtx\s*950|gtx\s*750\s*ti|gt\s*1030|mx150|mx250|mx330|mx350", 2),
        (r"uhd|hd\s*graphics|iris|vega|radeon\s*610m|radeon\s*660m|radeon\s*680m|radeon\s*780m|radeon\s*890m|radeon\s*graphics", 2),
    ]
    for pattern, vram in rules:
        if re.search(pattern, low):
            return vram

    if score >= 20000:
        return 12
    if score >= 14000:
        return 8
    if score >= 8000:
        return 6
    if score >= 3500:
        return 4
    if score >= 1200:
        return 2
    return 1


def clean_gpu_name(name: str) -> str:
    """Normalize display name by prefixing common brand if missing."""
    stripped = re.sub(r"\s+", " ", name).strip()
    low = stripped.lower()
    if low.startswith(("geforce", "quadro", "titan", "rtx", "gtx", "gt ", "mx")):
        return f"NVIDIA {stripped}"
    if low.startswith(("radeon", "rx ", "vega", "firepro")):
        return f"AMD {stripped}"
    return stripped


def build_aliases(name: str) -> list[str]:
    """Create helpful short search aliases for Malaysian shorthand queries."""
    low = name.lower()
    aliases: set[str] = set()
    # Add compact form without spaces around ti/super/xt e.g. "1050ti", "rx580"
    m_model = re.search(r"(rtx|gtx|gt|rx|mx|arc)\s*([a-z]?\d{3,4}(?:\s*(?:ti|super|xt|xtx|gre|m))?)", low)
    if m_model:
        prefix = m_model.group(1)
        num = m_model.group(2).strip()
        aliases.add(f"{prefix} {num}")
        aliases.add(f"{prefix}{num.replace(' ', '')}")
        aliases.add(num)
    if "uhd" in low:
        aliases.add("uhd")
    if "iris xe" in low:
        aliases.add("iris xe")
    if "laptop" in low or "mobile" in low:
        aliases.add("laptop")
    return sorted(aliases)[:4]


# Curated 2023-2026 & popular Malaysian PC/laptop GPUs (authoritative PassMark-scale G3Dmark)
CURATED_GPUS: list[dict] = [
    {"name": "NVIDIA GeForce RTX 5090", "score": 39500, "vram": 32, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 5080", "score": 35500, "vram": 16, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 5070 Ti", "score": 32000, "vram": 16, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 5070", "score": 28500, "vram": 12, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 5060 Ti", "score": 23500, "vram": 16, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 5060", "score": 20500, "vram": 8, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4090", "score": 38400, "vram": 24, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4080 Super", "score": 34600, "vram": 16, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4080", "score": 34000, "vram": 16, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4070 Ti Super", "score": 31800, "vram": 16, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4070 Ti", "score": 31000, "vram": 12, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4070 Super", "score": 29800, "vram": 12, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4070", "score": 26900, "vram": 12, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4060 Ti", "score": 22500, "vram": 8, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4060", "score": 19500, "vram": 8, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4090 Laptop GPU", "score": 28200, "vram": 16, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4080 Laptop GPU", "score": 25500, "vram": 12, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4070 Laptop GPU", "score": 19600, "vram": 8, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4060 Laptop GPU", "score": 17500, "vram": 8, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 4050 Laptop GPU", "score": 14500, "vram": 6, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 3070 Laptop GPU", "score": 16600, "vram": 8, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 3060 Laptop GPU", "score": 14400, "vram": 6, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 3050 Ti Laptop GPU", "score": 10700, "vram": 4, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 3050 Laptop GPU", "score": 9800, "vram": 4, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 3050 6GB", "score": 11200, "vram": 6, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce RTX 2050 Laptop GPU", "score": 8400, "vram": 4, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce GTX 1660 Ti Mobile", "score": 11200, "vram": 6, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce GTX 1650 Mobile", "score": 6800, "vram": 4, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce GTX 1650", "score": 7850, "vram": 4, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce GTX 1650 Super", "score": 10050, "vram": 4, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce GTX 1660 Super", "score": 12750, "vram": 6, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce MX550", "score": 3900, "vram": 2, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce MX450", "score": 3300, "vram": 2, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce MX350", "score": 2500, "vram": 2, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce MX250", "score": 2250, "vram": 2, "brand": "NVIDIA"},
    {"name": "NVIDIA GeForce MX150", "score": 2150, "vram": 2, "brand": "NVIDIA"},
    {"name": "AMD Radeon RX 9070 XT", "score": 30500, "vram": 16, "brand": "AMD"},
    {"name": "AMD Radeon RX 9070", "score": 27000, "vram": 16, "brand": "AMD"},
    {"name": "AMD Radeon RX 7900 XTX", "score": 31500, "vram": 24, "brand": "AMD"},
    {"name": "AMD Radeon RX 7900 XT", "score": 29000, "vram": 20, "brand": "AMD"},
    {"name": "AMD Radeon RX 7900 GRE", "score": 25800, "vram": 16, "brand": "AMD"},
    {"name": "AMD Radeon RX 7800 XT", "score": 24500, "vram": 16, "brand": "AMD"},
    {"name": "AMD Radeon RX 7700 XT", "score": 21500, "vram": 12, "brand": "AMD"},
    {"name": "AMD Radeon RX 7600 XT", "score": 17500, "vram": 16, "brand": "AMD"},
    {"name": "AMD Radeon RX 7600", "score": 16600, "vram": 8, "brand": "AMD"},
    {"name": "AMD Radeon RX 6600", "score": 15200, "vram": 8, "brand": "AMD"},
    {"name": "AMD Radeon RX 580", "score": 8900, "vram": 8, "brand": "AMD"},
    {"name": "AMD Radeon RX 570", "score": 7100, "vram": 4, "brand": "AMD"},
    {"name": "AMD Radeon 890M", "score": 6800, "vram": 4, "brand": "AMD"},
    {"name": "AMD Radeon 780M", "score": 5600, "vram": 4, "brand": "AMD"},
    {"name": "AMD Radeon 680M", "score": 4300, "vram": 4, "brand": "AMD"},
    {"name": "AMD Radeon 660M", "score": 3100, "vram": 2, "brand": "AMD"},
    {"name": "AMD Radeon Vega 8", "score": 1950, "vram": 2, "brand": "AMD"},
    {"name": "AMD Radeon Vega 7", "score": 1850, "vram": 2, "brand": "AMD"},
    {"name": "AMD Radeon Graphics (Ryzen iGPU)", "score": 1800, "vram": 2, "brand": "AMD"},
    {"name": "Intel Arc B580", "score": 19800, "vram": 12, "brand": "Intel"},
    {"name": "Intel Arc B570", "score": 17200, "vram": 10, "brand": "Intel"},
    {"name": "Intel Arc A770", "score": 17000, "vram": 16, "brand": "Intel"},
    {"name": "Intel Arc A750", "score": 15800, "vram": 8, "brand": "Intel"},
    {"name": "Intel Arc A580", "score": 13500, "vram": 8, "brand": "Intel"},
    {"name": "Intel Arc A380", "score": 7200, "vram": 6, "brand": "Intel"},
    {"name": "Intel Arc Graphics (Core Ultra iGPU)", "score": 5200, "vram": 4, "brand": "Intel"},
    {"name": "Intel Iris Xe Graphics", "score": 2650, "vram": 2, "brand": "Intel"},
    {"name": "Intel UHD Graphics 770", "score": 2100, "vram": 2, "brand": "Intel"},
    {"name": "Intel UHD Graphics 730", "score": 1650, "vram": 2, "brand": "Intel"},
    {"name": "Intel UHD Graphics 630", "score": 1280, "vram": 2, "brand": "Intel"},
    {"name": "Intel UHD Graphics 620", "score": 1020, "vram": 1, "brand": "Intel"},
    {"name": "Intel UHD Graphics", "score": 1250, "vram": 2, "brand": "Intel"},
    {"name": "Intel HD Graphics 620", "score": 950, "vram": 1, "brand": "Intel"},
    {"name": "Intel HD Graphics 520", "score": 820, "vram": 1, "brand": "Intel"},
    {"name": "Intel HD Graphics 4000", "score": 450, "vram": 1, "brand": "Intel"},
]

# Comprehensive Intel & AMD Desktop + Laptop CPU Supplement (PassMark CPU Mark scale)
CURATED_CPUS: list[dict] = [
    # Intel Core 14th Gen & Core Ultra
    {"name": "Intel Core Ultra 9 285K", "score": 66500, "cores": 24, "brand": "Intel"},
    {"name": "Intel Core Ultra 7 265K", "score": 58500, "cores": 20, "brand": "Intel"},
    {"name": "Intel Core Ultra 5 245K", "score": 42500, "cores": 14, "brand": "Intel"},
    {"name": "Intel Core Ultra 9 185H", "score": 29500, "cores": 16, "brand": "Intel"},
    {"name": "Intel Core Ultra 7 155H", "score": 25000, "cores": 16, "brand": "Intel"},
    {"name": "Intel Core Ultra 5 125H", "score": 21500, "cores": 14, "brand": "Intel"},
    {"name": "Intel Core i9-14900K", "score": 59500, "cores": 24, "brand": "Intel"},
    {"name": "Intel Core i7-14700K", "score": 53000, "cores": 20, "brand": "Intel"},
    {"name": "Intel Core i5-14600K", "score": 39200, "cores": 14, "brand": "Intel"},
    {"name": "Intel Core i5-14400F", "score": 25500, "cores": 10, "brand": "Intel"},
    {"name": "Intel Core i5-14400", "score": 25500, "cores": 10, "brand": "Intel"},
    {"name": "Intel Core i3-14100F", "score": 15200, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-14700HX", "score": 42000, "cores": 20, "brand": "Intel"},
    {"name": "Intel Core i5-14500HX", "score": 31000, "cores": 14, "brand": "Intel"},
    # Intel Core 13th Gen
    {"name": "Intel Core i9-13900K", "score": 58800, "cores": 24, "brand": "Intel"},
    {"name": "Intel Core i7-13700K", "score": 46500, "cores": 16, "brand": "Intel"},
    {"name": "Intel Core i5-13600K", "score": 38000, "cores": 14, "brand": "Intel"},
    {"name": "Intel Core i5-13400F", "score": 25000, "cores": 10, "brand": "Intel"},
    {"name": "Intel Core i5-13400", "score": 25000, "cores": 10, "brand": "Intel"},
    {"name": "Intel Core i3-13100F", "score": 14600, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-13700H", "score": 27500, "cores": 14, "brand": "Intel"},
    {"name": "Intel Core i7-13620H", "score": 24500, "cores": 10, "brand": "Intel"},
    {"name": "Intel Core i5-13500H", "score": 22500, "cores": 12, "brand": "Intel"},
    {"name": "Intel Core i5-13420H", "score": 18200, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i5-1335U", "score": 14800, "cores": 10, "brand": "Intel"},
    {"name": "Intel Core i3-1315U", "score": 11500, "cores": 6, "brand": "Intel"},
    # Intel Core 12th Gen
    {"name": "Intel Core i9-12900K", "score": 41300, "cores": 16, "brand": "Intel"},
    {"name": "Intel Core i7-12700K", "score": 34500, "cores": 12, "brand": "Intel"},
    {"name": "Intel Core i7-12700F", "score": 31000, "cores": 12, "brand": "Intel"},
    {"name": "Intel Core i5-12600K", "score": 27700, "cores": 10, "brand": "Intel"},
    {"name": "Intel Core i5-12400F", "score": 19500, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i5-12400", "score": 19500, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i3-12100F", "score": 13900, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i3-12100", "score": 13900, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-12700H", "score": 26100, "cores": 14, "brand": "Intel"},
    {"name": "Intel Core i5-12500H", "score": 21000, "cores": 12, "brand": "Intel"},
    {"name": "Intel Core i5-12450H", "score": 16800, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i5-1235U", "score": 13400, "cores": 10, "brand": "Intel"},
    {"name": "Intel Core i3-1215U", "score": 10500, "cores": 6, "brand": "Intel"},
    # Intel Core 11th Gen
    {"name": "Intel Core i9-11900K", "score": 25200, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i7-11700K", "score": 24400, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i7-11700F", "score": 20500, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i5-11600K", "score": 19700, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i5-11400F", "score": 17100, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i5-11400", "score": 17100, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i7-11800H", "score": 20400, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i5-11400H", "score": 15600, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i5-11300H", "score": 11300, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-1165G7", "score": 10300, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-1135G7", "score": 9700, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i3-1115G4", "score": 6000, "cores": 2, "brand": "Intel"},
    # Intel Core 10th Gen
    {"name": "Intel Core i9-10900K", "score": 23500, "cores": 10, "brand": "Intel"},
    {"name": "Intel Core i7-10700K", "score": 18900, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i7-10700F", "score": 16800, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i5-10400F", "score": 12300, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i5-10400", "score": 12300, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i3-10100F", "score": 8800, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i3-10100", "score": 8800, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-10750H", "score": 12100, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i5-10300H", "score": 8500, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-10210U", "score": 6200, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i3-1005G1", "score": 5100, "cores": 2, "brand": "Intel"},
    # Intel Core 4th - 9th Gen + Budget
    {"name": "Intel Core i9-9900K", "score": 18400, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i7-9700K", "score": 14400, "cores": 8, "brand": "Intel"},
    {"name": "Intel Core i5-9400F", "score": 9500, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i5-9300H", "score": 7600, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i3-9100F", "score": 6600, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-8700K", "score": 13700, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i7-8700", "score": 12900, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i5-8400", "score": 9200, "cores": 6, "brand": "Intel"},
    {"name": "Intel Core i7-8550U", "score": 5900, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-8250U", "score": 5800, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i3-8100", "score": 6100, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-7700K", "score": 9600, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-7700", "score": 8650, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-7500", "score": 6050, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-7400", "score": 5500, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-7200U", "score": 3350, "cores": 2, "brand": "Intel"},
    {"name": "Intel Core i7-6700K", "score": 8900, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-6700", "score": 8100, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-6500", "score": 5600, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-6200U", "score": 3000, "cores": 2, "brand": "Intel"},
    {"name": "Intel Core i7-4790K", "score": 8050, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i7-4770", "score": 7050, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-4590", "score": 5300, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-4460", "score": 4850, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i5-3470", "score": 4650, "cores": 4, "brand": "Intel"},
    {"name": "Intel Core i3-4130", "score": 3250, "cores": 2, "brand": "Intel"},
    {"name": "Intel Pentium Gold G6400", "score": 4050, "cores": 2, "brand": "Intel"},
    {"name": "Intel Pentium G4560", "score": 3500, "cores": 2, "brand": "Intel"},
    {"name": "Intel Celeron N4020", "score": 1580, "cores": 2, "brand": "Intel"},
    {"name": "Intel Processor N100", "score": 5500, "cores": 4, "brand": "Intel"},
    # AMD Ryzen 9000 / 7000 / 8000
    {"name": "AMD Ryzen 9 9950X", "score": 66000, "cores": 16, "brand": "AMD"},
    {"name": "AMD Ryzen 7 9800X3D", "score": 40000, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 7 9700X", "score": 37000, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 5 9600X", "score": 30000, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 9 7950X", "score": 62800, "cores": 16, "brand": "AMD"},
    {"name": "AMD Ryzen 9 7900X", "score": 51600, "cores": 12, "brand": "AMD"},
    {"name": "AMD Ryzen 7 7800X3D", "score": 34200, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 7 7700X", "score": 36000, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 5 7600X", "score": 28500, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 7600", "score": 27200, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 7500F", "score": 26800, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 7 8845HS", "score": 28800, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 7 7840HS", "score": 28600, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 7 7735HS", "score": 23800, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 5 7535HS", "score": 18200, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 7520U", "score": 9400, "cores": 4, "brand": "AMD"},
    # AMD Ryzen 5000 / 6000
    {"name": "AMD Ryzen 9 5950X", "score": 45700, "cores": 16, "brand": "AMD"},
    {"name": "AMD Ryzen 9 5900X", "score": 39200, "cores": 12, "brand": "AMD"},
    {"name": "AMD Ryzen 7 5800X3D", "score": 28300, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 7 5800X", "score": 27900, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 7 5700X", "score": 26700, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 5 5600X", "score": 21900, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 5600", "score": 21600, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 5600G", "score": 19800, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 5500", "score": 19300, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 7 6800H", "score": 23600, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 5 6600H", "score": 18600, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 7 5800H", "score": 21100, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 5 5600H", "score": 17000, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 7 5700U", "score": 15700, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 5 5500U", "score": 13100, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 3 5300U", "score": 9800, "cores": 4, "brand": "AMD"},
    # AMD Ryzen 1000 - 4000 & Legacy
    {"name": "AMD Ryzen 7 3700X", "score": 22700, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 5 3600", "score": 17800, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 3500X", "score": 13600, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 3400G", "score": 9300, "cores": 4, "brand": "AMD"},
    {"name": "AMD Ryzen 3 3200G", "score": 7200, "cores": 4, "brand": "AMD"},
    {"name": "AMD Ryzen 7 4800H", "score": 18800, "cores": 8, "brand": "AMD"},
    {"name": "AMD Ryzen 5 4600H", "score": 14600, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 4500U", "score": 11100, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 5 3500U", "score": 6900, "cores": 4, "brand": "AMD"},
    {"name": "AMD Ryzen 5 2600", "score": 13200, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 3 2200G", "score": 6800, "cores": 4, "brand": "AMD"},
    {"name": "AMD Ryzen 5 1600", "score": 12200, "cores": 6, "brand": "AMD"},
    {"name": "AMD Ryzen 3 1200", "score": 6300, "cores": 4, "brand": "AMD"},
    {"name": "AMD Athlon 3000G", "score": 4450, "cores": 2, "brand": "AMD"},
    {"name": "AMD FX-8350", "score": 5950, "cores": 8, "brand": "AMD"},
    {"name": "AMD FX-6300", "score": 4150, "cores": 6, "brand": "AMD"},
]


def build_gpu_db() -> list[dict]:
    """Build GPU database from GPU_benchmarks_v7.csv merged with CURATED_GPUS."""
    merged: dict[str, dict] = {}

    csv_text = fetch_text(GPU_URLS)
    if csv_text:
        reader = csv.DictReader(io.StringIO(csv_text))
        for row in reader:
            raw_name = (row.get("gpuName") or "").strip()
            score_str = (row.get("G3Dmark") or "").strip()
            brand = (row.get("brand") or "").strip() or "Other"
            if not raw_name or not score_str:
                continue
            try:
                score = int(float(score_str))
            except ValueError:
                continue
            if score < 150:
                continue
            name = clean_gpu_name(raw_name)
            key = name.lower()
            vram = estimate_gpu_vram(name, score)
            merged[key] = {
                "name": name,
                "score": score,
                "vram": vram,
                "brand": brand,
                "aliases": build_aliases(name),
            }
        print(f"[INFO] GPU dari GitHub CSV: {len(merged)} entri")
    else:
        print("[WARN] Guna data GPU terbina sahaja (tiada sambungan CSV GitHub).")

    for item in CURATED_GPUS:
        key = item["name"].lower()
        merged[key] = {
            "name": item["name"],
            "score": item["score"],
            "vram": item["vram"],
            "brand": item["brand"],
            "aliases": build_aliases(item["name"]),
        }

    result = sorted(merged.values(), key=lambda x: x["score"], reverse=True)
    return result


def parse_cpu_csv(csv_text: str) -> list[dict]:
    """Parse felixsteinke benchmark-cpus.csv robustly regardless of minor column shifts."""
    parsed: list[dict] = []
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        return parsed

    fields_low = {f.lower(): f for f in reader.fieldnames}
    name_col = (
        fields_low.get("cpuname")
        or fields_low.get("name")
        or fields_low.get("model")
        or fields_low.get("cpu")
        or fields_low.get("processor")
    )
    score_col = (
        fields_low.get("cpumark")
        or fields_low.get("passmark")
        or fields_low.get("multiscore")
        or fields_low.get("score")
        or fields_low.get("benchmark")
    )
    cores_col = fields_low.get("cores") or fields_low.get("corecount")

    if not name_col or not score_col:
        return parsed

    for row in reader:
        name = (row.get(name_col) or "").strip()
        score_raw = (row.get(score_col) or "").replace(",", "").strip()
        if not name or not score_raw:
            continue
        try:
            score = int(float(score_raw))
        except ValueError:
            continue
        if score < 300:
            continue

        cores = 4
        if cores_col and row.get(cores_col):
            try:
                cores = max(1, int(float(row[cores_col])))
            except ValueError:
                pass

        low = name.lower()
        brand = "Intel" if "intel" in low or "core" in low or "xeon" in low or "pentium" in low or "celeron" in low else (
            "AMD" if "amd" in low or "ryzen" in low or "athlon" in low or "fx-" in low or "epyc" in low else "Other"
        )
        parsed.append({"name": re.sub(r"\s+", " ", name), "score": score, "cores": cores, "brand": brand})
    return parsed


def build_cpu_db() -> list[dict]:
    """Build CPU database from remote benchmark CSV (if compatible) + CURATED_CPUS."""
    merged: dict[str, dict] = {}
    csv_text = fetch_text(CPU_URLS)
    if csv_text:
        remote_cpus = parse_cpu_csv(csv_text)
        for item in remote_cpus:
            merged[item["name"].lower()] = item
        print(f"[INFO] CPU dari GitHub CSV: {len(remote_cpus)} entri")
    else:
        print("[WARN] Guna data CPU terbina sahaja.")

    for item in CURATED_CPUS:
        merged[item["name"].lower()] = dict(item)

    return sorted(merged.values(), key=lambda x: x["score"], reverse=True)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    WEB_DATA_DIR.mkdir(parents=True, exist_ok=True)

    gpus = build_gpu_db()
    cpus = build_cpu_db()

    gpu_path = DATA_DIR / "gpus.json"
    cpu_path = DATA_DIR / "cpus.json"

    gpu_path.write_text(json.dumps(gpus, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    cpu_path.write_text(json.dumps(cpus, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    shutil.copy2(gpu_path, WEB_DATA_DIR / "gpus.json")
    shutil.copy2(cpu_path, WEB_DATA_DIR / "cpus.json")

    print(f"[OK] Dijana: {len(gpus)} GPU -> {gpu_path} & web/data/gpus.json")
    print(f"[OK] Dijana: {len(cpus)} CPU -> {cpu_path} & web/data/cpus.json")


if __name__ == "__main__":
    main()
