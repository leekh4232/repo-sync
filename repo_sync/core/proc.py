"""외부 명령(git, gh) 실행. 화면 코드와 분리해 테스트에서 바꿔 끼울 수 있게 한다."""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

# Finder 에서 띄운 맥 앱은 PATH 가 /usr/bin:/bin 뿐이라 Homebrew 의 gh·git 을 못 찾는다.
_MAC_EXTRA_PATHS = ["/opt/homebrew/bin", "/usr/local/bin"]


@dataclass
class Result:
    code: int
    out: bytes
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0

    @property
    def text(self) -> str:
        return self.out.decode("utf-8", errors="replace")

    @property
    def message(self) -> str:
        """실패 이유로 보여 줄 글. git 은 이유를 stdout 에 쓰기도 한다."""
        return (self.err.strip() or self.text.strip() or f"종료 코드 {self.code}")


def build_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    if sys.platform == "darwin":
        parts = env.get("PATH", "").split(os.pathsep)
        env["PATH"] = os.pathsep.join(parts + [p for p in _MAC_EXTRA_PATHS if p not in parts])
    env.update(extra or {})
    return env


def run(args: list[str], cwd: str | None = None, input: bytes | None = None,
        timeout: float | None = None, env: dict[str, str] | None = None) -> Result:
    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW  # 콘솔 창이 깜빡이지 않게
    if input is None:
        kwargs["stdin"] = subprocess.DEVNULL
    try:
        p = subprocess.run(args, cwd=cwd, input=input, capture_output=True,
                           timeout=timeout, env=build_env(env), **kwargs)
    except FileNotFoundError:
        return Result(127, b"", f"{args[0]} 명령을 찾을 수 없습니다")
    except subprocess.TimeoutExpired:
        return Result(124, b"", f"{args[0]} 명령이 {int(timeout or 0)}초 안에 끝나지 않았습니다")
    return Result(p.returncode, p.stdout, p.stderr.decode("utf-8", errors="replace"))
