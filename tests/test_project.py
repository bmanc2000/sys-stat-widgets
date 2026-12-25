import re
import subprocess
import sys
from pathlib import Path

import sys_stat_widgets

PACKAGE = Path(sys_stat_widgets.__file__).parent
ROOT = PACKAGE.parent
QT_ALLOWED = ("ui", "service.py", "claude_service.py", "cli_tools")


def test_version_is_set():
    assert sys_stat_widgets.__version__


def test_modules_outside_the_ui_do_not_import_qt():
    modules = []
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE)
        if relative.parts[0] in QT_ALLOWED:
            continue
        modules.append(".".join(("sys_stat_widgets", *relative.with_suffix("").parts)).removesuffix(".__init__"))
    code = f"import sys, {', '.join(modules)}; sys.exit(any(m.startswith('PySide6') for m in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_everything_uses_the_same_python():
    """CI once took the newest one of its runner, which users of sys-stat-widgets do not have."""
    wanted = (ROOT / ".python-version").read_text().strip()
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'requires-python = ">={wanted},' in project
    workflows = [path.read_text(encoding="utf-8") for path in (ROOT / ".github" / "workflows").glob("*.yml")]
    assert len(workflows) == 2
    for text in workflows:
        assert re.findall(r'^ +python-version: "(.+)"', text, re.MULTILINE) == [wanted]
    script = (ROOT / "scripts" / "install.ps1").read_text(encoding="ascii")
    assert re.findall(r"--python (\S+)", script) == [wanted, wanted]
