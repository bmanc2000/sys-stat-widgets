from pathlib import Path

from sys_stat_widgets import paths as app_paths
from sys_stat_widgets.claude import paths


def test_claude_dir(claude_dir, monkeypatch):
    assert paths.claude_dir() == claude_dir
    assert paths.projects_dir() == claude_dir / "projects"
    assert paths.credentials_path() == claude_dir / ".credentials.json"
    assert paths.stats_cache_path() == claude_dir / "stats-cache.json"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    assert paths.claude_dir() == Path.home() / ".claude"


def test_own_database_unless_claude_usage_has_one(tmp_path):
    own = app_paths.data_dir() / "claude.db"
    assert paths.db_path() == own
    folder = tmp_path / "claude-usage-home"
    assert not folder.exists()  # it is not for sys-stat-widgets to make
    folder.mkdir()
    assert paths.db_path() == own
    (folder / "usage.db").touch()
    assert paths.db_path() == folder / "usage.db"


def test_own_history_does_not_vanish_when_claude_usage_comes_later(usage_db):
    assert paths.db_path() == usage_db
    paths.own_db_path().touch()
    assert paths.db_path() == paths.own_db_path()


def test_an_app_on_trial_leaves_the_real_history_alone(tmp_path, monkeypatch):
    (tmp_path / "claude-usage").mkdir()
    db = tmp_path / "claude-usage" / "usage.db"
    db.touch()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("CLAUDE_USAGE_HOME")
    assert paths.shared_db_path() is None  # SYS_STAT_WIDGETS_HOME is set
    monkeypatch.delenv("SYS_STAT_WIDGETS_HOME")
    assert paths.db_path() == db


def test_long_path_prefixes_once():
    assert paths.long_path(Path(r"C:\a\b")) == r"\\?\C:\a\b"
    assert paths.long_path(Path(r"\\?\C:\a")) == r"\\?\C:\a"
