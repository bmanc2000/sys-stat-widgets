"""Write sys_stat_widgets/sys-stat-widgets.ico, for shortcuts, from the drawing used in the tray.

Run again when that drawing changes.
"""

import os
import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize
from PySide6.QtGui import QGuiApplication

from sys_stat_widgets.autostart import ICON

SIZES = (16, 24, 32, 48, 64, 128, 256)


def pack(images: list[tuple[int, bytes]]) -> bytes:
    """An .ico file holding PNG images, each given with its size in pixels."""
    header = struct.pack("<HHH", 0, 1, len(images))
    at = len(header) + 16 * len(images)
    entries = b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), at)
        at += len(data)
    return header + entries + b"".join(data for _, data in images)


def main() -> None:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QGuiApplication([])
    from sys_stat_widgets.ui.tray import make_icon

    icon = make_icon(SIZES)
    images = []
    for size in SIZES:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        icon.pixmap(QSize(size, size)).save(buffer, "PNG")
        images.append((size, bytes(buffer.data().data())))
    Path(ICON).write_bytes(pack(images))
    print(f"{ICON}: {len(images)} sizes")
    del app


if __name__ == "__main__":
    main()
