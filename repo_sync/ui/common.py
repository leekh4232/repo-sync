"""화면 공통 도구: 백그라운드 실행, diff 보기."""
from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from PySide6.QtGui import QColor, QFontDatabase, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QMessageBox, QPlainTextEdit

GREEN = QColor("#2e9e44")
RED = QColor("#d9453b")
BLUE = QColor("#3b82c4")
ORANGE = QColor("#d98a1f")
GRAY = QColor("#8a8a8a")

_live: set = set()  # 실행 중인 작업이 수거되지 않게 잡아 둔다


class _Bridge(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)

    def __init__(self, on_done, on_error, on_progress):
        super().__init__()
        self._on_done, self._on_error, self._on_progress = on_done, on_error, on_progress
        self.done.connect(self._done)
        self.failed.connect(self._failed)
        self.progress.connect(self._progress)

    @staticmethod
    def _call(fn, value):
        if fn is None:
            return
        try:
            fn(value)
        except RuntimeError:
            pass  # 결과를 받을 창이 이미 닫힘

    @Slot(object)
    def _done(self, value):
        _live.discard(self)
        self._call(self._on_done, value)

    @Slot(str)
    def _failed(self, message):
        _live.discard(self)
        self._call(self._on_error, message)

    @Slot(object)
    def _progress(self, value):
        self._call(self._on_progress, value)


class _Job(QRunnable):
    def __init__(self, fn, bridge, with_progress):
        super().__init__()
        self.fn, self.bridge, self.with_progress = fn, bridge, with_progress

    def run(self):
        try:
            value = self.fn(self.bridge.progress.emit) if self.with_progress else self.fn()
        except Exception as e:  # 작업 스레드의 오류는 화면 쪽으로 넘긴다
            self._emit(self.bridge.failed, str(e) or type(e).__name__)
            return
        self._emit(self.bridge.done, value)

    @staticmethod
    def _emit(signal, value):
        try:
            signal.emit(value)
        except RuntimeError:
            pass  # 작업이 끝나기 전에 프로그램이 종료됨


def run_async(fn, on_done=None, on_error=None, on_progress=None):
    """fn 을 백그라운드 스레드에서 돌리고 결과를 화면 스레드의 콜백으로 넘긴다.

    on_progress 를 주면 fn 은 진행 상황을 알릴 함수를 인자로 받는다.
    """
    bridge = _Bridge(on_done, on_error, on_progress)
    _live.add(bridge)
    QThreadPool.globalInstance().start(_Job(fn, bridge, on_progress is not None))


def warn(parent, title: str, text: str) -> None:
    QMessageBox.warning(parent, title, text)


def mono_font():
    return QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)


class _DiffHighlighter(QSyntaxHighlighter):
    def highlightBlock(self, text: str) -> None:
        color = None
        if text.startswith(("+++", "---", "diff ", "index ")):
            color = GRAY
        elif text.startswith("@@"):
            color = BLUE
        elif text.startswith("+"):
            color = GREEN
        elif text.startswith("-"):
            color = RED
        if color:
            fmt = QTextCharFormat()
            fmt.setForeground(color)
            self.setFormat(0, len(text), fmt)


class TextView(QPlainTextEdit):
    """고정폭 글꼴의 글 보기."""

    def __init__(self, read_only: bool = True, diff: bool = False):
        super().__init__()
        self.setReadOnly(read_only)
        self.setFont(mono_font())
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        if diff:
            self._hl = _DiffHighlighter(self.document())
