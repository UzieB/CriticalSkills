#!/usr/bin/env python3
"""Name check for SkillsCDA (work plan §0.3).

Agents load certain file and folder names automatically. If collected text
were ever written into this project under one of those names, it would turn
back from data into instructions. This script fails if the project holds any
of them, in any capitalization. The project's own CLAUDE.md at the root is
the only exception.

It checks the files on disk (including _raw/) and, inside a git repo, every
path git tracks or has staged. It prints paths only, never file contents.

Usage:
    python3 scripts/check_names.py              # check this project
    python3 scripts/check_names.py --root DIR   # check another folder (tests)

Exit status: 0 clean, 1 forbidden names found, 2 could not run.
The git pre-commit hook (scripts/git-hooks/pre-commit) runs it before every
commit; any build script must run it too.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

# Work plan §0.3. Compared in lower case, so any capitalization matches.
FORBIDDEN_FILES = {
    "skill.md", "claude.md", "claude.local.md", "agents.md", "gemini.md",
    "plugin.json", "marketplace.json", ".mcp.json", "hooks.json",
    ".cursorrules", ".windsurfrules", "copilot-instructions.md",
}
FORBIDDEN_DIRS = {
    ".claude", ".codex", ".agents", ".claude-plugin", ".codex-plugin", ".cursor",
}
FORBIDDEN = FORBIDDEN_FILES | FORBIDDEN_DIRS
# The only exception: the project's own rules file, at the root, spelled exactly.
ALLOWED_PATHS = {"CLAUDE.md"}
# The project's own git internals hold no collected text.
SKIP_TOP = {".git"}


def bad_prefix(rel: str) -> str | None:
    """The path up to its first forbidden name (any capitalization), or None."""
    if rel in ALLOWED_PATHS:
        return None
    parts = rel.split("/")
    for i, p in enumerate(parts):
        if p.casefold() in FORBIDDEN:
            return "/".join(parts[: i + 1])
    return None


def on_disk(root: Path) -> set[str]:
    found = set()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(dirpath).relative_to(root).as_posix()
        if here == ".":
            dirnames[:] = [d for d in dirnames if d not in SKIP_TOP]
            here = ""
        keep = []
        for name in dirnames:
            rel = here + "/" + name if here else name
            if bad_prefix(rel):
                found.add(rel)  # report the folder once; don't list what's inside
            else:
                keep.append(name)
        dirnames[:] = keep
        for name in filenames:
            rel = here + "/" + name if here else name
            if bad_prefix(rel):
                found.add(rel)
    return found


def in_git(root: Path) -> set[str]:
    """Paths git tracks or has staged. Empty if root isn't a git work tree."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached"],
            capture_output=True, check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return set()
    paths = [p.decode("utf-8", "surrogateescape") for p in out.split(b"\0") if p]
    return {b for b in (bad_prefix(p) for p in paths) if b}


def shown(rel: str) -> str:
    """A path made safe to print: control characters replaced."""
    return "".join(c if c.isprintable() else "?" for c in rel)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent),
                    help="folder to check (default: this project)")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    if not root.is_dir():
        print("name check: %s is not a folder" % shown(str(root)), file=sys.stderr)
        return 2

    disk, git = on_disk(root), in_git(root)
    found = sorted(disk | git)
    if not found:
        print("name check: passed")
        return 0

    print("name check: FAILED. These paths use a name that agents load automatically", file=sys.stderr)
    print("(work plan §0.3). Store collected text only under its hash.", file=sys.stderr)
    for rel in found:
        where = " (in git)" if rel in git and rel not in disk else ""
        print("  " + shown(rel) + where, file=sys.stderr)
    print("%d path(s). Nothing was changed." % len(found), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
