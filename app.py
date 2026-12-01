"""Desktop app & local HTTP API server for CekGameHDD.

Serves the web/ frontend and provides hardware auto-scan (/api/specs),
hardware database (/api/hardware), online-with-fallback game catalog
(/api/games), and whitelisted WhatsApp URL opener (/api/open-url).
"""

from __future__ import annotations

import argparse
import functools
import http.client
import json
import os
import socket
import ssl
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from matcher import match_detected_hardware
from pc_scanner import scan_pc

ALLOWED_EXTERNAL_PREFIXES = (
    "https://wa.me/",
    "https://api.whatsapp.com/",
)


def is_allowed_external_url(url: str) -> bool:
    """Only allow safe HTTPS WhatsApp links to be opened via system browser."""
    cleaned = (url or "").strip()
    return any(cleaned.startswith(prefix) for prefix in ALLOWED_EXTERNAL_PREFIXES)


def get_base_dir() -> Path:
    """Resolve resource root for both normal Python execution and PyInstaller."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def get_cache_file() -> Path:
    """Return writable local cache path for online games.json."""
    appdata = os.environ.get("APPDATA") or str(Path.home())
    cache_dir = Path(appdata) / "CekGameHDD"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / "games_cache.json"


def load_json_file(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _fetch_json_url(url: str, timeout: float = 5.0) -> Any:
    """Fetch JSON quickly over IPv4 first on Windows to avoid 20s IPv6 fallback delays."""
    current_url = url
    for _ in range(3):
        parsed = urllib.parse.urlparse(current_url)
        if parsed.scheme == "https" and parsed.hostname:
            try:
                infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, socket.AF_INET, socket.SOCK_STREAM)
                if infos:
                    ipv4_ip = infos[0][4][0]
                    port = parsed.port or 443
                    path = parsed.path or "/"
                    if parsed.query:
                        path = f"{path}?{parsed.query}"

                    ctx = ssl.create_default_context()
                    raw_sock = socket.create_connection((ipv4_ip, port), timeout=min(timeout, 4.0))
                    tls_sock = ctx.wrap_socket(raw_sock, server_hostname=parsed.hostname)
                    conn = http.client.HTTPSConnection(parsed.hostname, port=port, timeout=timeout, context=ctx)
                    conn.sock = tls_sock
                    try:
                        conn.request("GET", path, headers={"Host": parsed.netloc, "User-Agent": "PlugnplayMY/2.0", "Connection": "close"})
                        resp = conn.getresponse()
                        if resp.status in (301, 302, 303, 307, 308):
                            loc = resp.getheader("Location")
                            if loc:
                                current_url = urllib.parse.urljoin(current_url, loc)
                                continue
                        if 200 <= resp.status < 300:
                            return json.loads(resp.read().decode("utf-8"))
                        raise RuntimeError(f"HTTP {resp.status}")
                    finally:
                        conn.close()
            except Exception:
                pass

        req = urllib.request.Request(current_url, headers={"User-Agent": "PlugnplayMY/2.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    raise RuntimeError("Too many redirects")


def fetch_games_catalog(base_dir: Path, config: dict[str, Any], cache_path: Path | None = None) -> dict[str, Any]:
    """Load game catalog: try online games_url -> local cache -> bundled games.json."""
    games_url = (config.get("games_url") or "").strip()
    target_cache = cache_path or get_cache_file()

    if games_url:
        try:
            payload = _fetch_json_url(games_url, timeout=5.0)
            if isinstance(payload, dict) and isinstance(payload.get("games"), list):
                try:
                    target_cache.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
                return {"source": "online", "data": payload}
        except Exception:
            pass

        cached = load_json_file(target_cache)
        if isinstance(cached, dict) and isinstance(cached.get("games"), list):
            return {"source": "cache", "data": cached}

    bundled = load_json_file(base_dir / "data" / "games.json", {"version": "1.1", "games": []})
    return {"source": "local", "data": bundled}


class AppState:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.config = load_json_file(base_dir / "config.json", {
            "shop_name": "Plugnplay.MY",
            "shop_tagline": "Hard Disk Game 500GB Plug & Play (RM 109) — Semak Spec PC Sebelum Beli",
            "whatsapp_number": "601112193880",
            "games_url": "",
            "exe_download_url": "https://github.com/akiltermizi-glitch/plugnplay-my/releases/latest/download/Plugnplay.MY.exe",
            "default_hdd_gb": 500,
            "hdd_packages": [
                {"label": "500 GB", "usable_gb": 465, "price_rm": "109"},
            ],
            "whatsapp_note": "Terima kasih! Hantar laporan ini ke WhatsApp Plugnplay.MY (011-12193880) untuk pengesahan order.",
        })
        self.cpus = load_json_file(base_dir / "data" / "cpus.json", [])
        self.gpus = load_json_file(base_dir / "data" / "gpus.json", [])


class CekGameRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, state: AppState, **kwargs: Any) -> None:
        self.app_state = state
        super().__init__(*args, directory=str(state.base_dir / "web"), **kwargs)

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

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self._send_json({"mode": "desktop", "status": "ok"})
            return
        if path == "/api/config":
            self._send_json(self.app_state.config)
            return
        if path == "/api/hardware":
            self._send_json({"cpus": self.app_state.cpus, "gpus": self.app_state.gpus})
            return
        if path == "/api/games":
            catalog = fetch_games_catalog(self.app_state.base_dir, self.app_state.config)
            self._send_json(catalog)
            return
        if path == "/api/specs":
            scan = scan_pc()
            cpu_match = match_detected_hardware(scan["cpu_raw"], self.app_state.cpus)
            for gpu in scan["gpus"]:
                gpu["matched"] = match_detected_hardware(gpu["name"], self.app_state.gpus)
            scan["cpu_matched"] = cpu_match
            self._send_json(scan)
            return
        if path == "/api/open-url":
            qs = urllib.parse.parse_qs(parsed.query)
            target_url = (qs.get("url") or [""])[0]
            if not is_allowed_external_url(target_url):
                self._send_json({"ok": False, "error": "URL tidak dibenarkan"}, status=400)
                return
            webbrowser.open(target_url)
            self._send_json({"ok": True})
            return
        super().do_GET()


def start_server(base_dir: Path, port: int = 0) -> tuple[ThreadingHTTPServer, int]:
    state = AppState(base_dir)
    handler = functools.partial(CekGameRequestHandler, state=state)
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, actual_port


def main() -> None:
    parser = argparse.ArgumentParser(description="CekGameHDD Desktop Checker")
    parser.add_argument("--server-only", action="store_true", help="Run HTTP server only without GUI window")
    parser.add_argument("--port", type=int, default=0, help="Port to bind (default ephemeral)")
    args = parser.parse_args()

    base_dir = get_base_dir()
    server, port = start_server(base_dir, args.port)
    url = f"http://127.0.0.1:{port}/index.html"

    if args.server_only:
        print(f"SERVING {url}", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            server.shutdown()
        return

    try:
        import webview

        webview.create_window(
            "Plugnplay.MY — Semak Spec PC & Game Hard Disk",
            url,
            width=1200,
            height=820,
            min_size=(900, 620),
        )
        webview.start()
    except Exception:
        webbrowser.open(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
