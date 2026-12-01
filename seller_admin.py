"""Local Seller Admin Panel for Plugnplay.MY.

Lets the seller paste game+size lists in 1 click (auto-fetching cover, genre,
and min/rec specs from Steam), update CPU/GPU benchmark databases in 1 click,
publish catalog/web to GitHub Pages, and upload .exe releases.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import shutil
import threading
import urllib.parse
import webbrowser
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from tools.build_hardware_db import main as build_hardware_db_main
from tools.publish_online import publish as publish_to_github
from tools.publish_release import publish_exe_release
from tools.steam_autofill import autofill_game_from_steam

ROOT_DIR = Path(__file__).resolve().parent
ADMIN_DIR = ROOT_DIR / "admin"


def slugify(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-") or "game"


def load_hardware_dbs(root_dir: Path = ROOT_DIR) -> dict[str, list[dict[str, Any]]]:
    cpus = json.loads((root_dir / "data" / "cpus.json").read_text(encoding="utf-8"))
    gpus = json.loads((root_dir / "data" / "gpus.json").read_text(encoding="utf-8"))
    return {"cpus": cpus, "gpus": gpus}


def load_admin_state(
    root_dir: Path = ROOT_DIR,
    hw_store: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    cfg = json.loads((root_dir / "config.json").read_text(encoding="utf-8"))
    games = json.loads((root_dir / "data" / "games.json").read_text(encoding="utf-8"))
    store = hw_store or load_hardware_dbs(root_dir)
    return {
        "config": cfg,
        "games_payload": games,
        "cpu_count": len(store["cpus"]),
        "gpu_count": len(store["gpus"]),
    }


def save_config(new_cfg: dict[str, Any], root_dir: Path = ROOT_DIR) -> dict[str, Any]:
    """Validate and save store config to config.json and web/config.json."""
    existing_path = root_dir / "config.json"
    existing_cfg = json.loads(existing_path.read_text(encoding="utf-8")) if existing_path.exists() else {}

    cleaned = {
        "shop_name": str(new_cfg.get("shop_name") or "Plugnplay.MY").strip(),
        "shop_tagline": str(new_cfg.get("shop_tagline") or "").strip(),
        "whatsapp_number": re.sub(r"\D", "", str(new_cfg.get("whatsapp_number") or "")),
        "games_url": str(new_cfg.get("games_url") or "").strip(),
        "exe_download_url": str(
            new_cfg.get("exe_download_url")
            or existing_cfg.get("exe_download_url")
            or "https://github.com/akiltermizi-glitch/plugnplay-my/releases/latest/download/Plugnplay.MY.exe"
        ).strip(),
        "default_hdd_gb": int(new_cfg.get("default_hdd_gb") or 500),
        "hdd_packages": [
            {
                "label": str(p.get("label") or "").strip(),
                "usable_gb": int(float(p.get("usable_gb") or 465)),
                "price_rm": str(p.get("price_rm") or "").strip(),
            }
            for p in (new_cfg.get("hdd_packages") or [])
            if str(p.get("label") or "").strip()
        ],
        "whatsapp_note": str(new_cfg.get("whatsapp_note") or "").strip(),
    }
    if not cleaned["hdd_packages"]:
        cleaned["hdd_packages"] = [
            {"label": "500 GB", "usable_gb": 465, "price_rm": "109"},
        ]

    text = json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n"
    (root_dir / "config.json").write_text(text, encoding="utf-8")
    (root_dir / "web" / "config.json").write_text(text, encoding="utf-8")
    return cleaned


def save_games(games_list: list[dict[str, Any]], root_dir: Path = ROOT_DIR) -> dict[str, Any]:
    """Validate and save games catalog to data/games.json and web/data/games.json."""
    games_file = root_dir / "data" / "games.json"
    current = json.loads(games_file.read_text(encoding="utf-8")) if games_file.exists() else {"version": "1.1"}
    seen_ids: set[str] = set()
    cleaned_games: list[dict[str, Any]] = []

    for g in games_list:
        title = str(g.get("title") or "").strip()
        if not title:
            continue
        gid = str(g.get("id") or slugify(title)).strip()
        base_id = gid
        idx = 2
        while gid in seen_ids:
            gid = f"{base_id}-{idx}"
            idx += 1
        seen_ids.add(gid)

        cleaned_games.append({
            "id": gid,
            "title": title,
            "genre": str(g.get("genre") or "PC Game").strip(),
            "size_gb": round(max(0.1, float(g.get("size_gb") or 10)), 2),
            "image": str(g.get("image") or "").strip(),
            "min": {
                "cpu_score": int(g["min"]["cpu_score"]),
                "gpu_score": int(g["min"]["gpu_score"]),
                "ram_gb": int(g["min"]["ram_gb"]),
                "vram_gb": int(g["min"]["vram_gb"]),
                "label": str(g["min"].get("label") or "").strip(),
            },
            "rec": {
                "cpu_score": int(g["rec"]["cpu_score"]),
                "gpu_score": int(g["rec"]["gpu_score"]),
                "ram_gb": int(g["rec"]["ram_gb"]),
                "vram_gb": int(g["rec"]["vram_gb"]),
                "label": str(g["rec"].get("label") or "").strip(),
            },
        })

    cleaned_games.sort(key=lambda item: item["title"].lower())
    payload = {
        "version": current.get("version", "1.1"),
        "updated_at": str(date.today()),
        "games": cleaned_games,
    }
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    (root_dir / "data" / "games.json").write_text(text, encoding="utf-8")
    shutil.copy2(root_dir / "data" / "games.json", root_dir / "web" / "data" / "games.json")
    return payload


class AdminHandler(SimpleHTTPRequestHandler):
    def __init__(
        self,
        *args: Any,
        root_dir: Path = ROOT_DIR,
        hw_store: dict[str, list[dict[str, Any]]] | None = None,
        **kwargs: Any,
    ) -> None:
        self.root_dir = root_dir
        self.hw_store = hw_store or load_hardware_dbs(root_dir)
        super().__init__(*args, directory=str(root_dir / "admin"), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> Any:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/admin/state":
            self._send_json(load_admin_state(self.root_dir, self.hw_store))
            return
        if path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        cpus = self.hw_store["cpus"]
        gpus = self.hw_store["gpus"]
        try:
            body = self._read_json_body()
            if path == "/api/admin/config":
                saved = save_config(body, self.root_dir)
                self._send_json({"ok": True, "config": saved})
                return

            if path == "/api/admin/games":
                saved = save_games(body.get("games") or [], self.root_dir)
                self._send_json({"ok": True, "games_payload": saved})
                return

            if path == "/api/admin/autofill":
                title = str(body.get("title") or "").strip()
                size_gb = float(body.get("size_gb") or 50)
                if not title:
                    self._send_json({"ok": False, "error": "Tajuk game diperlukan"}, status=400)
                    return
                res = autofill_game_from_steam(title, size_gb, cpus, gpus)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/admin/quick-add":
                entries = body.get("entries") or []
                publish_now = bool(body.get("publish", True))
                if not entries:
                    self._send_json({"ok": False, "error": "Tiada game untuk ditambah"}, status=400)
                    return

                current_state = load_admin_state(self.root_dir, self.hw_store)
                games_list: list[dict[str, Any]] = list(current_state["games_payload"].get("games") or [])
                by_title = {g["title"].lower(): idx for idx, g in enumerate(games_list)}
                added_info: list[dict[str, Any]] = []

                for entry in entries:
                    title = str(entry.get("title") or "").strip()
                    size_gb = float(entry.get("size_gb") or 50)
                    if not title or size_gb <= 0:
                        continue
                    res = autofill_game_from_steam(title, size_gb, cpus, gpus)
                    new_game = res["game"]
                    key = new_game["title"].lower()
                    if key in by_title:
                        games_list[by_title[key]] = new_game
                    else:
                        by_title[key] = len(games_list)
                        games_list.append(new_game)
                    added_info.append({
                        "title": new_game["title"],
                        "size_gb": new_game["size_gb"],
                        "genre": new_game["genre"],
                        "steam_found": res["steam_found"],
                        "min_label": new_game["min"]["label"],
                        "rec_label": new_game["rec"]["label"],
                    })

                saved_payload = save_games(games_list, self.root_dir)
                published = False
                publish_error = ""
                if publish_now:
                    try:
                        publish_to_github()
                        published = True
                    except Exception as pub_exc:
                        publish_error = str(pub_exc)

                self._send_json({
                    "ok": True,
                    "added": added_info,
                    "published": published,
                    "publish_error": publish_error,
                    "games_payload": saved_payload,
                })
                return

            if path == "/api/admin/update-hardware-db":
                build_hardware_db_main()
                fresh = load_hardware_dbs(self.root_dir)
                self.hw_store["cpus"] = fresh["cpus"]
                self.hw_store["gpus"] = fresh["gpus"]

                published = False
                publish_error = ""
                if bool(body.get("publish", True)):
                    try:
                        publish_to_github()
                        published = True
                    except Exception as pub_exc:
                        publish_error = str(pub_exc)

                self._send_json({
                    "ok": True,
                    "cpu_count": len(fresh["cpus"]),
                    "gpu_count": len(fresh["gpus"]),
                    "published": published,
                    "publish_error": publish_error,
                })
                return

            if path == "/api/admin/publish":
                publish_to_github()
                self._send_json({"ok": True})
                return

            if path == "/api/admin/publish-exe":
                release_url = publish_exe_release()
                self._send_json({"ok": True, "release_url": release_url})
                return

            self._send_json({"ok": False, "error": "Endpoint tidak sah"}, status=404)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=400)


def start_admin_server(root_dir: Path = ROOT_DIR, port: int = 0) -> tuple[ThreadingHTTPServer, int]:
    hw_store = load_hardware_dbs(root_dir)
    handler = functools.partial(AdminHandler, root_dir=root_dir, hw_store=hw_store)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port


def main() -> None:
    parser = argparse.ArgumentParser(description="Panel Admin Seller Plugnplay.MY")
    parser.add_argument("--server-only", action="store_true", help="Jalankan server sahaja tanpa buka browser")
    parser.add_argument("--port", type=int, default=0, help="Port untuk server")
    args = parser.parse_args()

    server, port = start_admin_server(ROOT_DIR, args.port)
    url = f"http://127.0.0.1:{port}/index.html"
    print(f"Panel Admin Seller aktif di: {url}", flush=True)

    if not args.server_only:
        webbrowser.open(url)

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
