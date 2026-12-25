"""Keep RELEASE_NOTES.md in step with the version.

The file is a list of sections, newest first, each headed ``# <version>``:

- ``rename``: retitle the top section with the current version (a dev version becoming a release).
- ``start``: add an empty section on top for the current version (the next dev version, after a release).
- ``top``: print the top section, without its heading, for the GitHub Release notes.
"""

import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "RELEASE_NOTES.md"


def current_version() -> str:
    """The version bump-my-version last wrote."""
    with (ROOT / ".bumpversion.toml").open("rb") as f:
        return tomllib.load(f)["tool"]["bumpversion"]["current_version"]


def _read(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def _write(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def rename(version: str, path: Path = NOTES) -> None:
    lines = _read(path)
    if not lines or not lines[0].startswith("# "):
        raise SystemExit(f"{path.name} must start with a '# <version>' heading")
    lines[0] = f"# {version}"
    _write(path, lines)


def start(version: str, path: Path = NOTES) -> None:
    lines = _read(path)
    if lines and lines[0] == f"# {version}":
        return
    _write(path, [f"# {version}", "", *lines])


def top(path: Path = NOTES) -> str:
    lines = _read(path)
    body: list[str] = []
    for line in lines[1:]:
        if line.startswith("# "):
            break
        body.append(line)
    return "\n".join(body).strip() + "\n"


def main(argv: list[str]) -> None:
    match argv:
        case ["rename"]:
            rename(current_version())
        case ["start"]:
            start(current_version())
        case ["top"]:
            sys.stdout.write(top())
        case _:
            raise SystemExit("usage: release_notes.py rename | start | top")


if __name__ == "__main__":
    main(sys.argv[1:])
