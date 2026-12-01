"""Upload dist/Plugnplay.MY.exe to GitHub Releases so the website download button always serves the latest .exe."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
EXE_PATH = ROOT_DIR / "dist" / "Plugnplay.MY.exe"
RELEASE_TAG = "v2.0"
RELEASE_TITLE = "Plugnplay.MY PC Game Checker (Windows Portable)"


def find_gh() -> str:
    local_gh = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "gh-cli" / "bin" / "gh.exe"
    if local_gh.exists():
        return str(local_gh)
    path_gh = shutil.which("gh")
    if path_gh:
        return path_gh
    prog_gh = Path(r"C:\Program Files\GitHub CLI\gh.exe")
    if prog_gh.exists():
        return str(prog_gh)
    raise FileNotFoundError("GitHub CLI (gh.exe) tidak dijumpai.")


def publish_exe_release(exe_path: Path = EXE_PATH) -> str:
    """Create or update GitHub Release and upload Plugnplay.MY.exe."""
    if not exe_path.exists():
        raise FileNotFoundError(f"Fail tidak dijumpai: {exe_path}. Jalankan build_exe.bat dahulu.")

    gh = find_gh()
    view = subprocess.run([gh, "release", "view", RELEASE_TAG], cwd=str(ROOT_DIR), capture_output=True, text=True)
    if view.returncode == 0:
        subprocess.run(
            [gh, "release", "upload", RELEASE_TAG, str(exe_path), "--clobber"],
            cwd=str(ROOT_DIR),
            check=True,
            capture_output=True,
            text=True,
        )
    else:
        subprocess.run(
            [
                gh,
                "release",
                "create",
                RELEASE_TAG,
                str(exe_path),
                "--title",
                RELEASE_TITLE,
                "--notes",
                "Aplikasi Windows portabel Plugnplay.MY untuk Auto-Scan PC sebelum beli HDD 500GB.",
                "--latest",
            ],
            cwd=str(ROOT_DIR),
            check=True,
            capture_output=True,
            text=True,
        )

    url_proc = subprocess.run(
        [gh, "release", "view", RELEASE_TAG, "--json", "url", "--jq", ".url"],
        cwd=str(ROOT_DIR),
        check=True,
        capture_output=True,
        text=True,
    )
    release_url = url_proc.stdout.strip()
    print(f"[OK] Plugnplay.MY.exe berjaya dimuat naik ke GitHub Release: {release_url}")
    return release_url


if __name__ == "__main__":
    publish_exe_release()
