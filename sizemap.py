#!/usr/bin/env python3
# sizemap — Compact directory tree with human-readable sizes. Sortable, filterable, depth-limited.
#
# Copyright (c) 2026 S-Tech Solutions — https://stech-sol.com
# SPDX-License-Identifier: MIT
# https://github.com/s-tech-labs/sizemap · https://labs.stech-sol.com/tools/sizemap

"""Walks a directory tree once and computes total sizes per directory,
outputting a compact tree with human-readable sizes.

Symbolic links are never followed, hard-linked files are counted once,
and kernel pseudo-filesystems such as /proc and /sys are not entered.
"""

import argparse
import json
import os
import re
import sys

PROG = "sizemap"
VERSION = "1.0.1"
DESCRIPTION = (
    "Compact directory tree with human-readable sizes. Sortable, filterable, "
    "depth-limited."
)
REPO_URL = "https://github.com/s-tech-labs/sizemap"

VERSION_TEXT = (
    f"==> S-Tech Labs / {PROG} v{VERSION} <==\n"
    "\n"
    f"  Description:  {DESCRIPTION}\n"
    f"  Repo:         {REPO_URL}\n"
    "  License:      MIT\n"
    "  Copyright:    (c) 2026 S-Tech Solutions \u2014 https://stech-sol.com\n"
    "\n"
    "  Part of S-Tech Labs \u2014 https://labs.stech-sol.com\n"
)

HELP_TEXT = f"{PROG} v{VERSION} \u2014 {DESCRIPTION}\n" + """
Usage:
  sizemap [options]
  sizemap [options] --path <DIR>

Options:
  -p, --path <DIR>        Directory to scan (default: current directory)
  -d, --depth <N>         Max depth shown (default: 3)
  -s, --sort <ORDER>      Sort by size (largest first) or name (default: size)
  -m, --min-size <SIZE>   Only show entries of at least SIZE, e.g. 10MB or 1.5G
  -a, --all               Include hidden files and directories
  -j, --json              Output as JSON
      --max-items <N>     Max entries listed per directory (default: 20)
      --no-emoji          Disable emoji in output
      --no-color          Disable colours (also off when NO_COLOR is set or
                          output is not a terminal)
  -h, --help              Show this help and exit
  -V, --version           Show version and licence and exit

Examples:
  sizemap
  sizemap --path /var/log --depth 5 --sort size --min-size 100MB
  sizemap -p ~/projects -d 1 -s name
  sizemap -p /srv --all --json > sizes.json

Notes:
  SIZE units are powers of 1024: K, M, G, T, P (KB and KiB work too). Totals
  include hidden entries even when they are not listed. Symbolic links are
  never followed, hard-linked files count once, and /proc, /sys and similar
  pseudo-filesystems are not entered.

Exit status:
  0  Tree printed (unreadable directories are reported on stderr)
  1  The path is not a directory
  2  Usage error (bad option or argument)

Manual: https://labs.stech-sol.com/tools/sizemap
"""

# Filesystems whose files report sizes that are not disk usage (/proc/kcore
# claims 128 TB); their mount points are not entered unless scanned directly.
# Automount points (autofs) are skipped too, so a scan does not mount them.
PSEUDO_FILESYSTEMS = {
    "proc", "sysfs", "cgroup", "cgroup2", "debugfs", "tracefs", "securityfs",
    "pstore", "bpf", "configfs", "fusectl", "binfmt_misc", "efivarfs",
    "autofs", "rpc_pipefs", "nsfs",
}

SIZE_UNITS = {"": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4, "P": 1024**5}
SIZE_PATTERN = re.compile(r"^\s*(\d+(?:\.\d*)?|\.\d+)\s*([KMGTP]?)(?:I?B)?\s*$", re.IGNORECASE)

# C0 and C1 control characters, which could drive the terminal
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")

COLORS = {
    "dir": "\033[1;34m",
    "huge": "\033[1;31m",   # 1 GB and up
    "large": "\033[33m",    # 100 MB and up
    "medium": "\033[32m",   # 1 MB and up
    "dim": "\033[2m",
    "reset": "\033[0m",
}


