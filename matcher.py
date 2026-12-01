"""Hardware fuzzy matching and game compatibility engine for CekGameHDD."""

from __future__ import annotations

import re
from typing import Any

SHORTHAND_REPLACEMENTS: list[tuple[str, str]] = [
    (r"\br3\b", "ryzen 3"),
    (r"\br5\b", "ryzen 5"),
    (r"\br7\b", "ryzen 7"),
    (r"\br9\b", "ryzen 9"),
    (r"\b(\d{3,4})(ti|super|xt|xtx|gre)\b", r"\1 \2"),
    (r"\b(gtx|rtx|rx|gt|mx)(\d{3,4})\b", r"\1 \2"),
    (r"\bintel\s+hd\b", "hd graphics"),
    (r"\bintel\s+uhd\b", "uhd graphics"),
]

NOISE_PATTERN = re.compile(
    r"\(r\)|\(tm\)|nvidia|geforce|amd|radeon|intel|core|processor|cpu|gpu|graphics|adapter|"
    r"\d+(?:th|st|nd|rd)\s+gen|@\s*[\d.]+\s*ghz|\bwith\b.*",
    re.IGNORECASE,
)


def normalize_query(text: str) -> str:
    """Normalize hardware string or short Malaysian query for matching."""
    s = (text or "").lower().strip()
    s = s.replace("-", " ").replace("_", " ")
    for pat, repl in SHORTHAND_REPLACEMENTS:
        s = re.sub(pat, repl, s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _strip_noise(text: str) -> str:
    cleaned = NOISE_PATTERN.sub(" ", text.lower())
    cleaned = cleaned.replace("-", " ")
    return re.sub(r"\s+", " ", cleaned).strip()


def _tokenize(text: str) -> list[str]:
    return [tok for tok in re.split(r"[^a-z0-9]+", text.lower()) if tok]


def search_hardware(query: str, items: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    """Rank hardware items against a short or full user query."""
    norm_q = normalize_query(query)
    if not norm_q:
        return items[:limit]

    q_tokens = _tokenize(norm_q)
    if not q_tokens:
        return items[:limit]

    scored_results: list[tuple[float, dict[str, Any]]] = []
    wants_laptop = any(t in q_tokens for t in ("laptop", "mobile", "max"))

    for item in items:
        name_low = item["name"].lower()
        name_norm = normalize_query(name_low)
        aliases_str = " ".join(item.get("aliases") or []).lower()
        haystack = f"{name_norm} {aliases_str}"
        h_tokens = _tokenize(haystack)

        matched_score = 0.0
        matched_count = 0

        for qt in q_tokens:
            if qt in h_tokens:
                matched_count += 1
                # Model number tokens (contain digits) carry higher weight
                matched_score += 35.0 if any(c.isdigit() for c in qt) else 15.0
            elif any(ht.startswith(qt) for ht in h_tokens):
                matched_count += 1
                matched_score += 22.0 if any(c.isdigit() for c in qt) else 10.0
            elif qt in haystack:
                matched_count += 1
                matched_score += 12.0

        if matched_count < len(q_tokens):
            continue

        # Exact substring boost
        if norm_q in name_norm:
            matched_score += 30.0
        if name_norm == norm_q:
            matched_score += 50.0

        # Prefer desktop variant unless user explicitly typed laptop/mobile
        is_laptop_item = ("laptop" in name_low or "mobile" in name_low or "max-q" in name_low)
        if not wants_laptop and is_laptop_item:
            matched_score -= 6.0
        elif wants_laptop and is_laptop_item:
            matched_score += 12.0

        # Slight tie-breaker for shorter/cleaner canonical names
        matched_score -= len(name_low) * 0.05
        scored_results.append((matched_score, item))

    scored_results.sort(key=lambda pair: (pair[0], pair[1].get("score", 0)), reverse=True)
    return [item for _, item in scored_results[:limit]]


def match_detected_hardware(raw_name: str, items: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Match a raw Windows CPU/GPU string to the closest benchmark DB entry."""
    if not raw_name or not items:
        return None

    raw_norm = normalize_query(raw_name)
    # 1. Exact or direct containment check on stripped model name
    stripped = _strip_noise(raw_name)
    candidates = search_hardware(stripped or raw_norm, items, limit=5)
    if candidates:
        return candidates[0]

    # 2. Fallback: match by strongest numeric model token (e.g., "12400f", "1650", "5600")
    tokens = [t for t in _tokenize(raw_norm) if any(c.isdigit() for c in t) and len(t) >= 3]
    for tok in sorted(tokens, key=len, reverse=True):
        cands = search_hardware(tok, items, limit=3)
        if cands:
            return cands[0]

    return None


def get_tier_label(cpu_score: int, gpu_score: int, ram_gb: int) -> str:
    """Return a concise Malay performance tier label for the PC spec."""
    if gpu_score >= 17000 and cpu_score >= 16000 and ram_gb >= 16:
        return "High-End Gaming (AAA Lancar)"
    if gpu_score >= 9500 and cpu_score >= 10000 and ram_gb >= 16:
        return "Mid Gaming (Kebanyakan Game Lepas)"
    if gpu_score >= 4500 and cpu_score >= 5500 and ram_gb >= 8:
        return "Entry Gaming (Game Sederhana / Low-Med)"
    return "Office / Ringan (Sesuai Game Ringan)"


def evaluate_game(spec: dict[str, Any], game: dict[str, Any]) -> dict[str, Any]:
    """Compare active PC spec against a game's minimum and recommended requirements.

    spec keys: cpu_score (int), gpu_score (int), ram_gb (int|float), vram_gb (int|float)
    """
    cpu_score = int(spec.get("cpu_score") or 0)
    gpu_score = int(spec.get("gpu_score") or 0)
    ram_gb = float(spec.get("ram_gb") or 0)
    vram_gb = float(spec.get("vram_gb") or 0)

    rec = game["rec"]
    min_req = game["min"]

    # Check Recommended (small 6% tolerance on benchmark score)
    rec_ok = (
        cpu_score >= rec["cpu_score"] * 0.94
        and gpu_score >= rec["gpu_score"] * 0.94
        and ram_gb >= rec["ram_gb"]
        and (vram_gb <= 0 or vram_gb >= rec.get("vram_gb", 0))
    )
    if rec_ok:
        return {
            "status": "recommended",
            "badge": "Lepas Lancar",
            "reasons": [],
        }

    # Check Minimum (8% realistic tolerance on CPU/GPU score; strict on RAM)
    min_reasons: list[str] = []
    if ram_gb < min_req["ram_gb"]:
        min_reasons.append(f"RAM {int(ram_gb)}GB tak cukup (perlu {min_req['ram_gb']}GB)")
    if gpu_score < min_req["gpu_score"] * 0.92:
        min_reasons.append("GPU di bawah syarat minimum")
    if vram_gb > 0 and min_req.get("vram_gb", 0) > 0 and vram_gb < min_req["vram_gb"]:
        min_reasons.append(f"VRAM {vram_gb:g}GB rendah (perlu {min_req['vram_gb']}GB)")
    if cpu_score < min_req["cpu_score"] * 0.92:
        min_reasons.append("CPU di bawah syarat minimum")

    if not min_reasons:
        # Passes minimum, note what prevents Recommended
        notes: list[str] = []
        if ram_gb < rec["ram_gb"]:
            notes.append(f"RAM {int(ram_gb)}GB cukup untuk Minimum (Disyorkan {rec['ram_gb']}GB)")
        if gpu_score < rec["gpu_score"] * 0.94:
            notes.append("Sesuai main pada setting Low / Medium")
        if not notes:
            notes.append("Lepas syarat minimum (setting Low-Medium)")
        return {
            "status": "minimum",
            "badge": "Boleh Main (Low)",
            "reasons": notes,
        }

    return {
        "status": "not_supported",
        "badge": "Tak Lepas",
        "reasons": min_reasons,
    }
