import subprocess
import sys
from pathlib import Path

import winfo

PACKAGE = Path(winfo.__file__).parent
QT_ALLOWED = ("ui", "service.py", "claude_service.py", "cli_tools")


def test_version_is_set():
    assert winfo.__version__


def test_modules_outside_the_ui_do_not_import_qt():
    modules = []
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE)
        if relative.parts[0] in QT_ALLOWED:
            continue
        modules.append(".".join(("winfo", *relative.with_suffix("").parts)).removesuffix(".__init__"))
    code = f"import sys, {', '.join(modules)}; sys.exit(any(m.startswith('PySide6') for m in sys.modules))"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
