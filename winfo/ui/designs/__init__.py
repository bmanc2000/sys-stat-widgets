"""The designs to choose from."""

import logging
from typing import TYPE_CHECKING

from winfo.config import Design as DesignId
from winfo.ui.designs.sliver import Sliver

if TYPE_CHECKING:
    from winfo.ui.designs.base import Design

log = logging.getLogger(__name__)

DESIGNS: dict[DesignId, Design] = {DesignId.SLIVER: Sliver()}


def get_design(name: DesignId) -> Design:
    if name not in DESIGNS:
        log.warning("The %s design is not there yet; using Sliver", name)
    return DESIGNS.get(name, DESIGNS[DesignId.SLIVER])
