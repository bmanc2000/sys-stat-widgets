"""Logging to ``sys-stat-widgets.log`` in the data directory."""

import logging
from logging.handlers import RotatingFileHandler

from sys_stat_widgets import paths

_HANDLER_NAME = "sys-stat-widgets-file"


def configure_logging(level: int = logging.INFO) -> None:
    """Attach one rotating file handler (1 MB x 3) to the root logger. Safe to call repeatedly."""
    root = logging.getLogger()
    if any(h.get_name() == _HANDLER_NAME for h in root.handlers):
        return
    handler = RotatingFileHandler(paths.log_path(), maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True)
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(level)
