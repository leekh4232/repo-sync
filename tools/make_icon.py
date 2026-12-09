"""프로그램 아이콘을 그려 repo_sync/assets 에 저장한다 (icon.png, icon.ico, icon.icns).

    python tools/make_icon.py

그림: 파란 둥근 네모 위에, 서로 맞물려 도는 두 화살표(동기화)와 가운데의 커밋 점(저장소).
icon.icns 는 macOS 의 iconutil 이 있어야 만들어지므로 맥에서 실행한다.
"""
from __future__ import annotations

import math
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QBuffer, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen, QPolygonF

OUT = Path(__file__).resolve().parent.parent / "repo_sync" / "assets"
ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]
ICNS_SIZES = [16, 32, 64, 128, 256, 512, 1024]


def draw(size: int) -> QImage:
    """size × size 아이콘. 좌표는 100 × 100 기준으로 그리고 크기에 맞춰 늘린다."""
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 100, size / 100)

    shade = QLinearGradient(0, 4, 0, 96)
    shade.setColorAt(0, QColor("#6f9cf5"))
    shade.setColorAt(1, QColor("#2f5fd0"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(shade)
    p.drawRoundedRect(QRectF(4, 4, 92, 92), 21, 21)

    white = QColor("white")
    radius, width = 25.0, 8.5
    ring = QRectF(50 - radius, 50 - radius, 2 * radius, 2 * radius)
    p.setPen(QPen(white, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    # 위쪽·아래쪽 반원 화살표. 각도는 3시 방향이 0, 시계 반대 방향이 +
    for start in (35, 215):
        p.drawArc(ring, start * 16, 125 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(white)
    for at in (35, 215):  # 각 화살표의 끝(시계 방향으로 도는 쪽)에 화살촉
        a = math.radians(at)
        tip = QPointF(50 + radius * math.cos(a), 50 - radius * math.sin(a))
        along = QPointF(math.sin(a), math.cos(a))  # 시계 방향 접선
        across = QPointF(math.cos(a), -math.sin(a))
        p.drawPolygon(QPolygonF([tip + along * 13, tip + across * 10.5, tip - across * 10.5]))
    p.drawEllipse(QPointF(50, 50), 7.5, 7.5)  # 가운데 커밋 점
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def write_ico(path: Path) -> None:
    """PNG 를 그대로 담은 여러 크기의 ICO."""
    images = [png_bytes(draw(s)) for s in ICO_SIZES]
    head = struct.pack("<HHH", 0, 1, len(images))
    offset = len(head) + 16 * len(images)
    entries = b""
    for size, data in zip(ICO_SIZES, images):
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(head + entries + b"".join(images))


def write_icns(path: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "icon.iconset"
        iconset.mkdir()
        for size in ICNS_SIZES:
            img = draw(size)
            if size <= 512:
                img.save(str(iconset / f"icon_{size}x{size}.png"))
            if size >= 32:
                half = size // 2
                img.save(str(iconset / f"icon_{half}x{half}@2x.png"))
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(path)], check=True)


def main() -> None:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841 — 그리기에 필요
    OUT.mkdir(parents=True, exist_ok=True)
    draw(512).save(str(OUT / "icon.png"))
    write_ico(OUT / "icon.ico")
    if shutil.which("iconutil"):
        write_icns(OUT / "icon.icns")
    else:
        print("iconutil 이 없어 icon.icns 는 만들지 않았습니다 (맥에서 실행하세요).")
    print("만든 파일:", ", ".join(sorted(f.name for f in OUT.iterdir())))


if __name__ == "__main__":
    main()
