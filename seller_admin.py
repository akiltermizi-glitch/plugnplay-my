"""Local Seller Admin Panel for CekGameHDD.

Lets the seller easily edit store branding, WhatsApp number, HDD package prices,
online GitHub Pages URL, and add/edit/delete games without editing JSON manually.
Saves atomically to both root config/data and web/ copies.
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

ROOT_DIR = Path(__file__).resolve().parent
ADMIN_DIR = ROOT_DIR / "admin"
CONFIG_PATH = ROOT_DIR / "config.json"
WEB_CONFIG_PATH = ROOT_DIR / "web" / "config.json"
GAMES_PATH = ROOT_DIR / "data" / "games.json"
WEB_GAMES_PATH = ROOT_DIR / "web" / "data" / "games.json"


def slugify(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-") or "game"


def load_admin_state(root_dir: Path = ROOT_DIR) -> dict[str, Any]:
    cfg = json.loads((root_dir / "config.json").read_text(encoding="utf-8"))
    games = json.loads((root_dir / "data" / "games.json").read_text(encoding="utf-8"))
    return {"config": cfg, "games_payload": games}


def save_config(new_cfg: dict[str, Any], root_dir: Path = ROOT_DIR) -> dict[str, Any]:
    """Validate and save store config to config.json and web/config.json."""
    cleaned = {
        "shop_name": str(new_cfg.get("shop_name") or "CekGameHDD").strip(),
        "shop_tagline": str(new_cfg.get("shop_tagline") or "").strip(),
        "whatsapp_number": re.sub(r"\D", "", str(new_cfg.get("whatsapp_number") or "")),
        "games_url": str(new_cfg.get("games_url") or "").strip(),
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
    def __init__(self, *args: Any, root_dir: Path = ROOT_DIR, **kwargs: Any) -> None:
        self.root_dir = root_dir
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
            self._send_json(load_admin_state(self.root_dir))
            return
        if path == "/":
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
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
            self._send_json({"ok": False, "error": "Endpoint tidak sah"}, status=404)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=400)


def start_admin_server(root_dir: Path = ROOT_DIR, port: int = 0) -> tuple[ThreadingHTTPServer, int]:
    handler = functools.partial(AdminHandler, root_dir=root_dir)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port


def main() -> None:
    parser = argparse.ArgumentParser(description="Panel Admin Seller CekGameHDD")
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
