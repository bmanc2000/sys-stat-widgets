"""The designs to choose from."""

from typing import TYPE_CHECKING

from sys_stat_widgets.config import Design as DesignId
from sys_stat_widgets.ui.designs.dials import Dials
from sys_stat_widgets.ui.designs.panels import Panels
from sys_stat_widgets.ui.designs.sliver import Sliver
from sys_stat_widgets.ui.designs.wide import Wide

if TYPE_CHECKING:
    from sys_stat_widgets.ui.designs.base import Design

DESIGNS: dict[DesignId, Design] = {
    DesignId.SLIVER: Sliver(),
    DesignId.DIALS: Dials(),
    DesignId.PANELS: Panels(),
    DesignId.WIDE: Wide(),
}


def get_design(name: DesignId) -> Design:
    return DESIGNS[name]
