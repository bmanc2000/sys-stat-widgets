"""The steps for Google Calendar, as the page that "Setup steps" opens. Also from a built wheel, as users have it."""

import os
import re
import subprocess
import sys
import zipfile
from html import unescape
from pathlib import Path

import sys_stat_widgets
from sys_stat_widgets import paths
from sys_stat_widgets.ui import setup_steps

ROOT = Path(sys_stat_widgets.__file__).parent.parent
SOURCE = (ROOT / "sys_stat_widgets" / "google-calendar-setup.md").read_text(encoding="utf-8")


def test_page(qapp):
    page = setup_steps.make_page()
    assert page.parent == paths.data_dir()
    html = page.read_text(encoding="utf-8")
    assert "<title>Show Google Calendar events in sys-stat-widgets</title>" in html
    assert html.count("<h2>") == SOURCE.count("\n## ")
    assert html.count("<ol>") == 2
    assert html.count("<table") == 1
    assert "<b>Enable</b>" in html
    assert "<code>client_secret</code>" in html
    links = {unescape(link) for link in re.findall(r'href="(.*?)"', html)}
    assert links == set(re.findall(r"\]\((.*?)\)", SOURCE))
    # Nothing is loaded, and no link needs sys-stat-widgets' folder.
    assert set(re.findall(r'(?:src|href)="(\w+):', html)) == {"https"}
    assert "style=" not in html
    setup_steps.make_page()  # again, over the first


def test_setup_steps_open_the_page_on_this_pc(qtbot, monkeypatch):
    from sys_stat_widgets.cli_tools import app as app_module
    from tests import fake_pcs

    monkeypatch.setattr("sys_stat_widgets.sensors.source.WindowsSource", fake_pcs.hybrid_32_threads)
    opened = []
    monkeypatch.setattr(app_module, "open_url", opened.append)
    app = app_module.App(opener=lambda _path: None)
    try:
        app.open_settings()
        app.settings_window.google.other.click()
    finally:
        app.close()
    assert opened == [(paths.data_dir() / "google-calendar-setup.html").as_uri()]


def test_from_a_built_wheel(tmp_path):
    build = [sys.executable, "-m", "hatchling", "build", "-t", "wheel", "-d", str(tmp_path)]
    subprocess.run(build, cwd=ROOT, check=True, capture_output=True, timeout=120)
    (wheel,) = tmp_path.glob("*.whl")
    installed = tmp_path / "installed"
    with zipfile.ZipFile(wheel) as z:
        z.extractall(installed)
    code = """
import sys_stat_widgets
from PySide6.QtGui import QGuiApplication
from sys_stat_widgets.ui import setup_steps
app = QGuiApplication([])
print(sys_stat_widgets.__file__, setup_steps.make_page(), sep="\\n")
"""
    env = {**os.environ, "PYTHONPATH": str(installed), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, encoding="utf-8", timeout=60
    )
    assert done.returncode == 0, done.stderr
    package, page = map(Path, done.stdout.split("\n")[:2])
    assert package.is_relative_to(installed)
    assert "Download JSON" in page.read_text(encoding="utf-8")
