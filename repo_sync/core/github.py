"""GitHub 기능(저장소 만들기, Pages, 릴리스). 이미 로그인된 gh CLI 를 부르며 토큰을 직접 다루지 않는다."""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .git import NET_TIMEOUT, create_tag, git_run, push_tag
from .proc import Result, build_env, run


class GitHubError(Exception):
    pass


def _gh(args: list[str], cwd: str | None = None, input: bytes | None = None,
        timeout: float = NET_TIMEOUT) -> Result:
    return run(["gh", *args], cwd=cwd, input=input, timeout=timeout)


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


# ---------------------------------------------------------------- 릴리스

UPLOAD_TIMEOUT = 1800  # 첨부 파일을 올리는 릴리스 만들기


@dataclass
class Release:
    tag: str
    name: str
    draft: bool
    prerelease: bool
    latest: bool
    published: str  # 2026-12-09, 초안이면 빈 글

    @property
    def state(self) -> str:
        return "초안" if self.draft else "사전 릴리스" if self.prerelease else "최신" if self.latest else ""


def release_url(slug: str, tag: str) -> str:
    return f"https://github.com/{slug}/releases/tag/{tag}"


def release_list(slug: str, limit: int = 50) -> list[Release]:
    """GitHub 릴리스 목록, 최근 것이 먼저."""
    r = _gh(["release", "list", "--repo", slug, "--limit", str(limit),
             "--json", "tagName,name,isDraft,isPrerelease,isLatest,publishedAt"])
    if not r.ok:
        raise GitHubError(r.message)
    return [Release(d["tagName"], d.get("name") or "", bool(d.get("isDraft")), bool(d.get("isPrerelease")),
                    bool(d.get("isLatest")), (d.get("publishedAt") or "")[:10])
            for d in json.loads(r.text)]


_VERSION_RE = re.compile(r"^(v?)(\d+)\.(\d+)\.(\d+)$")


def suggest_tag(tags: list[str]) -> str:
    """다음 릴리스에 붙일 태그 이름. 가장 최근의 X.Y.Z 꼴 태그에서 끝자리를 하나 올린다."""
    for tag in tags:
        m = _VERSION_RE.match(tag)
        if m:
            return f"{m.group(1)}{m.group(2)}.{m.group(3)}.{int(m.group(4)) + 1}"
    return "v0.1.0"


def release_create(repo: Path | str, slug: str, tag: str, title: str = "", notes: str = "",
                   generate_notes: bool = True, prerelease: bool = False, draft: bool = False,
                   files: list[str] | None = None) -> str:
    """태그를 원격에 올리고 그 태그로 GitHub 릴리스를 만든다. 릴리스 주소를 돌려준다.

    태그가 이 컴퓨터에 없으면 지금 커밋(HEAD)에 붙인다. 실패하면 GitError 또는 GitHubError.
    """
    tag = tag.strip()
    if not tag:
        raise GitHubError("태그 이름을 입력하세요")
    missing = [f for f in files or [] if not Path(f).is_file()]
    if missing:
        raise GitHubError("첨부할 파일이 없습니다: " + ", ".join(missing))
    if not git_run(repo, "rev-parse", "-q", "--verify", f"refs/tags/{tag}").ok:
        create_tag(repo, tag, "HEAD")
    push_tag(repo, tag)
    args = ["release", "create", tag, "--repo", slug, "--verify-tag", "--title", title.strip() or tag,
            "--notes", notes.strip()]
    if generate_notes:
        args.append("--generate-notes")
    if prerelease:
        args.append("--prerelease")
    if draft:
        args.append("--draft")
    r = _gh(args + list(files or []), timeout=UPLOAD_TIMEOUT)
    if not r.ok:
        raise GitHubError(f"태그 {tag} 는 원격에 올렸지만 릴리스를 만들지 못했습니다: {r.message}")
    return release_url(slug, tag)
