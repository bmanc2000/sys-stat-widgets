"""``sys-stat-widgets-statusline``: Claude Code runs it to draw its status line. No Qt, as it runs very often."""

import sys
from contextlib import suppress
from typing import TextIO

from sys_stat_widgets.claude.statusline import format_line, run


class _Output:
    """Passes writes through and remembers whether anything was written."""

    def __init__(self, stream: TextIO) -> None:
        self.stream = stream
        self.written = False

    def write(self, text: str) -> None:
        self.stream.write(text)
        self.written = True

    def flush(self) -> None:
        self.stream.flush()


def main() -> None:
    """Read the status line JSON from stdin and print one line. Always exits 0."""
    out = _Output(sys.stdout)
    try:
        # A lone surrogate in the input must not stop the line from printing.
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        text = sys.stdin.buffer.read().decode("utf-8-sig", errors="replace")
        run(text, out, busy_timeout_ms=200)
    except KeyboardInterrupt, SystemExit:
        raise
    except BaseException:
        if not out.written:
            # If stdout itself is unusable, there is nowhere left to report it.
            with suppress(Exception):
                print(format_line({}), flush=True)
    sys.exit(0)


if __name__ == "__main__":
    main()
