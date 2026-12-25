"""Wide: 300 px wide, for whole tables. Every gadget is on a pane of its own."""

from typing import TYPE_CHECKING

from winfo.config import CLAUDE_GADGETS
from winfo.config import Design as DesignId
from winfo.ui.designs import claude
from winfo.ui.designs.base import Browsing, Drawing, Layout, separate_panes

if TYPE_CHECKING:
    from collections.abc import Sequence

    from winfo.config import GadgetId
    from winfo.view import View

_WIDTH = 284
_PADDING, _RADIUS = 8, 8


class Wide:
    thickness = _WIDTH + 2 * _PADDING

    def draw(self, gadget: GadgetId, vertical: bool, view: View, _browsing: Browsing = Browsing()) -> Drawing | None:
        return claude.draw(DesignId.WIDE, gadget, vertical, view) if gadget in CLAUDE_GADGETS else None

    def arrange(self, drawings: Sequence[tuple[GadgetId, Drawing]], vertical: bool) -> Layout:
        return separate_panes(drawings, vertical, _PADDING, lambda _gadget: _RADIUS)