def human_size(size_bytes):
    """Convert bytes to human-readable string."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    units = ["KB", "MB", "GB", "TB", "PB"]
    unit_idx = -1
    size = size_bytes
    while size >= 1024 and unit_idx < len(units) - 1:
        size /= 1024
        unit_idx += 1
    if size < 100:
        return f"{size:.1f} {units[unit_idx]}"
    return f"{size:.0f} {units[unit_idx]}"


def clean_text(text):
    """Make a file name safe to print: undecodable bytes and control characters become visible."""
    text = text.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    return CONTROL_CHARS.sub("?", text)


def pseudo_mount_points(mounts_file="/proc/self/mounts"):
    """Mount points of kernel pseudo-filesystems (empty where /proc is absent)."""
    points = set()
    try:
        with open(mounts_file, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                fields = line.split()
                if len(fields) >= 3 and fields[2] in PSEUDO_FILESYSTEMS:
                    # Spaces and similar in mount points are octal-escaped.
                    points.add(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), fields[1]))
    except OSError:
        pass
    return points


class ScanStats:
    """What the walk could not read."""

    def __init__(self):
        self.unreadable = 0


def _list_dir(path, stats):
    try:
        with os.scandir(path) as it:
            return list(it)
    except OSError:
        stats.unreadable += 1
        return []


def _entry_kind(entry):
    """'dir', 'file' or None (symlinks, devices, sockets, vanished entries)."""
    try:
        if entry.is_dir(follow_symlinks=False):
            return "dir"
        if entry.is_file(follow_symlinks=False):
            return "file"
    except OSError:
        pass
    return None


def _file_size(entry, seen_inodes):
    """Size of a regular file; extra hard links to the same file count as 0."""
    try:
        st = entry.stat(follow_symlinks=False)
    except OSError:
        return 0
    if st.st_nlink > 1:
        key = (st.st_dev, st.st_ino)
        if key in seen_inodes:
            return 0
        seen_inodes.add(key)
    return st.st_size


def get_dir_size(path, progress_callback=None, stats=None, skip=None):
    """Compute total size of a directory using os.scandir()."""
    tree = scan_tree(path, 0, True, 0, 0, "name", stats=stats, skip=skip)
    if progress_callback:
        progress_callback(path)
    return tree[0]["size"]


def scan_tree(root_path, max_depth, show_hidden, max_items, min_size_bytes, sort_by,
              stats=None, skip=None):
    """Scan directory tree and return structured data.

    Returns a one-element list holding the root node; every node is a dict
    with name, path, size, type and children. Sizes always include every
    descendant (hidden ones too); only nodes within max_depth that pass the
    filters are listed as children. The walk is iterative, so deep trees
    cannot exhaust the interpreter's recursion limit.
    """
    stats = stats if stats is not None else ScanStats()
    skip = pseudo_mount_points() if skip is None else skip
    seen_inodes = set()

    def finish(node, candidates):
        shown = [c for c in candidates if c["size"] >= min_size_bytes]
        if sort_by == "size":
            shown.sort(key=lambda c: (-c["size"], c["name"].lower()))
        else:
            shown.sort(key=lambda c: c["name"].lower())
        node["children"] = shown[:max_items]

    root = {
        "name": os.path.basename(root_path) or root_path,
        "path": root_path,
        "size": 0,
        "type": "dir",
        "children": [],
    }
    # A frame is [node, depth, entries still to visit, listed children (None
    # when this node's children are not listed), whether the node itself is
    # listed under its parent].
    stack = [[root, 0, _list_dir(root_path, stats), [] if max_depth >= 1 else None, False]]
    while stack:
        node, depth, entries, candidates, _ = stack[-1]
        if not entries:
            # Every entry visited: settle this directory and roll it up.
            _, _, _, _, listed = stack.pop()
            if candidates is not None:
                finish(node, candidates)
            if stack:
                stack[-1][0]["size"] += node["size"]
                if listed:
                    stack[-1][3].append(node)
            continue

        entry = entries.pop()
        kind = _entry_kind(entry)
        if kind is None:
            continue
        listed = candidates is not None and (show_hidden or not entry.name.startswith("."))
        if kind == "file":
            size = _file_size(entry, seen_inodes)
            node["size"] += size
            if listed:
                candidates.append({
                    "name": entry.name,
                    "path": entry.path,
                    "size": size,
                    "type": "file",
                    "children": [],
                })
        elif entry.path not in skip:
            child = {
                "name": entry.name + "/",
                "path": entry.path,
                "size": 0,
                "type": "dir",
                "children": [],
            }
            lists_children = listed and depth + 2 <= max_depth
            stack.append([child, depth + 1, _list_dir(entry.path, stats),
                          [] if lists_children else None, listed])
    return [root]


def colorize(text, color, enabled):
    return f"{COLORS[color]}{text}{COLORS['reset']}" if enabled else text


def size_color(size):
    if size >= 1024**3:
        return "huge"
    if size >= 100 * 1024**2:
        return "large"
    if size >= 1024**2:
        return "medium"
    return "dim"


def format_tree(tree, indent=0, prefix="", is_last=True, use_emoji=True, color=False):
    """Format tree structure into lines of (path, size, text)."""
    lines = []
    for i, node in enumerate(tree):
        last = i == len(tree) - 1
        connector = "\u2514\u2500\u2500 " if last else "\u251c\u2500\u2500 "
        if use_emoji:
            icon = "\U0001f4c1 " if node["type"] == "dir" else "\U0001f4c4 "
        else:
            icon = ""
        name = f"{clean_text(node['name']):<30}"
        if node["type"] == "dir":
            name = colorize(name, "dir", color)
        size = colorize(human_size(node["size"]), size_color(node["size"]), color)
        branch = colorize(prefix + connector, "dim", color)
        lines.append((node["path"], node["size"], f"{branch}{icon}{name} {size}"))

        if node["children"]:
            child_prefix = prefix + ("    " if last else "\u2502   ")
            lines.extend(format_tree(
                node["children"], indent + 1, child_prefix, last, use_emoji, color
            ))
    return lines


def json_output(tree):
    """Convert tree to JSON-serializable format."""
    def text(value):
        return value.encode("utf-8", "surrogateescape").decode("utf-8", "replace")

    def node_to_dict(node):
        return {
            "name": text(node["name"]),
            "path": text(node["path"]),
            "size": node["size"],
            "size_human": human_size(node["size"]),
            "type": node["type"],
            "children": [node_to_dict(c) for c in node["children"]],
        }

    return json.dumps([node_to_dict(n) for n in tree], indent=2)


def parse_size(size_str):
    """Parse a human-readable size string (e.g., '10MB', '1.5G', '512') to bytes.

    Units are powers of 1024: K/KB/KiB, M/MB/MiB, G, T and P. An empty value
    means 0; anything unreadable raises ValueError.
    """
    if not size_str or not size_str.strip():
        return 0
    m = SIZE_PATTERN.match(size_str)
    if not m:
        raise ValueError(f"invalid size: {size_str!r} (try 500KB, 100MB or 1.5GB)")
    return int(float(m.group(1)) * SIZE_UNITS[m.group(2).upper()])


class Parser(argparse.ArgumentParser):
    """argparse with the house usage-error format: "sizemap: <message>", exit 2."""

    def error(self, message):
        self.exit(2, f"{PROG}: {message}\nRun '{PROG} --help' for usage.\n")


class TextAction(argparse.Action):
    """Print a fixed text to stdout and exit 0."""

    text = ""

    def __init__(self, option_strings, dest=argparse.SUPPRESS, default=argparse.SUPPRESS, help=None):
        super().__init__(option_strings, dest=dest, default=default, nargs=0, help=help)

    def __call__(self, parser, namespace, values, option_string=None):
        sys.stdout.write(self.text)
        parser.exit(0)


class HelpAction(TextAction):
    """Print the help text and exit."""

    text = HELP_TEXT


class VersionAction(TextAction):
    """Print the version banner and exit."""

    text = VERSION_TEXT


def _size_arg(text):
    try:
        return parse_size(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc))


def _int_at_least(minimum):
    def convert(text):
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"invalid integer: {text!r}")
        if value < minimum:
            raise argparse.ArgumentTypeError(f"must be {minimum} or more: {value}")
        return value
    return convert


def build_parser():
    # The help text is HELP_TEXT; argparse's own help and usage are not used.
    parser = Parser(prog=PROG, add_help=False)
    parser.add_argument("--path", "-p", default=".")
    parser.add_argument("--depth", "-d", type=_int_at_least(0), default=3)
    parser.add_argument("--sort", "-s", choices=["size", "name"], default="size")
    parser.add_argument("--min-size", "-m", type=_size_arg, default=0)
    parser.add_argument("--max-items", type=_int_at_least(1), default=20)
    parser.add_argument("--all", "-a", action="store_true", dest="show_hidden")
    parser.add_argument("--json", "-j", action="store_true")
    parser.add_argument("--no-emoji", action="store_true")
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument("--help", "-h", action=HelpAction)
    parser.add_argument("--version", "-V", action=VersionAction)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)

    root_path = os.path.abspath(args.path)
    if not os.path.isdir(root_path):
        print(f"Error: not a directory: {clean_text(root_path)}", file=sys.stderr)
        sys.exit(1)

    if sys.stderr.isatty():
        print("Scanning directory tree... (this may take a moment)", file=sys.stderr)

    stats = ScanStats()
    tree = scan_tree(
        root_path,
        args.depth,
        args.show_hidden,
        args.max_items,
        args.min_size,
        args.sort,
        stats=stats,
    )

    if args.json:
        print(json_output(tree))
    else:
        use_color = (
            not args.no_color
            and "NO_COLOR" not in os.environ
            and sys.stdout.isatty()
        )
        print(f"sizemap \u2014 {clean_text(root_path)}")
        print("\u2500" * 48)
        for _, _, line in format_tree(tree, use_emoji=not args.no_emoji, color=use_color):
            print(line)

    if stats.unreadable:
        print(
            f"sizemap: {stats.unreadable} director{'y' if stats.unreadable == 1 else 'ies'} "
            "could not be read; totals leave them out",
            file=sys.stderr,
        )


def run():
    try:
        main()
    except BrokenPipeError:
        # The reader went away (e.g. piped into head); exit quietly.
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass
        sys.exit(0)
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    run()
