"""Fixtures for the tests about Claude. Nothing here touches the real folders or the network."""

import os
from contextlib import closing
from pathlib import Path

import pytest

from sys_stat_widgets.claude import store


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("a test must not ask Anthropic")

    monkeypatch.setattr("urllib.request.OpenerDirector.open", refuse)


@pytest.fixture
def claude_dir():
    """Claude Code's folder, which conftest.py put beside the test's other files."""
    d = Path(os.environ["CLAUDE_CONFIG_DIR"])
    (d / "projects").mkdir(parents=True)
    return d


@pytest.fixture
def usage_db():
    """The database of claude-usage, as that app would have made it."""
    db = Path(os.environ["CLAUDE_USAGE_HOME"]) / "usage.db"
    db.parent.mkdir()
    store.connect(db).close()
    return db


@pytest.fixture
def conn(tmp_path):
    """A fresh database, closed on teardown."""
    with closing(store.connect(tmp_path / "u.db")) as c:
        yield c


@pytest.fixture
def real_fonts(qapp):
    """Segoe UI, for tests about the width of texts: Qt's offscreen platform has no fonts of its own."""
    from PySide6.QtGui import QFontDatabase

    from sys_stat_widgets.ui import theme

    folder = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "Fonts"
    fonts = [QFontDatabase.addApplicationFont(str(folder / name)) for name in ("segoeui.ttf", "seguisb.ttf")]
    if -1 in fonts:
        pytest.skip("Segoe UI is not installed")
    cached = (theme.font, theme._has_all, theme.text_width)
    for each in cached:
        each.cache_clear()
    yield
    for font in fonts:
        QFontDatabase.removeApplicationFont(font)
    for each in cached:
        each.cache_clear()
