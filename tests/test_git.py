import subprocess

from conftest import commit, g, remote_change, write

from repo_sync.core import git as G


def test_find_repos_skips_inside_and_hidden(tmp_path):
    for p in ["a", "group/b", "group/deep/c", ".hidden/d", "node_modules/e", "a/inner"]:
        (tmp_path / p).mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(tmp_path / p)], check=True)
    (tmp_path / "plain").mkdir()
    found = [p.relative_to(tmp_path).as_posix() for p in G.find_repos(tmp_path)]
    assert found == ["a", "group/b", "group/deep/c"]


def test_repo_of_picks_innermost(tmp_path):
    repos = [tmp_path / "a", tmp_path / "a2"]
    assert G.repo_of(tmp_path / "a" / "x" / "y.txt", repos) == tmp_path / "a"
    assert G.repo_of(tmp_path / "a", repos) == tmp_path / "a"
    assert G.repo_of(tmp_path / "zzz", repos) is None


def test_status_clean_and_changes(world):
    st = G.get_status(world.mine)
    assert (st.branch, st.upstream, st.ahead, st.behind, st.dirty) == ("main", "origin/main", 0, 0, False)
    assert G.status_text(st) == "최신" and G.skip_reason(st) is None

    write(world.mine, "a.txt", "changed\n")
    write(world.mine, "새 파일.txt", "x\n")
    write(world.mine, "s.txt", "s\n")
    g(world.mine, "add", "s.txt")
    st = G.get_status(world.mine)
    assert [(c.path, c.code) for c in st.staged] == [("s.txt", "A")]
    assert sorted((c.path, c.code) for c in st.unstaged) == [("a.txt", "M"), ("새 파일.txt", "?")]
    assert st.untracked == ["새 파일.txt"]
    assert G.status_text(st) == "변경 3"


def test_status_ahead_behind(world):
    commit(world.mine, "b.txt", "b\n")
    remote_change(world, "c.txt", "c\n")
    g(world.mine, "fetch", "-q")
    st = G.get_status(world.mine)
    assert (st.ahead, st.behind) == (1, 1)
    assert G.status_text(st) == "↑1  ↓1"


def test_status_rename(world):
    g(world.mine, "mv", "a.txt", "b.txt")
    st = G.get_status(world.mine)
    assert [(c.path, c.code, c.orig) for c in st.staged] == [("b.txt", "R", "a.txt")]


def test_skip_reasons(world):
    g(world.mine, "switch", "-q", "-c", "feature")
    assert G.skip_reason(G.get_status(world.mine)) == "추적 브랜치 없음"
    g(world.mine, "switch", "-q", "--detach")
    assert G.skip_reason(G.get_status(world.mine)) == "분리된 HEAD"


def test_skip_merge_in_progress(world):
    remote_change(world, "a.txt", "theirs\n")
    commit(world.mine, "a.txt", "mine\n")
    g(world.mine, "fetch", "-q")
    subprocess.run(["git", "merge", "origin/main"], cwd=world.mine, capture_output=True)
    st = G.get_status(world.mine)
    assert st.in_progress == "merge" and st.conflicted == ["a.txt"]
    assert G.skip_reason(st) == "병합 진행 중"
    assert G.status_text(st).startswith("충돌 1")


def test_skip_rebase_in_progress(world):
    remote_change(world, "a.txt", "theirs\n")
    commit(world.mine, "a.txt", "mine\n")
    g(world.mine, "fetch", "-q")
    subprocess.run(["git", "rebase", "origin/main"], cwd=world.mine, capture_output=True)
    assert G.skip_reason(G.get_status(world.mine)) == "리베이스 진행 중"


def test_status_empty_repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path / "e")], check=True)
    st = G.get_status(tmp_path / "e")
    assert st.has_commits is False and st.branch == "main" and st.upstream is None
    assert G.log(tmp_path / "e") == []


def test_log_and_commit_detail(world):
    commit(world.mine, "b.txt", "b\n", "둘째 커밋")
    commits = G.log(world.mine)
    assert [c.subject for c in commits] == ["둘째 커밋", "first"]
    assert "main" in commits[0].refs and commits[0].graph == "*"
    files = G.commit_files(world.mine, commits[0].sha)
    assert [(f.path, f.code) for f in files] == [("b.txt", "A")]
    assert "+b" in G.commit_diff(world.mine, commits[0].sha, "b.txt")
    # 부모가 없는 첫 커밋
    assert [(f.path, f.code) for f in G.commit_files(world.mine, commits[1].sha)] == [("a.txt", "A")]
    assert "+one" in G.commit_diff(world.mine, commits[1].sha)


def test_stage_unstage_commit(world):
    write(world.mine, "a.txt", "changed\n")
    write(world.mine, "new.txt", "n\n")
    assert "+changed" in G.working_diff(world.mine, "a.txt", staged=False)
    assert G.working_diff(world.mine, "new.txt", staged=False, untracked=True) == "+n\n"
    G.stage(world.mine, ["a.txt", "new.txt"])
    assert len(G.get_status(world.mine).staged) == 2
    assert "+changed" in G.working_diff(world.mine, "a.txt", staged=True)
    G.unstage(world.mine, ["new.txt"])
    st = G.get_status(world.mine)
    assert [c.path for c in st.staged] == ["a.txt"] and st.untracked == ["new.txt"]
    G.commit(world.mine, "메시지")
    assert g(world.mine, "log", "-1", "--format=%s") == "메시지"
    assert G.get_status(world.mine).untracked == ["new.txt"]


def test_unstage_before_first_commit(tmp_path):
    repo = tmp_path / "e"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    write(repo, "x.txt", "x\n")
    G.stage(repo, ["x.txt"])
    G.unstage(repo, ["x.txt"])
    st = G.get_status(repo)
    assert st.staged == [] and st.untracked == ["x.txt"]


def test_branches(world):
    G.create_branch(world.mine, "feature")
    names = {(b.name, b.remote, b.current) for b in G.branches(world.mine)}
    assert names == {("feature", False, True), ("main", False, False), ("origin/main", True, False)}
    main = next(b for b in G.branches(world.mine) if b.name == "main")
    assert main.upstream == "origin/main"
    G.switch_branch(world.mine, main)
    assert G.get_status(world.mine).branch == "main"
    G.create_branch(world.mine, "idle", switch=False)
    assert G.get_status(world.mine).branch == "main"

    # 원격에만 있는 브랜치로 전환하면 추적 브랜치가 만들어진다
    g(world.other, "switch", "-q", "-c", "remote-only")
    g(world.other, "push", "-q", "-u", "origin", "remote-only")
    g(world.mine, "fetch", "-q")
    rb = next(b for b in G.branches(world.mine) if b.name == "origin/remote-only")
    G.switch_branch(world.mine, rb)
    st = G.get_status(world.mine)
    assert (st.branch, st.upstream) == ("remote-only", "origin/remote-only")
