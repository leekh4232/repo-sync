"""저장소·파일을 프로그램 밖(파일 관리자, 터미널, GitHub)에서 열기."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from . import github as GH
from .proc import build_env

REVEAL_LABEL = {"darwin": "Finder 에서 열기", "win32": "탐색기에서 열기"}.get(sys.platform, "파일 관리자에서 열기")


def _spawn(args: list[str]) -> None:
    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    subprocess.Popen(args, env=build_env(), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)


def reveal_command(path: Path, platform: str = sys.platform) -> list[str]:
    """파일 관리자에서 그 항목을 고른 채로 여는 명령."""
    if platform == "darwin":
        return ["open", "-R", str(path)]
    if platform == "win32":
        return ["explorer", f"/select,{path}"]
    return ["xdg-open", str(path if path.is_dir() else path.parent)]


def terminal_command(folder: Path, platform: str = sys.platform) -> list[str]:
    """그 폴더에서 터미널을 여는 명령."""
    if platform == "darwin":
        return ["open", "-a", "Terminal", str(folder)]
    if platform == "win32":
        if shutil.which("wt"):
            return ["wt", "-d", str(folder)]
        return ["cmd", "/c", "start", "", "/D", str(folder), "cmd"]
    return ["x-terminal-emulator", f"--working-directory={folder}"]


def reveal(path: Path) -> None:
    _spawn(reveal_command(Path(path)))


def open_terminal(path: Path) -> None:
    path = Path(path)
    _spawn(terminal_command(path if path.is_dir() else path.parent))


def github_url(repo: Path) -> str | None:
    """origin 이 GitHub 저장소면 그 웹 주소."""
    slug = GH.repo_slug(repo)
    return f"https://github.com/{slug}" if slug else None
