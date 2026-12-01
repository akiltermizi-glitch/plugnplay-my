"""Utility for sellers to import game titles from Playnite or a text/CSV list
into data/games.json and web/data/games.json.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from datetime import date
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
GAMES_PATH = ROOT_DIR / "data" / "games.json"
WEB_GAMES_PATH = ROOT_DIR / "web" / "data" / "games.json"


def slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug or "game"


def extract_titles_from_playnite(playnite_dir: Path) -> list[str]:
    """Scan a Playnite portable folder (library/games/*.json) for game titles."""
    games_dir = playnite_dir / "library" / "games"
    if not games_dir.exists():
        games_dir = playnite_dir
    titles: list[str] = []
    for json_file in games_dir.glob("*.json"):
        try:
            data = json.loads(json_file.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(data, dict) and data.get("Name"):
                titles.append(str(data["Name"]).strip())
        except Exception:
            continue
    return sorted(set(t for t in titles if t))


def extract_titles_from_file(input_file: Path) -> list[str]:
    """Read game titles from a .txt (one per line) or .csv (Name/Title column)."""
    if input_file.suffix.lower() == ".csv":
        with input_file.open("r", encoding="utf-8-sig", errors="replace") as f:
            reader = csv.DictReader(f)
            titles = []
            for row in reader:
                name = row.get("Name") or row.get("Title") or row.get("name") or row.get("title")
                if name:
                    titles.append(name.strip())
            return sorted(set(titles))

    lines = [line.strip() for line in input_file.read_text(encoding="utf-8", errors="replace").splitlines()]
    return sorted(set(l for l in lines if l and not l.startswith("#")))


def merge_games(titles: list[str], default_size_gb: int = 50) -> int:
    catalog = json.loads(GAMES_PATH.read_text(encoding="utf-8"))
    existing = catalog.get("games", [])
    existing_titles = {g["title"].lower() for g in existing}
    existing_ids = {g["id"] for g in existing}

    added = 0
    for title in titles:
        if title.lower() in existing_titles:
            continue
        gid = slugify(title)
        base_id = gid
        counter = 2
        while gid in existing_ids:
            gid = f"{base_id}-{counter}"
            counter += 1

        existing.append({
            "id": gid,
            "title": title,
            "genre": "PC Game",
            "size_gb": default_size_gb,
            "min": {
                "cpu_score": 6000,
                "gpu_score": 5500,
                "ram_gb": 8,
                "vram_gb": 4,
                "label": "i5 / GTX 960 / 8GB RAM (Sila kemaskini)",
            },
            "rec": {
                "cpu_score": 11000,
                "gpu_score": 10500,
                "ram_gb": 16,
                "vram_gb": 6,
                "label": "i5-10400 / GTX 1660 / 16GB RAM (Sila kemaskini)",
            },
        })
        existing_titles.add(title.lower())
        existing_ids.add(gid)
        added += 1

    catalog["games"] = existing
    catalog["updated_at"] = str(date.today())
    GAMES_PATH.write_text(json.dumps(catalog, indent=2, ensure_ascii=False), encoding="utf-8")
    shutil.copy2(GAMES_PATH, WEB_GAMES_PATH)
    return added


def main() -> None:
    parser = argparse.ArgumentParser(description="Import senarai game dari Playnite atau fail .txt/.csv ke games.json")
    parser.add_argument("source", help="Laluan folder Playnite (library/games) atau fail .txt / .csv")
    parser.add_argument("--size", type=int, default=50, help="Saiz lalai GB untuk game baru (default: 50)")
    args = parser.parse_args()

    src = Path(args.source)
    if not src.exists():
        raise SystemExit(f"Laluan tidak dijumpai: {src}")

    if src.is_dir():
        titles = extract_titles_from_playnite(src)
    else:
        titles = extract_titles_from_file(src)

    added = merge_games(titles, default_size_gb=args.size)
    print(f"[SIAP] Ditemui {len(titles)} tajuk, {added} game baru ditambah ke {GAMES_PATH} & web/data/games.json")


if __name__ == "__main__":
    main()
