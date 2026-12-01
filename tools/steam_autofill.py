"""Auto-fill game cover, genre, and PC requirements from Steam Store API.

Allows the seller to enter only the game title and size in GB while
automatically extracting cover art, genres, and Minimum/Recommended CPU,
GPU, RAM, and VRAM specs matched against Plugnplay.MY's hardware database.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from typing import Any

from app import _fetch_json_url
from matcher import match_detected_hardware

DEFAULT_MIN_REQ: dict[str, Any] = {
    "cpu_score": 6000,
    "gpu_score": 5500,
    "ram_gb": 8,
    "vram_gb": 4,
    "label": "i5-4460 / GTX 960 / 8GB RAM",
}

DEFAULT_REC_REQ: dict[str, Any] = {
    "cpu_score": 11500,
    "gpu_score": 11500,
    "ram_gb": 16,
    "vram_gb": 6,
    "label": "i5-8400 / GTX 1660 / 16GB RAM",
}


def parse_bulk_lines(text: str) -> list[tuple[str, float]]:
    """Parse flexible copy-paste lines into (title, size_gb).

    Supports:
    - 'Cyberpunk 2077 - 85.5 GB' / 'GTA V | 119.66' / 'Elden Ring\t69.16 GB'
    - '1. Black Myth: Wukong - 141.11 GB' / '• Left 4 Dead 2 (21.43 GB)'
    - MB units like 'Game Ringan - 850 MB' -> 0.85 GB
    """
    dedup: dict[str, tuple[str, float]] = {}
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        # Strip optional list prefix e.g. "1. ", "12) ", "• ", "- "
        line = re.sub(r"^(?:\d+[.)]\s*|[•*]\s+|-\s+)", "", line).strip()
        if not line:
            continue

        m = re.match(r"^(.*?)\s*\(\s*([\d.]+)\s*(gb|g|mb)?\s*\)\s*$", line, re.IGNORECASE)
        if not m:
            m = re.match(r"^(.*?)\s*(?:[-–—|,\t]+)\s*([\d.]+)\s*(gb|g|mb)?\s*$", line, re.IGNORECASE)
        if not m:
            continue

        title = m.group(1).strip(" -–—|,\t")
        unit = (m.group(3) or "gb").lower()
        try:
            num = float(m.group(2))
        except ValueError:
            continue

        size_gb = round(num / 1000.0, 2) if unit == "mb" else round(num, 2)
        size_gb = max(0.1, size_gb) if num > 0 else 0.0
        if title and size_gb > 0:
            dedup[title.lower()] = (title, size_gb)
    return list(dedup.values())


def _html_to_lines(raw_html: str) -> list[str]:
    text = re.sub(r"<(?:br|li|/li|/p|p)[^>]*>", "\n", raw_html or "", flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]


def _short_hw_label(name: str) -> str:
    s = re.sub(r"\b(NVIDIA|GeForce|AMD|Radeon|Intel|Core|Laptop GPU)\b", "", name, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", s).strip() or name


def _match_best_candidate(field_val: str, items: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Split 'A or B / C' candidates and return the best matched hardware item."""
    cleaned = re.sub(r"\([^)]*\)", " ", field_val)
    parts = re.split(r"\bor\b|/|,|\|", cleaned, flags=re.IGNORECASE)
    matches: list[dict[str, Any]] = []
    for part in parts:
        cand = part.strip()
        if len(cand) < 3:
            continue
        m = match_detected_hardware(cand, items)
        if m:
            matches.append(m)
    if not matches:
        return None
    # Pick first credible match (usually Intel/AMD baseline), or median if multiple
    return matches[0]


