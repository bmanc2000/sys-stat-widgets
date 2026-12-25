"""scripts/release_notes.py, and that the version is the same everywhere bump-my-version writes it."""

import runpy
import tomllib
from pathlib import Path

import sys_stat_widgets

notes = runpy.run_path(str(Path(__file__).resolve().parent.parent / "scripts" / "release_notes.py"))

TEXT = "# 1.1.0-dev2\n\n## Fixed\n- New thing\n\n# 1.0.0\n\n## Added\n- Old thing\n"


def test_rename_retitles_only_the_top_section(tmp_path):
    f = tmp_path / "RELEASE_NOTES.md"
    f.write_text(TEXT, encoding="utf-8")
    notes["rename"]("1.1.0", f)
    assert f.read_text(encoding="utf-8") == TEXT.replace("# 1.1.0-dev2", "# 1.1.0")


def test_start_adds_an_empty_section_on_top_once(tmp_path):
    f = tmp_path / "RELEASE_NOTES.md"
    f.write_text("# 1.0.0\n\n- Old thing\n", encoding="utf-8")
    notes["start"]("1.0.1-dev0", f)
    notes["start"]("1.0.1-dev0", f)
    assert f.read_text(encoding="utf-8") == "# 1.0.1-dev0\n\n# 1.0.0\n\n- Old thing\n"


def test_top_returns_the_newest_section_without_its_heading(tmp_path):
    f = tmp_path / "RELEASE_NOTES.md"
    f.write_text(TEXT, encoding="utf-8")
    assert notes["top"](f) == "## Fixed\n- New thing\n"


def test_current_version_reads_bumpversion_config():
    root = Path(__file__).resolve().parent.parent
    expected = tomllib.loads((root / ".bumpversion.toml").read_text(encoding="utf-8"))["tool"]["bumpversion"]
    assert notes["current_version"]() == expected["current_version"]


def test_one_version_everywhere():
    root = Path(__file__).resolve().parent.parent
    hatch = runpy.run_path(str(root / "manage_versions.py"))
    assert sys_stat_widgets.__version__ == hatch["build_version"] == notes["current_version"]()


def test_the_notes_start_with_this_version():
    first = (Path(__file__).resolve().parent.parent / "RELEASE_NOTES.md").read_text(encoding="utf-8").splitlines()[0]
    # "task bump-version:dev-to-nextdev" counts the dev number up and leaves the heading.
    assert first.removeprefix("# ").split("-")[0] == sys_stat_widgets.__version__.split("-")[0]
