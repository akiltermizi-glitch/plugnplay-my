"""Sync web assets, commit & push main, and publish web/ to gh-pages branch."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"
DATA_DIR = ROOT_DIR / "data"


def run(cmd: list[str], cwd: Path = ROOT_DIR, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, check=check)


def sync_files() -> None:
    """Ensure web/config.json and web/data/*.json match root config.json and data/*.json."""
    shutil.copy2(ROOT_DIR / "config.json", WEB_DIR / "config.json")
    for fname in ("games.json", "cpus.json", "gpus.json"):
        src = DATA_DIR / fname
        if src.exists():
            shutil.copy2(src, WEB_DIR / "data" / fname)


def publish() -> None:
    sync_files()

    # Stage and commit any changes on main
    run(["git", "add", "-A"])
    status = run(["git", "status", "--porcelain"])
    if status.stdout.strip():
        run(["git", "commit", "-m", "Kemaskini katalog & tetapan Plugnplay.MY"])
    run(["git", "push", "-u", "origin", "main"])
    print("[OK] Branch 'main' berjaya dihantar ke GitHub.")

    # Publish ONLY web/ contents to gh-pages branch via temporary worktree
    remote_url = run(["git", "remote", "get-url", "origin"]).stdout.strip()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        run(["git", "init", "-b", "gh-pages"], cwd=tmp_path)
        name = run(["git", "config", "user.name"]).stdout.strip() or "Plugnplay.MY"
        email = run(["git", "config", "user.email"]).stdout.strip() or "admin@plugnplay.my"
        run(["git", "config", "user.name", name], cwd=tmp_path)
        run(["git", "config", "user.email", email], cwd=tmp_path)

        for item in WEB_DIR.iterdir():
            dest = tmp_path / item.name
            if item.is_dir():
                shutil.copytree(item, dest)
            else:
                shutil.copy2(item, dest)

        # Disable Jekyll so assets/ and JSON files serve cleanly as-is
        (tmp_path / ".nojekyll").write_text("", encoding="utf-8")

        run(["git", "add", "-A"], cwd=tmp_path)
        run(["git", "commit", "-m", "Deploy Plugnplay.MY web & catalog"], cwd=tmp_path)
        run(["git", "remote", "add", "origin", remote_url], cwd=tmp_path)
        run(["git", "push", "-f", "origin", "gh-pages"], cwd=tmp_path)

    print("[OK] Branch 'gh-pages' (laman web + katalog online) berjaya diterbitkan.")


if __name__ == "__main__":
    publish()
