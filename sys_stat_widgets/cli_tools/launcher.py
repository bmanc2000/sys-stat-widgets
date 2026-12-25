"""``sys-stat-widgets``: loads the Qt app, and says so on screen if Qt itself won't load.

Qt-free on purpose. The app runs without a console, so a broken PySide6 install would otherwise end with nothing on
screen: here it gets a plain Windows message box instead.
"""

import importlib
import logging
import sys
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING

from sys_stat_widgets import autostart
from sys_stat_widgets.log import configure_logging
from sys_stat_widgets.startup_error import startup_message, win32_message_box

if TYPE_CHECKING:
    from collections.abc import Callable

APP_MODULE = "sys_stat_widgets.cli_tools.app"
SHORTCUT_OPTION = "--make-shortcut"  # followed by a folder; hidden, for the install script

log = logging.getLogger(__name__)


def make_shortcut(arguments: list[str]) -> int:
    """Make a shortcut to this sys-stat-widgets in the folder named. Returns the exit code; Qt is not loaded."""
    try:
        configure_logging()
        (folder,) = arguments
        autostart.make_shortcut(Path(folder))
    except OSError, ValueError:
        log.exception("Could not make the shortcut")
        return 1
    return 0


def main(notify: Callable[[str], object] = win32_message_box) -> None:
    """Import the app and run it; if the import fails, log it, show ``notify`` a message and exit 1."""
    if sys.argv[1:2] == [SHORTCUT_OPTION]:
        sys.exit(make_shortcut(sys.argv[2:]))
    try:
        app = importlib.import_module(APP_MODULE)
    except (ImportError, OSError) as error:
        # If logging itself fails there is nowhere to report it; the message box still explains.
        with suppress(Exception):
            configure_logging()
            log.error("Could not load Qt", exc_info=True)
        try:
            notify(startup_message(error))
        except Exception:
            log.exception("Could not show the startup error")
        sys.exit(1)
    app.main()


if __name__ == "__main__":
    main()
