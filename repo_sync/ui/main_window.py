"""주 창."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLineEdit, QMainWindow,
                               QSizePolicy, QSplitter, QVBoxLayout, QWidget)

from .. import __version__
from ..core import git as G
from ..core import github as GH
from ..core import settings
from ..core import ssh as SSH
from ..core import sync as S
from ..core.sync import Outcome
from .common import button, label, run_async, warn
from .dialogs import CloneDialog, ConflictDialog, CreateDialog, SshDialog, SyncDialog
from .explorer import Explorer
from .repo_panel import RepoPanel


class MainWindow(QMainWindow):
    def __init__(self, home: Path):
        super().__init__()
        self.home = home
        self.gh_state: tuple[bool, str] | None = None
        self._scan_id = 0
        self.setWindowTitle(f"repo-sync {__version__}")
        self.resize(1360, 840)

        self.home_label = label(name="chip")
        self.home_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label("repo-sync", "brand"))
        head.addSpacing(6)
        head.addWidget(self.home_label, 1)
        for text, tip, slot, kind in (
            ("SSH 키", "SSH 키(인증서)를 만들거나 사용할 키를 지정", self.open_ssh, ""),
            ("홈 폴더 변경", "관리할 홈 폴더를 바꿈", self.choose_home, ""),
            ("원격 확인", "모든 저장소를 fetch 해 앞섬·뒤처짐을 새로 계산", lambda: self.refresh(fetch=True), ""),
            ("새로 고침", "홈 폴더를 다시 훑어 상태를 읽음", self.refresh, ""),
            ("↓  클론", "원격 저장소를 홈 폴더로 받기", self.open_clone, ""),
            ("＋  새 저장소", "홈 폴더에 새 저장소 만들기", self.open_create, ""),
            ("⟳  일괄 작업", "모든(또는 체크한) 저장소를 동기화·pull·커밋·push", self.open_sync, "primary"),
        ):
            b = button(text, lambda _checked=False, s=slot: s(), kind)
            b.setToolTip(tip)
            head.addWidget(b)

        self.explorer = Explorer()
        self.panel = RepoPanel()
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(12)
        split.setChildrenCollapsible(False)
        split.addWidget(self.explorer)
        split.addWidget(self.panel)
        split.setSizes([440, 920])
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(16, 14, 16, 4)
        lay.setSpacing(12)
        lay.addLayout(head)
        lay.addWidget(split, 1)
        self.setCentralWidget(central)

        self.explorer.repoChanged.connect(self.panel.set_repo)
        self.explorer.fileSelected.connect(lambda p: self.panel.show_file(p, switch=False))
        self.explorer.fileOpened.connect(lambda p: self.panel.show_file(p, switch=True))
        self.panel.statusChanged.connect(self._repo_status_changed)
        self.panel.conflictRequested.connect(self.open_conflict)
        self.explorer.actionRequested.connect(self.run_repo_action)
        self.explorer.sshKeyRequested.connect(self.choose_repo_ssh_key)

        self._apply_home()
        run_async(GH.availability, self._gh_checked)

    # ------------------------------------------------------------ 홈 폴더와 훑기

    def _apply_home(self) -> None:
        self.home_label.setText(f"홈 폴더  {self.home}")
        self.home_label.setToolTip(str(self.home))
        self.explorer.set_home(self.home)
        self.refresh()

    def choose_home(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "홈 폴더 선택", str(self.home))
        if chosen and Path(chosen) != self.home:
            self.home = Path(chosen)
            settings.set_home(self.home)
            self._apply_home()

    def refresh(self, fetch: bool = False) -> None:
        home = self.home
        self._scan_id += 1
        scan_id = self._scan_id
        self.statusBar().showMessage("원격을 확인하는 중…" if fetch else "저장소를 훑는 중…")

        def work():
            repos = G.find_repos(home)
            with ThreadPoolExecutor(max_workers=8) as pool:
                if fetch:
                    list(pool.map(S.fetch_repo, repos))
                return list(pool.map(G.get_status, repos))

        run_async(work, lambda statuses: self._scanned(scan_id, statuses),
                  lambda msg: self.statusBar().showMessage(f"훑기 실패: {msg}"))

    def _scanned(self, scan_id: int, statuses: list[G.RepoStatus]) -> None:
        if scan_id != self._scan_id:
            return  # 더 새로운 훑기가 진행 중
        self.explorer.set_repos(statuses)
        self._show_summary()
        if self.panel.repo and self.panel.repo not in self.explorer.statuses:
            self.panel.set_repo(None)

    def _show_summary(self) -> None:
        sts = list(self.explorer.statuses.values())
        self.statusBar().showMessage(
            f"저장소 {len(sts)}개 · 변경 있음 {sum(s.dirty for s in sts)}"
            f" · 앞섬 {sum(s.ahead > 0 for s in sts)} · 뒤처짐 {sum(s.behind > 0 for s in sts)}"
            f" · 충돌 {sum(bool(s.conflicted) or s.in_progress is not None for s in sts)}")

    def _repo_status_changed(self, st: G.RepoStatus) -> None:
        self.explorer.update_status(st)
        self._show_summary()

    def _gh_checked(self, state: tuple[bool, str]) -> None:
        self.gh_state = state
        self.panel.set_gh_state(state)

    # ------------------------------------------------------------ 대화 상자

    def open_sync(self) -> None:
        SyncDialog(self, self.home, self.explorer.checked_repos()).exec()
        self.refresh()
        self.panel.reload()

    def open_ssh(self) -> None:
        SshDialog(self, self.gh_state).exec()

    def choose_repo_ssh_key(self, repo: Path, choose: bool) -> None:
        """저장소 하나에만 쓸 SSH 키를 고르게 하거나(choose), 지정을 푼다."""
        path = None
        if choose:
            start = SSH.ssh_dir() if SSH.ssh_dir().is_dir() else Path.home()
            path, _ = QFileDialog.getOpenFileName(self, f"{repo.name} — SSH 개인 키 파일 선택", str(start))
            if not path:
                return
        self.set_repo_ssh_key(repo, path)

    def set_repo_ssh_key(self, repo: Path, path: Path | str | None) -> None:
        try:
            SSH.set_repo_key(repo, path)
        except SSH.SshError as e:
            warn(self, f"{repo.name}: SSH 키", str(e))
            return
        self.explorer.update_status(G.get_status(repo))
        self.statusBar().showMessage(f"{repo.name}: 이 저장소는 이제 {Path(path).name} 키를 씁니다." if path
                                     else f"{repo.name}: 저장소의 키 지정을 풀었습니다.")

    def open_clone(self) -> None:
        dialog = CloneDialog(self, self.home, self.gh_state)
        if dialog.exec():
            self.statusBar().showMessage(f"받았습니다: {dialog.cloned}")
            self.refresh()

    def open_create(self) -> None:
        dialog = CreateDialog(self, self.home, self.gh_state)
        if dialog.exec():
            self.refresh()

    def run_repo_action(self, repo: Path, action: str, message: str | None = None) -> None:
        """저장소 하나에 작업(동기화·pull·커밋·push·커밋+push)을 한다."""
        name, needs_message = S.ACTIONS[action]
        if needs_message and message is None:
            message, ok = QInputDialog.getText(self, f"{repo.name} — {name}", "커밋 메시지",
                                               QLineEdit.EchoMode.Normal, S.default_commit_message())
            if not ok or not message.strip():
                return
        message = (message or "").strip()
        # 저장소 하나를 직접 고른 push 는 추적 브랜치가 없으면 origin 에 올리며 추적을 건다
        job = (lambda: S.push_repo(repo)) if action == "push" else (lambda: S.run_action(repo, action, message))
        self.statusBar().showMessage(f"{repo.name}: {name} 하는 중…")
        run_async(job, lambda r: self._repo_action_done(action, message, r),
                  lambda msg: self._repo_action_done(action, message, S.SyncResult(repo, Outcome.FAILED, msg)))

    def _repo_action_done(self, action: str, message: str, result: S.SyncResult) -> None:
        repo = result.path
        self.explorer.update_status(G.get_status(repo))
        if self.panel.repo == repo:
            self.panel.reload()
        self.statusBar().showMessage(f"{repo.name}: {result.outcome.value} — {result.detail}")
        if result.outcome is Outcome.CONFLICT:
            full = action == "sync"
            self.open_conflict(repo, message if full else None, full)
            self.explorer.update_status(G.get_status(repo))
        elif result.outcome is not Outcome.SUCCESS:
            warn(self, f"{repo.name}: {result.outcome.value}", result.detail)

    def open_conflict(self, repo: Path, message: str | None, push: bool) -> None:
        ConflictDialog(self, repo, message, push).exec()
        self.panel.reload()
