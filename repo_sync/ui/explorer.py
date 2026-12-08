"""왼쪽 패널: 저장소 목록과 파일 탐색."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QFileIconProvider, QHBoxLayout, QLabel, QMenu, QSizePolicy,
                               QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core.git import RepoStatus, repo_of, skip_reason, status_text
from ..core.sync import ACTIONS
from .common import BADGES, BLUE, GRAY, GREEN, ORANGE, RED, BadgeDelegate

_PATH = Qt.ItemDataRole.UserRole
_HIDDEN = {".git", ".DS_Store"}


def status_badges(st: RepoStatus) -> list[tuple[str, object]]:
    """저장소 상태를 색 배지로 나눈다."""
    if st.error:
        return [("읽기 실패", RED)]
    out = []
    if st.conflicted:
        out.append((f"충돌 {len(st.conflicted)}", RED))
    elif st.in_progress:
        out.append((skip_reason(st), RED))
    elif st.change_count:
        out.append((f"변경 {st.change_count}", ORANGE))
    if st.ahead:
        out.append((f"↑ {st.ahead}", BLUE))
    if st.behind:
        out.append((f"↓ {st.behind}", BLUE))
    if st.branch is None:
        out.append(("분리된 HEAD", GRAY))
    elif st.upstream is None:
        out.append(("추적 없음", GRAY))
    out = out or [("최신", GREEN)]
    if st.ssh_key:  # 칸이 좁아도 잘리지 않게 짧게, 맨 앞에. 어떤 키인지는 말풍선에 적는다
        out.insert(0, ("키", GRAY))
    return out


class Explorer(QWidget):
    repoChanged = Signal(object)  # Path | None
    fileSelected = Signal(object)  # Path
    fileOpened = Signal(object)  # Path, 두 번 눌러 연 파일
    actionRequested = Signal(object, str)  # 저장소, 작업 종류(sync / pull / commit / push / commit_push)
    sshKeyRequested = Signal(object, bool)  # 저장소, True 지정 / False 해제

    def __init__(self):
        super().__init__()
        self.home: Path | None = None
        self.root: Path | None = None  # None 이면 저장소 목록
        self.statuses: dict[Path, RepoStatus] = {}
        self.checked: set[Path] = set()
        self._history: list[Path | None] = []
        self._repo: Path | None = None
        self._icons = QFileIconProvider()
        self._filling = False

        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.back_btn = QToolButton(text="←  뒤로")
        self.up_btn = QToolButton(text="↑  위로")
        self.home_btn = QToolButton(text="☰  저장소 목록")
        for b in (self.back_btn, self.up_btn, self.home_btn):
            b.setObjectName("nav")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_btn.clicked.connect(self.go_back)
        self.up_btn.clicked.connect(self.go_up)
        self.home_btn.clicked.connect(lambda: self.navigate(None))
        nav = QHBoxLayout()
        for b in (self.back_btn, self.up_btn, self.home_btn):
            nav.addWidget(b)
        nav.addStretch()

        self.path_label = QLabel()
        self.path_label.setObjectName("muted")
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # 긴 경로가 왼쪽 패널을 밀어 넓히지 않게 한다
        self.path_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.check_all = QCheckBox("전체 선택 (일괄 동기화 대상)")
        self.check_all.clicked.connect(self._toggle_all)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["이름", "상태"])
        self.tree.setObjectName("flat")
        self.tree.setColumnWidth(0, 250)
        self.tree.setItemDelegateForColumn(1, BadgeDelegate(self.tree))
        self.tree.setUniformRowHeights(True)
        self.tree.itemExpanded.connect(self._expand)
        self.tree.itemDoubleClicked.connect(self._double_clicked)
        self.tree.currentItemChanged.connect(self._current_changed)
        self.tree.itemChanged.connect(self._item_changed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.addLayout(nav)
        lay.addWidget(self.path_label)
        lay.addWidget(self.check_all)
        lay.addWidget(self.tree)

    # ------------------------------------------------------------ 바깥에서 부르는 것

    def set_home(self, home: Path) -> None:
        self.home = home
        self.statuses = {}
        self.checked.clear()
        self._history.clear()
        self.root = None
        self._populate()

    def set_repos(self, statuses: list[RepoStatus]) -> None:
        """새로 훑은 결과를 반영한다. 저장소 구성이 같으면 펼친 상태를 유지하고 상태 글자만 바꾼다."""
        same = list(self.statuses) == [s.path for s in statuses]
        self.statuses = {s.path: s for s in statuses}
        self.checked &= set(self.statuses)
        if same:
            self._refresh_status_cells()
        else:
            self._populate()

    def update_status(self, st: RepoStatus) -> None:
        if st.path in self.statuses:
            self.statuses[st.path] = st
            self._refresh_status_cells()

    def checked_repos(self) -> list[Path]:
        return [p for p in self.statuses if p in self.checked]

    def current_repo(self) -> Path | None:
        return self._repo

    # ------------------------------------------------------------ 이동

    def navigate(self, root: Path | None, record: bool = True) -> None:
        if root == self.root:
            return
        if record:
            self._history.append(self.root)
        self.root = root
        self._populate()

    def go_back(self) -> None:
        if self._history:
            self.navigate(self._history.pop(), record=False)

    def go_up(self) -> None:
        if self.root is None:
            return
        parent = self.root.parent
        inside = self.home is not None and self.home in parent.parents
        self.navigate(parent if inside else None)

    # ------------------------------------------------------------ 그리기

    def _populate(self) -> None:
        self._filling = True
        self.tree.clear()
        at_home = self.root is None
        if at_home:
            for path, st in self.statuses.items():
                item = self._make_item(path, True, str(path.relative_to(self.home)))
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Checked if path in self.checked
                                   else Qt.CheckState.Unchecked)
                self.tree.addTopLevelItem(item)
        else:
            for item in self._entries(self.root):
                self.tree.addTopLevelItem(item)
        self._filling = False
        self.check_all.setVisible(at_home)
        self._sync_check_all()
        self.back_btn.setEnabled(bool(self._history))
        self.up_btn.setEnabled(not at_home)
        self.home_btn.setEnabled(not at_home)
        self.path_label.setText(str(self.home if at_home else self.root) if self.home else "")
        self.path_label.setToolTip(self.path_label.text())
        if at_home:  # 목록으로 돌아와도 보고 있던 저장소는 그대로 둔다
            self._set_repo(self._repo if self._repo in self.statuses else None)
        else:
            self._set_repo(repo_of(self.root, list(self.statuses)))

    def _make_item(self, path: Path, is_dir: bool, label: str | None = None) -> QTreeWidgetItem:
        item = QTreeWidgetItem([label or path.name, ""])
        item.setData(0, _PATH, path)
        kind = QFileIconProvider.IconType.Folder if is_dir else QFileIconProvider.IconType.File
        item.setIcon(0, self._icons.icon(kind))
        if is_dir:
            item.addChild(QTreeWidgetItem(["…"]))  # 펼칠 때 실제 내용으로 바꾼다
        self._paint_status(item)
        return item

    def _entries(self, folder: Path) -> list[QTreeWidgetItem]:
        try:
            entries = [e for e in os.scandir(folder) if e.name not in _HIDDEN]
        except OSError:
            return []
        entries.sort(key=lambda e: (not e.is_dir(), e.name.lower()))
        return [self._make_item(Path(e.path), e.is_dir()) for e in entries]

    def _paint_status(self, item: QTreeWidgetItem) -> None:
        st = self.statuses.get(item.data(0, _PATH))
        if st:
            item.setText(1, status_text(st))
            item.setData(1, BADGES, status_badges(st))
            tip = st.error or (f"브랜치 {st.branch}" if st.branch else "분리된 HEAD")
            item.setToolTip(1, f"{tip}\n이 저장소의 SSH 키  {st.ssh_key}" if st.ssh_key else tip)

    def _refresh_status_cells(self) -> None:
        self._filling = True
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item.data(0, _PATH) is not None:
                self._paint_status(item)
            stack.extend(item.child(i) for i in range(item.childCount()))
        self._filling = False

    # ------------------------------------------------------------ 이벤트

    def _expand(self, item: QTreeWidgetItem) -> None:
        if item.childCount() == 1 and item.child(0).data(0, _PATH) is None:
            item.takeChild(0)
            self._filling = True
            item.addChildren(self._entries(item.data(0, _PATH)))
            self._filling = False

    def _double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        path = item.data(0, _PATH)
        if path is None:
            return
        if path.is_dir():
            self.navigate(path)
        else:
            self.fileOpened.emit(path)

    def _current_changed(self, item: QTreeWidgetItem | None, _prev) -> None:
        path = item.data(0, _PATH) if item else None
        if path is None:
            return
        self._set_repo(repo_of(path, list(self.statuses)))
        if path.is_file():
            self.fileSelected.emit(path)

    def _context_menu(self, pos) -> None:
        """저장소를 오른쪽 클릭하면 그 저장소 하나에 할 작업을 고르게 한다."""
        item = self.tree.itemAt(pos)
        repo = item.data(0, _PATH) if item else None
        if repo not in self.statuses:
            return
        menu = QMenu(self)
        for key, (text, _needs_message) in ACTIONS.items():
            menu.addAction(text).triggered.connect(
                lambda _checked=False, k=key: self.actionRequested.emit(repo, k))
        menu.addSeparator()
        menu.addAction("이 저장소의 SSH 키 지정…").triggered.connect(
            lambda _checked=False: self.sshKeyRequested.emit(repo, True))
        unset = menu.addAction("이 저장소의 키 지정 해제")
        unset.setEnabled(bool(self.statuses[repo].ssh_key))
        unset.triggered.connect(lambda _checked=False: self.sshKeyRequested.emit(repo, False))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _set_repo(self, repo: Path | None) -> None:
        if repo != self._repo:
            self._repo = repo
            self.repoChanged.emit(repo)

    def _item_changed(self, item: QTreeWidgetItem, col: int) -> None:
        if self._filling or col != 0 or self.root is not None:
            return
        path = item.data(0, _PATH)
        if item.checkState(0) == Qt.CheckState.Checked:
            self.checked.add(path)
        else:
            self.checked.discard(path)
        self._sync_check_all()

    def _toggle_all(self, on: bool) -> None:
        self.checked = set(self.statuses) if on else set()
        self._filling = True
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setCheckState(
                0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._filling = False

    def _sync_check_all(self) -> None:
        self.check_all.setChecked(bool(self.statuses) and len(self.checked) == len(self.statuses))
