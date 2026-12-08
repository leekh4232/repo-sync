"""주 창."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QMainWindow, QSizePolicy, QSplitter,
                               QVBoxLayout, QWidget)

from .. import __version__
from ..core import git as G
from ..core import github as GH
from ..core import settings
from ..core import sync as S
from .common import button, label, run_async
from .dialogs import ConflictDialog, CreateDialog, SyncDialog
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
            ("홈 폴더 변경", "관리할 홈 폴더를 바꿈", self.choose_home, ""),
            ("원격 확인", "모든 저장소를 fetch 해 앞섬·뒤처짐을 새로 계산", lambda: self.refresh(fetch=True), ""),
            ("새로 고침", "홈 폴더를 다시 훑어 상태를 읽음", self.refresh, ""),
            ("＋  새 저장소", "홈 폴더에 새 저장소 만들기", self.open_create, ""),
            ("⟳  일괄 동기화", "모든(또는 체크한) 저장소를 pull → 커밋 → push", self.open_sync, "primary"),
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

    def open_create(self) -> None:
        dialog = CreateDialog(self, self.home, self.gh_state)
        if dialog.exec():
            self.refresh()

    def open_conflict(self, repo: Path, message: str | None, push: bool) -> None:
        ConflictDialog(self, repo, message, push).exec()
        self.panel.reload()
