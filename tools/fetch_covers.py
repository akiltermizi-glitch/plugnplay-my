"""Fetch and verify Steam cover art URLs for games in data/games.json."""

from __future__ import annotations

import json
import shutil
import urllib.parse
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
GAMES_PATH = ROOT_DIR / "data" / "games.json"
WEB_GAMES_PATH = ROOT_DIR / "web" / "data" / "games.json"

KNOWN_APPIDS: dict[str, int] = {
    "Assassin's Creed IV: Black Flag": 242050,
    "Black Myth: Wukong": 2358720,
    "Call of Duty 4: Modern Warfare": 7940,
    "Call of Duty: Black Ops": 42700,
    "Call of Duty: Black Ops II": 202970,
    "Call of Duty: Black Ops III": 311210,
    "Call of Duty: Modern Warfare 2": 10180,
    "Call of Duty: Modern Warfare 3": 115300,
    "Call of Duty: Modern Warfare 4": 2000950,
    "Clair Obscur: Expedition 33": 1903340,
    "Dark Souls III": 374320,
    "Demon Slayer -Kimetsu no Yaiba-": 1490890,
    "Dying Light 2": 534380,
    "DRAGON BALL: Sparking! ZERO": 1790600,
    "Elden Ring": 1245620,
    "Elden Ring: Nightreign": 2622380,
    "FIFA 23": 1811260,
    "Forza Horizon 4": 1293830,
    "Forza Horizon 5": 1551360,
    "Ghost of Tsushima DIRECTOR'S CUT": 2215430,
    "God of War": 1593500,
    "God of War Ragnarök": 2322010,
    "Grand Theft Auto IV": 12210,
    "Grand Theft Auto V": 271590,
    "Grand Theft Auto: The Trilogy – The Definitive Edition": 1547000,
    "Hogwarts Legacy": 990080,
    "It Takes Two": 1426210,
    "Left 4 Dead 2": 550,
    "Marvel's Spider-Man Remastered": 1817070,
    "Marvel's Spider-Man: Miles Morales": 1817190,
    "Marvel's Spider-Man 2": 2651280,
    "Mortal Kombat 1": 1971870,
    "NARUTO SHIPPUDEN: Ultimate Ninja STORM 4": 349040,
    "Red Dead Redemption": 2668510,
    "Red Dead Redemption 2": 1174180,
    "Resident Evil 2": 883710,
    "Resident Evil 4 Remake": 2050650,
    "Sekiro: Shadows Die Twice": 814380,
    "TEKKEN 8": 1778820,
    "The Last of Us Part I": 1888930,
    "The Last of Us Part II": 2531310,
    "The Witcher 3: Wild Hunt Remastered": 292030,
    "Uncharted: Legacy of Thieves Collection": 1659420,
}

# Non-Steam / unreleased / console-emulated titles that shouldn't query wrong Steam games
SKIP_STEAM_SEARCH = {
    "EA Sports FC 27",
    "FIFA 17",
    "Forza Horizon 6",
    "Need for Speed: Most Wanted (2005)",
    "The Legend of Zelda: Breath of the Wild",
}


def steam_header_url(appid: int) -> str:
    return f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"


def verify_url(url: str, timeout: int = 5) -> bool:
    """Verify image URL returns HTTP 200 (HEAD first, fallback to Range GET)."""
    for method, extra_headers in [("HEAD", {}), ("GET", {"Range": "bytes=0-1023"})]:
        try:
            headers = {"User-Agent": "CekGameHDD/2.0", **extra_headers}
            req = urllib.request.Request(url, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    return True
        except Exception:
            continue
    return False


def search_steam_appid(title: str, timeout: int = 6) -> int | None:
    """Query Steam storesearch API for an AppID."""
    try:
        q = urllib.parse.quote(title)
        url = f"https://store.steampowered.com/api/storesearch/?term={q}&l=english&cc=US"
        req = urllib.request.Request(url, headers={"User-Agent": "CekGameHDD/2.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("items") or []
            if items:
                return int(items[0]["id"])
    except Exception:
        pass
    return None


def main() -> None:
    payload = json.loads(GAMES_PATH.read_text(encoding="utf-8"))
    games = payload.get("games", [])

    verified_count = 0
    for game in games:
        title = game["title"]
        if title in SKIP_STEAM_SEARCH:
            game["image"] = ""
            print(f"[SKIP] {title} -> fallback cover")
            continue

        appid = KNOWN_APPIDS.get(title)
        if not appid:
            appid = search_steam_appid(title)

        url = steam_header_url(appid) if appid else ""
        if url and verify_url(url):
            game["image"] = url
            verified_count += 1
            print(f"[OK]   {title} -> appid={appid}")
        else:
            # Try storesearch once if hardcoded appid failed
            fallback_id = search_steam_appid(title) if title in KNOWN_APPIDS else None
            fallback_url = steam_header_url(fallback_id) if fallback_id else ""
            if fallback_url and verify_url(fallback_url):
                game["image"] = fallback_url
                verified_count += 1
                print(f"[OK*]  {title} -> appid={fallback_id}")
            else:
                game["image"] = ""
                print(f"[NONE] {title} -> fallback cover")

    GAMES_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    shutil.copy2(GAMES_PATH, WEB_GAMES_PATH)
    print(f"\n[SIAP] {verified_count}/{len(games)} game mempunyai cover rasmi yang disahkan.")


if __name__ == "__main__":
    main()
