"""The steps for connecting Google Calendar, as a page for the browser. The text is in ``google-calendar-setup.md``."""

import html
import re
from pathlib import Path

from PySide6.QtGui import QTextDocument

from sys_stat_widgets import paths

_SOURCE = Path(__file__).parent.parent / "google-calendar-setup.md"
_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>{title}</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ font: 16px/1.55 "Segoe UI", system-ui, sans-serif; max-width: 46rem; margin: 2.5rem auto; padding: 0 1.25rem; }}
h1, h2 {{ line-height: 1.25; }}
h2 {{ margin-top: 2.25rem; }}
li {{ margin: 0.5rem 0; }}
code {{ font-family: Consolas, monospace; }}
table {{ border-collapse: collapse; }}
td {{ border: 1px solid #8888; padding: 0.4rem 0.7rem; vertical-align: top; }}
td p {{ margin: 0; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def make_page() -> Path:
    """Write the page into sys-stat-widgets' folder. Raises ``OSError``."""
    text = _SOURCE.read_text(encoding="utf-8")
    title = html.escape(text.partition("\n")[0].removeprefix("# "))
    page = paths.data_dir() / "google-calendar-setup.html"
    page.write_text(_PAGE.format(title=title, body=_body(text)), encoding="utf-8")
    return page


def _body(markdown: str) -> str:
    """Qt reads the Markdown. Of the looks it writes on every element only bold, italic and code are kept."""
    document = QTextDocument()
    document.setMarkdown(markdown)
    body = document.toHtml().partition("<body")[2].partition(">")[2].partition("</body>")[0]
    body = re.sub(r"<(h\d)[^>]*><span[^>]*>(.*?)</span></h\d>", r"<\1>\2</\1>", body)
    body = re.sub(r'<span style="([^"]*)">(.*?)</span>', _span, body, flags=re.DOTALL)
    return re.sub(r"<(?!a )(\w+) [^>]*>", r"<\1>", body).strip()


def _span(found: re.Match[str]) -> str:
    looks, words = found.groups()
    for look, tag in (("font-family", "code"), ("font-weight:700", "b"), ("font-style:italic", "i")):
        if look in looks:
            words = f"<{tag}>{words}</{tag}>"
    return words
