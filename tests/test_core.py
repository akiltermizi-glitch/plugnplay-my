"""Unit and integration tests for CekGameHDD."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app import fetch_games_catalog, is_allowed_external_url  # noqa: E402
from matcher import evaluate_game, match_detected_hardware, search_hardware  # noqa: E402
from pc_scanner import scan_pc  # noqa: E402
from seller_admin import save_config, save_games  # noqa: E402
from tools.steam_autofill import autofill_game_from_steam, parse_bulk_lines, parse_requirements_html  # noqa: E402


class TestCore(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cpus = json.loads((ROOT_DIR / "data" / "cpus.json").read_text(encoding="utf-8"))
        cls.gpus = json.loads((ROOT_DIR / "data" / "gpus.json").read_text(encoding="utf-8"))
        cls.games_payload = json.loads((ROOT_DIR / "data" / "games.json").read_text(encoding="utf-8"))

    def test_databases_populated(self) -> None:
        self.assertGreaterEqual(len(self.gpus), 500)
        self.assertGreaterEqual(len(self.cpus), 200)
        self.assertGreaterEqual(len(self.games_payload["games"]), 30)

    def test_games_schema(self) -> None:
        for g in self.games_payload["games"]:
            self.assertIn("id", g)
            self.assertIn("title", g)
            self.assertGreater(g["size_gb"], 0)
            self.assertIn("min", g)
            self.assertIn("rec", g)
            self.assertGreater(g["rec"]["cpu_score"], 0)
            self.assertGreater(g["rec"]["gpu_score"], 0)
            self.assertGreater(g["min"]["ram_gb"], 0)

    def test_fuzzy_search_short_queries(self) -> None:
        gpu_1650 = search_hardware("1650", self.gpus, limit=5)
        self.assertTrue(any("1650" in x["name"] for x in gpu_1650))

        gpu_rx580 = search_hardware("rx580", self.gpus, limit=5)
        self.assertTrue(any("580" in x["name"] for x in gpu_rx580))

        gpu_3050_lap = search_hardware("3050 laptop", self.gpus, limit=5)
        self.assertTrue(any("3050" in x["name"] and "laptop" in x["name"].lower() for x in gpu_3050_lap))

        gpu_uhd = search_hardware("uhd", self.gpus, limit=5)
        self.assertTrue(any("uhd" in x["name"].lower() for x in gpu_uhd))

        cpu_i5 = search_hardware("i5 10", self.cpus, limit=8)
        self.assertTrue(any("i5-10" in x["name"].lower() or "i5 10" in x["name"].lower() for x in cpu_i5))

        cpu_r5 = search_hardware("r5 5600", self.cpus, limit=5)
        self.assertTrue(any("ryzen 5 5600" in x["name"].lower() for x in cpu_r5))

    def test_match_detected_hardware(self) -> None:
        c = match_detected_hardware("12th Gen Intel(R) Core(TM) i5-12400F", self.cpus)
        self.assertIsNotNone(c)
        self.assertIn("12400", c["name"])

        g = match_detected_hardware("NVIDIA GeForce RTX 3060 Laptop GPU", self.gpus)
        self.assertIsNotNone(g)
        self.assertIn("3060", g["name"])

    def test_evaluate_game_statuses(self) -> None:
        sample_game = {
            "id": "test-aaa",
            "title": "Test AAA",
            "size_gb": 80,
            "min": {"cpu_score": 8000, "gpu_score": 6500, "ram_gb": 8, "vram_gb": 4},
            "rec": {"cpu_score": 15000, "gpu_score": 14000, "ram_gb": 16, "vram_gb": 6},
        }
        high_pc = {"cpu_score": 20000, "gpu_score": 18000, "ram_gb": 16, "vram_gb": 8}
        self.assertEqual(evaluate_game(high_pc, sample_game)["status"], "recommended")

        mid_pc = {"cpu_score": 9000, "gpu_score": 7800, "ram_gb": 8, "vram_gb": 4}
        self.assertEqual(evaluate_game(mid_pc, sample_game)["status"], "minimum")

        low_pc = {"cpu_score": 3000, "gpu_score": 1200, "ram_gb": 4, "vram_gb": 1}
        res_low = evaluate_game(low_pc, sample_game)
        self.assertEqual(res_low["status"], "not_supported")
        self.assertTrue(any("RAM" in r for r in res_low["reasons"]))

    def test_live_pc_scanner(self) -> None:
        scan = scan_pc()
        self.assertTrue(scan["cpu_raw"])
        self.assertGreater(scan["ram_gb"], 0)
        self.assertTrue(scan["os"])
        self.assertGreaterEqual(len(scan["gpus"]), 1)
        self.assertGreaterEqual(scan["gpus"][0]["vram_gb"], 0)

    def test_online_catalog_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_file = Path(tmp) / "games_cache.json"
            bad_cfg = {"games_url": "http://127.0.0.1:9/nonexistent.json"}
            res = fetch_games_catalog(ROOT_DIR, bad_cfg, cache_path=cache_file)
            self.assertEqual(res["source"], "local")
            self.assertGreaterEqual(len(res["data"]["games"]), 30)

            cache_file.write_text(
                json.dumps({"version": "cached", "games": [{"id": "cached-game", "title": "Cached"}]}),
                encoding="utf-8",
            )
            res_cached = fetch_games_catalog(ROOT_DIR, bad_cfg, cache_path=cache_file)
            self.assertEqual(res_cached["source"], "cache")
            self.assertEqual(res_cached["data"]["games"][0]["id"], "cached-game")

    def test_external_url_whitelist(self) -> None:
        self.assertTrue(is_allowed_external_url("https://wa.me/60123456789?text=hello"))
        self.assertTrue(is_allowed_external_url("https://api.whatsapp.com/send?text=hi"))
        self.assertFalse(is_allowed_external_url("http://wa.me/60123456789"))
        self.assertFalse(is_allowed_external_url("file:///C:/Windows/System32/cmd.exe"))
        self.assertFalse(is_allowed_external_url("javascript:alert(1)"))

    def test_covers_populated(self) -> None:
        with_covers = [g for g in self.games_payload["games"] if g.get("image")]
        self.assertGreaterEqual(len(with_covers), 38)

    def test_seller_admin_save_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            (tmp_root / "data").mkdir(parents=True)
            (tmp_root / "web" / "data").mkdir(parents=True)
            (tmp_root / "data" / "games.json").write_text('{"version":"1.1","games":[]}', encoding="utf-8")

            saved_cfg = save_config({
                "shop_name": "Kedai Test",
                "whatsapp_number": "+60 12-345 6789",
                "hdd_packages": [{"label": "500 GB", "usable_gb": 465, "price_rm": "120"}],
            }, root_dir=tmp_root)
            self.assertEqual(saved_cfg["whatsapp_number"], "60123456789")
            self.assertTrue((tmp_root / "web" / "config.json").exists())

            saved_games = save_games([{
                "title": "Test Game",
                "genre": "Action",
                "size_gb": 45.5,
                "min": {"cpu_score": 3000, "gpu_score": 2000, "ram_gb": 8, "vram_gb": 2, "label": "i5"},
                "rec": {"cpu_score": 6000, "gpu_score": 5000, "ram_gb": 16, "vram_gb": 4, "label": "i7"},
            }], root_dir=tmp_root)
            self.assertEqual(len(saved_games["games"]), 1)
            self.assertTrue((tmp_root / "web" / "data" / "games.json").exists())

    def test_parse_bulk_lines(self) -> None:
        raw = (
            "1. Cyberpunk 2077 - 85.50 GB\n"
            "• GTA V (119.66 GB)\n"
            "Elden Ring\t69.16\n"
            "Hollow Knight | 900 MB\n"
            "2) Cyberpunk 2077 - 86.0 GB\n"
            "# komen\n"
            "Bad line"
        )
        parsed = parse_bulk_lines(raw)
        self.assertEqual(
            parsed,
            [
                ("Cyberpunk 2077", 86.0),
                ("GTA V", 119.66),
                ("Elden Ring", 69.16),
                ("Hollow Knight", 0.9),
            ],
        )

    def test_parse_requirements_html(self) -> None:
        sample = (
            "<strong>Minimum:</strong><ul>"
            "<li><strong>Processor:</strong> Core i5-10400 or Ryzen 5 3600</li>"
            "<li><strong>Memory:</strong> 16 GB RAM</li>"
            "<li><strong>Graphics:</strong> GeForce GTX 1660 or Radeon RX 580</li></ul>"
        )
        req = parse_requirements_html(sample, self.cpus, self.gpus, fallback_tier="min")
        self.assertEqual(req["ram_gb"], 16)
        self.assertGreaterEqual(req["cpu_score"], 10000)
        self.assertGreaterEqual(req["gpu_score"], 7500)

    def test_autofill_cyberpunk_live(self) -> None:
        res = autofill_game_from_steam("Cyberpunk 2077", 85.5, self.cpus, self.gpus)
        self.assertTrue(res["steam_found"])
        g = res["game"]
        self.assertEqual(g["title"], "Cyberpunk 2077")
        self.assertEqual(g["size_gb"], 85.5)
        self.assertIn("1091500/header.jpg", g["image"])
        self.assertGreaterEqual(g["min"]["ram_gb"], 8)
        self.assertGreaterEqual(g["rec"]["gpu_score"], g["min"]["gpu_score"])


if __name__ == "__main__":
    unittest.main()
