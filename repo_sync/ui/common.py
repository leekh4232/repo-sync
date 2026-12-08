"""화면 공통 도구: 백그라운드 실행, diff 보기."""
from __future__ import annotations

from PySide6.QtCore import QObject, QRectF, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics, QPainter, QSyntaxHighlighter,
                           QTextCharFormat)
from PySide6.QtWidgets import (QLabel, QMessageBox, QPlainTextEdit, QPushButton, QStyle,
                               QStyledItemDelegate, QStyleOptionViewItem)

# 밝은·어두운 바탕 어디에서나 읽히는 중간 밝기의 색
GREEN = QColor("#34b36a")
RED = QColor("#ef5b55")
BLUE = QColor("#5b8def")
ORANGE = QColor("#e39a2d")
GRAY = QColor("#8b93a1")

BADGES = Qt.ItemDataRole.UserRole + 1  # [(글자, 색)] — BadgeDelegate 가 알약 모양으로 그린다


class BadgeDelegate(QStyledItemDelegate):
    """칸의 글자 대신 색 배지를 그린다."""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        style = opt.widget.style() if opt.widget else None
        if style:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        font = QFont(opt.font)
        font.setPointSizeF(max(font.pointSizeF() - 1, 8))
        font.setWeight(QFont.Weight.DemiBold)
        metrics = QFontMetrics(font)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(font)
        painter.setClipRect(opt.rect)
        x = opt.rect.x() + 6
        height = metrics.height() + 5
        for text, color in index.data(BADGES) or []:
            width = metrics.horizontalAdvance(text) + 18
            rect = QRectF(x, opt.rect.center().y() - height / 2 + 0.5, width, height)
            fill = QColor(color)
            fill.setAlpha(46)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, height / 2, height / 2)
            painter.setPen(color)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
            x += width + 6
        painter.restore()


def label(text: str = "", name: str = "") -> QLabel:
    """꾸밈 이름(section, muted, chip, title …)을 붙인 글자."""
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    return w


def button(text: str, slot=None, kind: str = "") -> QPushButton:
    """kind: primary(주 동작) / danger(되돌리기 같은 위험 동작)"""
    b = QPushButton(text)
    b.setAutoDefault(False)
    if kind:
        b.setProperty(kind, True)
    if slot:
        b.clicked.connect(slot)
    return b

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
            if color in (GREEN, RED):  # 더한 줄·뺀 줄은 바탕도 옅게 칠한다
                tint = QColor(color)
                tint.setAlpha(34)
                fmt.setBackground(tint)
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
