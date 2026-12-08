"""GitHub 기능. 이미 로그인된 gh CLI 를 부르며 토큰을 직접 다루지 않는다."""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .git import NET_TIMEOUT, git_run
from .proc import Result, build_env, run


class GitHubError(Exception):
    pass


def _gh(args: list[str], cwd: str | None = None, input: bytes | None = None) -> Result:
    return run(["gh", *args], cwd=cwd, input=input, timeout=NET_TIMEOUT)


def availability() -> tuple[bool, str]:
    """(쓸 수 있는지, 못 쓰는 이유)"""
    if not shutil.which("gh", path=build_env().get("PATH")):
        return False, "gh CLI 가 설치되어 있지 않아 GitHub 기능을 쓸 수 없습니다. https://cli.github.com 에서 설치하세요."
    if not _gh(["auth", "status"]).ok:
        return False, "gh CLI 에 로그인되어 있지 않아 GitHub 기능을 쓸 수 없습니다. 터미널에서 `gh auth login` 을 실행하세요."
    return True, ""


_REMOTE_RE = re.compile(r"github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/?$")


def parse_remote(url: str) -> str | None:
    """원격 주소에서 `owner/repo` 를 뽑는다. GitHub 주소가 아니면 None."""
    m = _REMOTE_RE.search(url.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def repo_slug(repo: Path | str) -> str | None:
    r = git_run(repo, "remote", "get-url", "origin")
    return parse_remote(r.text) if r.ok else None


def create_remote(repo: Path | str, name: str, description: str, private: bool, push: bool) -> str:
    """GitHub 저장소를 만들어 origin 으로 연결한다. push 가 참이면 첫 push 까지 한다."""
    args = ["repo", "create", name, "--private" if private else "--public",
            "--source", ".", "--remote", "origin"]
    if description.strip():
        args += ["--description", description.strip()]
    if push:
        args.append("--push")
    r = _gh(args, cwd=str(repo))
    if not r.ok:
        raise GitHubError(r.message)
    return r.text.strip().splitlines()[0] if r.text.strip() else ""


@dataclass
class RemoteRepo:
    name: str  # owner/repo
    url: str  # gh 에 설정된 방식(ssh 또는 https)의 클론 주소
    description: str
    private: bool


def list_repos(limit: int = 300) -> list[RemoteRepo]:
    """로그인한 계정의 GitHub 저장소 목록. 최근에 고친 것부터."""
    r = _gh(["repo", "list", "--limit", str(limit),
             "--json", "nameWithOwner,sshUrl,url,description,isPrivate"])
    if not r.ok:
        raise GitHubError(r.message)
    use_ssh = _gh(["config", "get", "git_protocol", "--host", "github.com"]).text.strip() == "ssh"
    return [RemoteRepo(d["nameWithOwner"], d["sshUrl"] if use_ssh else d["url"] + ".git",
                       d.get("description") or "", bool(d.get("isPrivate")))
            for d in json.loads(r.text)]


def add_ssh_key(public_key_file: Path | str, title: str) -> None:
    """공개 키를 GitHub 계정에 등록한다."""
    r = _gh(["ssh-key", "add", str(public_key_file), "--title", title])
    if not r.ok:
        message = r.message
        if "admin:public_key" in message:
            message += "\n\n터미널에서 `gh auth refresh -h github.com -s admin:public_key` 를 실행해 권한을 추가한 뒤 다시 시도하세요."
        raise GitHubError(message)


# ---------------------------------------------------------------- Pages

@dataclass
class PagesInfo:
    enabled: bool
    url: str = ""
    build_type: str = "legacy"  # legacy = 브랜치에서 배포, workflow = GitHub Actions
    branch: str = ""
    path: str = "/"
    status: str = ""


def _api(method: str, endpoint: str, body: dict | None = None) -> Result:
    args = ["api", "--method", method, "-H", "Accept: application/vnd.github+json", endpoint]
    data = None
    if body is not None:
        args += ["--input", "-"]
        data = json.dumps(body).encode("utf-8")
    return _gh(args, input=data)


def pages_get(slug: str) -> PagesInfo:
    r = _api("GET", f"repos/{slug}/pages")
    if not r.ok:
        if "HTTP 404" in r.err:
            return PagesInfo(enabled=False)
        raise GitHubError(r.message)
    d = json.loads(r.text)
    src = d.get("source") or {}
    return PagesInfo(True, d.get("html_url") or "", d.get("build_type") or "legacy",
                     src.get("branch") or "", src.get("path") or "/", d.get("status") or "")


def _pages_body(build_type: str, branch: str, path: str) -> dict:
    if build_type == "workflow":
        return {"build_type": "workflow"}
    if path not in ("/", "/docs"):
        raise GitHubError("Pages 폴더는 / 또는 /docs 만 고를 수 있습니다")
    if not branch:
        raise GitHubError("Pages 를 배포할 브랜치를 고르세요")
    return {"build_type": "legacy", "source": {"branch": branch, "path": path}}


def pages_apply(slug: str, build_type: str, branch: str = "", path: str = "/") -> PagesInfo:
    """Pages 를 켜거나(꺼져 있으면) 소스를 바꾼다."""
    body = _pages_body(build_type, branch, path)
    method = "PUT" if pages_get(slug).enabled else "POST"
    r = _api(method, f"repos/{slug}/pages", body)
    if not r.ok:
        raise GitHubError(r.message)
    return pages_get(slug)


def pages_disable(slug: str) -> None:
    r = _api("DELETE", f"repos/{slug}/pages")
    if not r.ok and "HTTP 404" not in r.err:
        raise GitHubError(r.message)
