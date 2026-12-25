"""scripts/render.py: the pictures of the README and the docs, from made-up data, without showing a window."""

import re
import runpy
import sys
from pathlib import Path

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from sys_stat_widgets.config import Design
from sys_stat_widgets.ui.settings import Tab

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "scripts"))  # as when the script is run: it imports the script beside it
render = runpy.run_path(str(ROOT / "scripts" / "render.py"))
DOCS = [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]


def linked_pictures():
    links = set()
    for page in DOCS:
        links.update(re.findall(r"images/([\w.-]+)\.png", page.read_text(encoding="utf-8")))
    return links


def test_the_docs_use_only_pictures_the_script_draws():
    drawn = set(render["pictures"]())
    assert linked_pictures() <= drawn
    assert {path.stem for path in (ROOT / "docs" / "images").iterdir()} == drawn


def test_every_design_has_a_picture():
    assert {f"strip-{design}" for design in Design} <= set(render["pictures"]())


@pytest.mark.parametrize("name", sorted(render["pictures"]()))
def test_picture(qapp, name):
    picture = render["pictures"]()[name]()
    assert picture.width() > 2 * render["MARGIN"] * render["SCALE"]
    assert picture.pixelColor(0, 0) == QColor(render["BACKGROUND"])
    colors = {picture.pixel(x, y) for x in range(0, picture.width(), 7) for y in range(0, picture.height(), 7)}
    assert len(colors) > 3  # something was drawn on it
    assert not any(window.isVisible() for window in QApplication.topLevelWidgets())


@pytest.mark.parametrize("tab", Tab)
def test_the_settings_window_is_whole(qapp, tab):
    window = render["settings_window"](tab)
    window.grab()
    assert window.pages[tab].verticalScrollBar().maximum() == 0
    window.close()
