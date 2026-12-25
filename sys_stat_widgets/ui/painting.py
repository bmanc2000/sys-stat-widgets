"""Painting a window so that a mistake in it costs one picture, not the app."""

import logging
from contextlib import contextmanager
from typing import TYPE_CHECKING

from PySide6.QtGui import QPainter

if TYPE_CHECKING:
    from collections.abc import Iterator

    from PySide6.QtWidgets import QWidget

log = logging.getLogger(__name__)

_failing: set[type] = set()  # kinds of window whose failure is in the log already


@contextmanager
def painting(window: QWidget) -> Iterator[QPainter]:
    """A painter for use in ``paintEvent``. An error in the block is logged.

    Qt ends the whole process if a painter is still active when ``paintEvent`` returns, as after an exception.
    """
    p = QPainter(window)
    try:
        yield p
        _failing.discard(type(window))
    except Exception:
        if type(window) not in _failing:
            log.exception("Painting %s failed", type(window).__name__)
        _failing.add(type(window))
    finally:
        p.end()
