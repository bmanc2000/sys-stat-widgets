"""The designs to choose from."""

from typing import TYPE_CHECKING

from winfo.config import Design as DesignId
from winfo.ui.designs.dials import Dials
from winfo.ui.designs.panels import Panels
from winfo.ui.designs.sliver import Sliver
from winfo.ui.designs.wide import Wide

if TYPE_CHECKING:
    from winfo.ui.designs.base import Design

DESIGNS: dict[DesignId, Design] = {
    DesignId.SLIVER: Sliver(),
    DesignId.DIALS: Dials(),
    DesignId.PANELS: Panels(),
    DesignId.WIDE: Wide(),
}


def get_design(name: DesignId) -> Design:
    return DESIGNS[name]
