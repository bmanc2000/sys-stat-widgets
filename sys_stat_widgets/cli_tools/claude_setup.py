"""``sys-stat-widgets-claude-setup``: set Claude Code's status line to sys-stat-widgets', or remove it. No Qt."""

import argparse
import sys

from sys_stat_widgets.claude import setup


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sys-stat-widgets-claude-setup", description="Claude Code's status line")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--add", action="store_true", help=f"use {setup.COMMAND}, if there is no status line yet")
    group.add_argument("--remove", action="store_true", help=f"remove it, if it is {setup.COMMAND}")
    group.add_argument("--replace-winfo", action="store_true", help="use it in place of winfo's, the app's former name")
    options = parser.parse_args(argv)
    if options.replace_winfo:
        state = setup.replace_former_line()
        print(setup.MESSAGES[state])
        return 1 if state in (setup.Line.NO_COMMAND, setup.Line.UNREADABLE, setup.Line.FAILED) else 0
    state = setup.add_line() if options.add else setup.remove_line()
    print(setup.MESSAGES[state])
    if options.add:
        return 0 if state is setup.Line.OURS else 1
    return 1 if state in (setup.Line.OURS, setup.Line.UNREADABLE, setup.Line.FAILED) else 0  # else none of ours is left


if __name__ == "__main__":
    sys.exit(main())