def parse_requirements_html(
    html_text: str,
    cpus: list[dict[str, Any]],
    gpus: list[dict[str, Any]],
    fallback_tier: str = "min",
) -> dict[str, Any]:
    """Parse Steam pc_requirements HTML into structured score + RAM/VRAM dict."""
    base = dict(DEFAULT_REC_REQ if fallback_tier == "rec" else DEFAULT_MIN_REQ)
    if not html_text:
        return base

    lines = _html_to_lines(html_text)
    cpu_line = ""
    mem_line = ""
    gpu_line = ""

    for ln in lines:
        if re.match(r"^(?:processor|cpu)\s*:", ln, re.IGNORECASE):
            cpu_line = ln.split(":", 1)[1].strip()
        elif re.match(r"^(?:memory|ram)\s*:", ln, re.IGNORECASE):
            mem_line = ln.split(":", 1)[1].strip()
        elif re.match(r"^(?:graphics|video card|gpu)\s*:", ln, re.IGNORECASE):
            gpu_line = ln.split(":", 1)[1].strip()

    ram_gb = base["ram_gb"]
    if mem_line:
        m_ram = re.search(r"(\d+)\s*(?:gb|gigabytes?)", mem_line, re.IGNORECASE)
        if m_ram:
            ram_gb = max(2, min(128, int(m_ram.group(1))))

    cpu_match = _match_best_candidate(cpu_line, cpus) if cpu_line else None
    cpu_score = int(cpu_match["score"]) if cpu_match else base["cpu_score"]
    cpu_label = _short_hw_label(cpu_match["name"]) if cpu_match else (cpu_line[:24] or "i5")

    gpu_match = _match_best_candidate(gpu_line, gpus) if gpu_line else None
    gpu_score = int(gpu_match["score"]) if gpu_match else base["gpu_score"]
    vram_gb = int(gpu_match.get("vram") or base["vram_gb"]) if gpu_match else base["vram_gb"]
    gpu_label = _short_hw_label(gpu_match["name"]) if gpu_match else (gpu_line[:24] or "GTX 960")

    if gpu_line:
        m_vram = re.search(r"(\d+)\s*gb\b", gpu_line, re.IGNORECASE)
        if m_vram:
            explicit_vram = int(m_vram.group(1))
            if 1 <= explicit_vram <= 32:
                vram_gb = explicit_vram

    return {
        "cpu_score": cpu_score,
        "gpu_score": gpu_score,
        "ram_gb": ram_gb,
        "vram_gb": vram_gb,
        "label": f"{cpu_label} / {gpu_label} / {ram_gb}GB RAM",
    }


def autofill_game_from_steam(
    title: str,
    size_gb: float,
    cpus: list[dict[str, Any]],
    gpus: list[dict[str, Any]],
) -> dict[str, Any]:
    """Fetch cover, genre, and min/rec specs for a game title from Steam Store API."""
    clean_title = (title or "").strip()
    slug = re.sub(r"[^a-z0-9]+", "-", clean_title.lower()).strip("-") or "game"

    appid: int | None = None
    steam_name = clean_title
    genre = "PC Game"
    image = ""
    min_req = dict(DEFAULT_MIN_REQ)
    rec_req = dict(DEFAULT_REC_REQ)
    steam_found = False

    try:
        q = urllib.parse.quote(clean_title)
        search_data = _fetch_json_url(
            f"https://store.steampowered.com/api/storesearch/?term={q}&l=english&cc=US",
            timeout=6.0,
        )
        items = (search_data or {}).get("items") or []
        if items:
            appid = int(items[0]["id"])
            details = _fetch_json_url(
                f"https://store.steampowered.com/api/appdetails?appids={appid}&l=english",
                timeout=6.0,
            )
            entry = (details or {}).get(str(appid)) or {}
            if entry.get("success") and isinstance(entry.get("data"), dict):
                info = entry["data"]
                steam_found = True
                steam_name = str(info.get("name") or clean_title).strip()
                genres = [g.get("description") for g in (info.get("genres") or []) if g.get("description")]
                if genres:
                    genre = " / ".join(genres[:2])
                image = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"

                pc_reqs = info.get("pc_requirements")
                if isinstance(pc_reqs, dict):
                    min_html = pc_reqs.get("minimum") or ""
                    rec_html = pc_reqs.get("recommended") or ""
                    if min_html:
                        min_req = parse_requirements_html(min_html, cpus, gpus, fallback_tier="min")
                    if rec_html:
                        rec_req = parse_requirements_html(rec_html, cpus, gpus, fallback_tier="rec")
                    elif min_html:
                        rec_req = {
                            "cpu_score": int(min_req["cpu_score"] * 1.5),
                            "gpu_score": int(min_req["gpu_score"] * 1.5),
                            "ram_gb": max(min_req["ram_gb"], 16 if min_req["ram_gb"] >= 8 else 8),
                            "vram_gb": max(min_req["vram_gb"], 6 if min_req["vram_gb"] >= 4 else 2),
                            "label": min_req["label"],
                        }
    except Exception:
        pass

    # Guarantee rec >= min
    rec_req["cpu_score"] = max(rec_req["cpu_score"], min_req["cpu_score"])
    rec_req["gpu_score"] = max(rec_req["gpu_score"], min_req["gpu_score"])
    rec_req["ram_gb"] = max(rec_req["ram_gb"], min_req["ram_gb"])
    rec_req["vram_gb"] = max(rec_req["vram_gb"], min_req["vram_gb"])

    return {
        "steam_found": steam_found,
        "steam_name": steam_name,
        "appid": appid,
        "game": {
            "id": slug,
            "title": clean_title,
            "genre": genre,
            "size_gb": round(max(0.1, float(size_gb)), 2),
            "image": image,
            "min": min_req,
            "rec": rec_req,
        },
    }
