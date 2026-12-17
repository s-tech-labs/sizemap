#!/usr/bin/env python3
# Tests for sizemap: size parsing, tree scanning, output, every flag, help and version.
#
# Copyright (c) 2026 S-Tech Solutions — https://stech-sol.com
# SPDX-License-Identifier: MIT

"""These tests double as usage examples.

Every test builds its own small directory tree in a temporary directory,
so results do not depend on the machine running them.

Run from the repository root:  python3 -m unittest -v
"""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sizemap
from sizemap import (
    VERSION,
    human_size,
    parse_size,
    scan_tree,
    format_tree,
    json_output,
    get_dir_size,
)

TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sizemap.py")


def write(path, size):
    """Create a file of `size` bytes, making parent directories as needed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"x" * size)


def scan(root, max_depth=3, show_hidden=False, max_items=20, min_size_bytes=0,
         sort_by="name", **kw):
    return scan_tree(root, max_depth, show_hidden, max_items, min_size_bytes, sort_by,
                     skip=kw.pop("skip", set()), **kw)


def names(node):
    return [c["name"] for c in node["children"]]


class TreeMixin:
    """A sample project directory:

        project/
          README.txt          100 B
          .env                 10 B   (hidden)
          src/                       (1,500 B)
            main.py          1000 B
            util/util.py      500 B
          logs/                      (3 MiB)
            app.log          3 MiB
          .git/                      (2,000 B, hidden)
            objects/pack      2000 B
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "project")
        write(os.path.join(self.root, "README.txt"), 100)
        write(os.path.join(self.root, ".env"), 10)
        write(os.path.join(self.root, "src", "main.py"), 1000)
        write(os.path.join(self.root, "src", "util", "util.py"), 500)
        write(os.path.join(self.root, "logs", "app.log"), 3 * 1024 * 1024)
        write(os.path.join(self.root, ".git", "objects", "pack"), 2000)
        self.total = 100 + 10 + 1000 + 500 + 3 * 1024 * 1024 + 2000

    def run_main(self, *argv, env=None):
        """Run sizemap in-process; return (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with patch("sys.stdout", out), patch("sys.stderr", err), \
                patch.dict(os.environ, env or {}):
            try:
                sizemap.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()


BANNER = (
    "==> S-Tech Labs / sizemap v1.0.1 <==\n"
    "\n"
    "  Description:  Compact directory tree with human-readable sizes. Sortable, filterable, "
    "depth-limited.\n"
    "  Repo:         https://github.com/s-tech-labs/sizemap\n"
    "  License:      MIT\n"
    "  Copyright:    (c) 2026 S-Tech Solutions \u2014 https://stech-sol.com\n"
    "\n"
    "  Part of S-Tech Labs \u2014 https://labs.stech-sol.com\n"
)

# Every flag the website documents, as the help lists it (short and long form).
WEBSITE_FLAGS = ("-p, --path", "-d, --depth", "-s, --sort", "-m, --min-size", "-a, --all",
                 "-j, --json", "-V, --version")
OTHER_FLAGS = ("    --max-items", "    --no-emoji", "    --no-color", "-h, --help")

WEBSITE_EXAMPLES = (
    "sizemap",
    "sizemap --path /var/log --depth 5 --sort size --min-size 100MB",
)

USAGE_HINT = "Run 'sizemap --help' for usage.\n"


def run_main(*argv):
    """Run sizemap in-process; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with patch("sys.stdout", out), patch("sys.stderr", err):
        try:
            sizemap.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class TestHelpAndVersion(unittest.TestCase):
    """sizemap --help, sizemap --version and what a bad option prints."""

    def test_version_prints_the_banner(self):
        for flag in ("--version", "-V"):
            code, out, err = run_main(flag)
            self.assertEqual(code, 0)
            self.assertEqual(out, BANNER)
            self.assertEqual(err, "")

    def test_version_constant(self):
        self.assertEqual(VERSION, "1.0.1")

    def test_help_starts_with_name_version_and_description(self):
        for flag in ("--help", "-h"):
            code, out, err = run_main(flag)
            self.assertEqual(code, 0)
            self.assertEqual(err, "")
            self.assertTrue(out.startswith(
                "sizemap v1.0.1 \u2014 Compact directory tree with human-readable sizes. "
                "Sortable, filterable, depth-limited.\n\n"), out)

    def test_help_lists_every_flag_with_its_short_form(self):
        _, out, _ = run_main("--help")
        for flag in WEBSITE_FLAGS + OTHER_FLAGS:
            self.assertIn("\n  " + flag + " ", out)

    def test_help_sections_and_manual_link(self):
        _, out, _ = run_main("--help")
        positions = [out.index("\n%s\n  " % heading)
                     for heading in ("Usage:", "Options:", "Examples:", "Exit status:")]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("\n  2  Usage error (bad option or argument)\n", out)
        self.assertTrue(out.endswith("\n\nManual: https://labs.stech-sol.com/tools/sizemap\n"))

    def test_help_shows_the_website_examples(self):
        _, out, _ = run_main("--help")
        for example in WEBSITE_EXAMPLES:
            self.assertIn("\n  " + example + "\n", out)

    def test_help_fits_80_columns(self):
        _, out, _ = run_main("--help")
        for line in out.splitlines()[1:]:
            self.assertLessEqual(len(line), 80, line)

    def test_unknown_option_is_a_usage_error(self):
        code, out, err = run_main("--bogus")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertEqual(err, "sizemap: unrecognized arguments: --bogus\n" + USAGE_HINT)

    def test_bad_value_is_a_usage_error(self):
        code, _, err = run_main("--depth", "deep")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("sizemap: argument --depth/-d: invalid integer"), err)
        self.assertTrue(err.endswith(USAGE_HINT))


class TestHumanSize(unittest.TestCase):
    def test_bytes(self):
        self.assertEqual(human_size(0), "0 B")
        self.assertEqual(human_size(512), "512 B")
        self.assertEqual(human_size(1023), "1023 B")

    def test_kilobytes(self):
        self.assertEqual(human_size(1024), "1.0 KB")
        self.assertEqual(human_size(2048), "2.0 KB")
        self.assertEqual(human_size(102400), "100 KB")

    def test_megabytes_and_up(self):
        self.assertEqual(human_size(1024 * 1024), "1.0 MB")
        self.assertEqual(human_size(5 * 1024 * 1024), "5.0 MB")
        self.assertEqual(human_size(150 * 1024 * 1024), "150 MB")
        self.assertEqual(human_size(1024**3), "1.0 GB")
        self.assertEqual(human_size(1024**4), "1.0 TB")
        self.assertEqual(human_size(1024**5), "1.0 PB")


class TestParseSize(unittest.TestCase):
    def test_plain_bytes(self):
        self.assertEqual(parse_size("512"), 512)
        self.assertEqual(parse_size("512B"), 512)

    def test_units_are_powers_of_1024(self):
        self.assertEqual(parse_size("1KB"), 1024)
        self.assertEqual(parse_size("10MB"), 10 * 1024**2)
        self.assertEqual(parse_size("1GB"), 1024**3)
        self.assertEqual(parse_size("1TB"), 1024**4)
        self.assertEqual(parse_size("1PB"), 1024**5)

    def test_short_and_binary_spellings(self):
        self.assertEqual(parse_size("100M"), 100 * 1024**2)
        self.assertEqual(parse_size("2k"), 2048)
        self.assertEqual(parse_size("1GiB"), 1024**3)
        self.assertEqual(parse_size(" 5 mb "), 5 * 1024**2)

    def test_decimal(self):
        self.assertEqual(parse_size("1.5MB"), int(1.5 * 1024**2))

    def test_empty_means_no_minimum(self):
        self.assertEqual(parse_size(""), 0)
        self.assertEqual(parse_size(None), 0)

    def test_invalid_is_an_error(self):
        for bad in ("notasize", "10XB", "-5MB", "MB"):
            with self.assertRaises(ValueError, msg=bad):
                parse_size(bad)


class TestScanTree(TreeMixin, unittest.TestCase):
    def test_total_includes_everything(self):
        tree = scan(self.root)
        self.assertEqual(len(tree), 1)
        self.assertEqual(tree[0]["name"], "project")
        self.assertEqual(tree[0]["type"], "dir")
        self.assertEqual(tree[0]["size"], self.total)  # hidden files count toward totals

    def test_children_sorted_by_name(self):
        self.assertEqual(names(scan(self.root)[0]), ["logs/", "README.txt", "src/"])

    def test_children_sorted_by_size(self):
        root = scan(self.root, sort_by="size")[0]
        self.assertEqual(names(root), ["logs/", "src/", "README.txt"])
        sizes = [c["size"] for c in root["children"]]
        self.assertEqual(sizes, sorted(sizes, reverse=True))

    def test_directory_sizes_include_all_descendants(self):
        src = {c["name"]: c for c in scan(self.root)[0]["children"]}["src/"]
        self.assertEqual(src["size"], 1500)
        self.assertEqual(names(src), ["main.py", "util/"])

    def test_hidden_entries_are_skipped_by_default(self):
        self.assertNotIn(".git/", names(scan(self.root)[0]))
        self.assertNotIn(".env", names(scan(self.root)[0]))

    def test_hidden_entries_with_show_hidden(self):
        listed = names(scan(self.root, show_hidden=True)[0])
        self.assertIn(".git/", listed)
        self.assertIn(".env", listed)

    def test_min_size_filter(self):
        root = scan(self.root, min_size_bytes=1024 * 1024)[0]
        self.assertEqual(names(root), ["logs/"])
        self.assertEqual(root["size"], self.total)  # the total is not filtered

    def test_max_items(self):
        root = scan(self.root, max_items=2, sort_by="size")[0]
        self.assertEqual(names(root), ["logs/", "src/"])

    def test_max_depth(self):
        depth1 = scan(self.root, max_depth=1)[0]
        src = {c["name"]: c for c in depth1["children"]}["src/"]
        self.assertEqual(src["children"], [])
        self.assertEqual(src["size"], 1500)

        depth2 = scan(self.root, max_depth=2)[0]
        src = {c["name"]: c for c in depth2["children"]}["src/"]
        util = {c["name"]: c for c in src["children"]}["util/"]
        self.assertEqual(util["children"], [])

        depth3 = scan(self.root, max_depth=3)[0]
        src = {c["name"]: c for c in depth3["children"]}["src/"]
        util = {c["name"]: c for c in src["children"]}["util/"]
        self.assertEqual(names(util), ["util.py"])

    def test_depth_zero_shows_only_the_root(self):
        root = scan(self.root, max_depth=0)[0]
        self.assertEqual(root["children"], [])
        self.assertEqual(root["size"], self.total)

    def test_empty_directory(self):
        with tempfile.TemporaryDirectory() as empty:
            tree = scan(empty)
        self.assertEqual(tree[0]["children"], [])
        self.assertEqual(tree[0]["size"], 0)

    def test_get_dir_size(self):
        self.assertEqual(get_dir_size(self.root, skip=set()), self.total)
        self.assertEqual(get_dir_size(os.path.join(self.root, "src"), skip=set()), 1500)

    def test_symlinks_are_not_followed(self):
        os.symlink(self.root, os.path.join(self.root, "src", "loop"))
        os.symlink(os.path.join(self.root, "logs", "app.log"), os.path.join(self.root, "big"))
        tree = scan(self.root)
        self.assertEqual(tree[0]["size"], self.total)
        self.assertNotIn("big", names(tree[0]))

    def test_hard_links_are_counted_once(self):
        os.link(os.path.join(self.root, "logs", "app.log"), os.path.join(self.root, "app.log.bak"))
        self.assertEqual(scan(self.root)[0]["size"], self.total)

    def test_skipped_mount_points_are_not_entered(self):
        logs = os.path.join(self.root, "logs")
        tree = scan(self.root, skip={logs})
        self.assertEqual(tree[0]["size"], self.total - 3 * 1024 * 1024)
        self.assertNotIn("logs/", names(tree[0]))

    def test_very_deep_trees_do_not_overflow_the_stack(self):
        made = []
        self.addCleanup(lambda: [os.rmdir(d) for d in reversed(made)])
        path = self.root
        try:
            for _ in range(sys.getrecursionlimit() + 50):
                path = os.path.join(path, "d")
                os.mkdir(path)
                made.append(path)
        except OSError:
            self.skipTest("filesystem refuses such a deep path")
        write(os.path.join(path, "f"), 7)
        self.addCleanup(os.unlink, os.path.join(path, "f"))
        self.assertEqual(scan(self.root, max_depth=2)[0]["size"], self.total + 7)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can read everything")
    def test_unreadable_directories_are_counted(self):
        locked = os.path.join(self.root, "locked")
        write(os.path.join(locked, "secret"), 50)
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o700)
        stats = sizemap.ScanStats()
        tree = scan(self.root, stats=stats)
        self.assertEqual(stats.unreadable, 1)
        self.assertEqual(tree[0]["size"], self.total)


class TestPseudoMounts(unittest.TestCase):
    def test_reads_proc_mounts_format(self):
        with tempfile.NamedTemporaryFile("w", suffix=".mounts", delete=False) as fh:
            fh.write("proc /proc proc rw 0 0\n"
                     "sysfs /sys sysfs rw 0 0\n"
                     "/dev/sda1 / ext4 rw 0 0\n"
                     "tmpfs /run tmpfs rw 0 0\n"
                     "systemd-1 /mnt/auto\\040share autofs rw 0 0\n")
        self.addCleanup(os.unlink, fh.name)
        self.assertEqual(sizemap.pseudo_mount_points(fh.name), {"/proc", "/sys", "/mnt/auto share"})

    def test_missing_mounts_file(self):
        self.assertEqual(sizemap.pseudo_mount_points("/nonexistent/mounts"), set())


class TestFormatTree(unittest.TestCase):
    tree = [{
        "name": "root", "path": "/r", "size": 2048, "type": "dir",
        "children": [
            {"name": "file.txt", "path": "/r/file.txt", "size": 1024, "type": "file", "children": []},
            {"name": "sub/", "path": "/r/sub", "size": 1024, "type": "dir", "children": [
                {"name": "a.bin", "path": "/r/sub/a.bin", "size": 1024, "type": "file", "children": []},
            ]},
        ],
    }]

    def test_tree_lines(self):
        lines = [text for _, _, text in format_tree(self.tree)]
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[0].startswith("\u2514\u2500\u2500 \U0001f4c1 root"))
        self.assertIn("2.0 KB", lines[0])
        self.assertTrue(lines[1].startswith("    \u251c\u2500\u2500 \U0001f4c4 file.txt"))
        self.assertTrue(lines[3].startswith("        \u2514\u2500\u2500 \U0001f4c4 a.bin"))

    def test_lines_carry_path_and_size(self):
        path, size, _ = format_tree(self.tree)[1]
        self.assertEqual((path, size), ("/r/file.txt", 1024))

    def test_no_emoji(self):
        for _, _, text in format_tree(self.tree, use_emoji=False):
            self.assertNotIn("\U0001f4c1", text)
            self.assertNotIn("\U0001f4c4", text)

    def test_colour(self):
        plain = format_tree(self.tree)[0][2]
        coloured = format_tree(self.tree, color=True)[0][2]
        self.assertNotIn("\033[", plain)
        self.assertIn("\033[1;34m", coloured)  # directory names in bold blue

    def test_names_cannot_inject_terminal_escapes(self):
        tree = [{"name": "evil\x1b[2J\udcff", "path": "/x", "size": 1, "type": "file", "children": []}]
        text = format_tree(tree)[0][2]
        self.assertNotIn("\x1b", text)
        text.encode("utf-8")  # undecodable bytes in names no longer break printing


class TestJsonOutput(unittest.TestCase):
    def test_json_output_format(self):
        tree = [{"name": "root", "path": "/tmp", "size": 1024, "type": "dir", "children": [
            {"name": "f", "path": "/tmp/f", "size": 1024, "type": "file", "children": []}]}]
        parsed = json.loads(json_output(tree))
        self.assertEqual(parsed[0]["name"], "root")
        self.assertEqual(parsed[0]["size_human"], "1.0 KB")
        self.assertEqual(parsed[0]["children"][0]["type"], "file")

    def test_undecodable_names_produce_valid_json(self):
        tree = [{"name": "bad\udcff", "path": "/bad\udcff", "size": 0, "type": "file", "children": []}]
        out = json_output(tree)
        out.encode("utf-8")
        self.assertIn("bad\ufffd", json.loads(out)[0]["name"])


class TestCommandLine(TreeMixin, unittest.TestCase):
    """The website's examples and every documented flag."""

    def test_website_example_current_directory(self):
        """sizemap   (run inside the directory)"""
        cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, cwd)
        code, out, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("sizemap \u2014 " + os.path.realpath(self.root), out)
        self.assertIn("logs/", out)

    def test_website_example_full(self):
        """sizemap --path /var/log --depth 5 --sort size --min-size 100MB  (on our sample tree)"""
        code, out, _ = self.run_main("--path", self.root, "--depth", "5", "--sort", "size",
                                     "--min-size", "1MB")
        self.assertEqual(code, 0)
        self.assertIn("logs/", out)
        self.assertIn("app.log", out)
        self.assertNotIn("src/", out)
        self.assertNotIn("README.txt", out)

    def test_depth_flag(self):
        _, shallow, _ = self.run_main("-p", self.root, "-d", "1")
        _, deep, _ = self.run_main("-p", self.root, "-d", "3")
        self.assertNotIn("main.py", shallow)
        self.assertIn("util.py", deep)

    def test_sort_flag(self):
        _, by_name, _ = self.run_main("-p", self.root, "-s", "name")
        _, by_size, _ = self.run_main("-p", self.root, "-s", "size")
        self.assertLess(by_name.index("README.txt"), by_name.index("src/"))
        self.assertLess(by_size.index("src/"), by_size.index("README.txt"))

    def test_invalid_sort(self):
        code, _, err = self.run_main("-p", self.root, "-s", "date")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("sizemap: argument --sort/-s: invalid choice"), err)
        self.assertTrue(err.endswith(USAGE_HINT))

    def test_min_size_flag(self):
        _, out, _ = self.run_main("-p", self.root, "-m", "1KB")
        self.assertNotIn("README.txt", out)
        self.assertIn("src/", out)

    def test_invalid_min_size(self):
        code, _, err = self.run_main("-p", self.root, "--min-size", "lots")
        self.assertEqual(code, 2)
        self.assertIn("invalid size", err)

    def test_all_flag(self):
        _, out, _ = self.run_main("-p", self.root, "--all")
        self.assertIn(".git/", out)
        _, out, _ = self.run_main("-p", self.root, "-a")
        self.assertIn(".env", out)

    def test_json_flag(self):
        code, out, _ = self.run_main("-p", self.root, "--json")
        self.assertEqual(code, 0)
        parsed = json.loads(out)
        self.assertEqual(parsed[0]["size"], self.total)
        self.assertEqual(parsed[0]["path"], self.root)

    def test_json_short_flag(self):
        code, out, _ = self.run_main("-p", self.root, "-j", "-d", "1")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)[0]["name"], "project")

    def test_max_items_flag(self):
        _, out, _ = self.run_main("-p", self.root, "--max-items", "1", "-d", "1")
        self.assertIn("logs/", out)
        self.assertNotIn("src/", out)

    def test_no_emoji_flag(self):
        _, out, _ = self.run_main("-p", self.root, "--no-emoji")
        self.assertNotIn("\U0001f4c1", out)

    def test_no_colour_when_not_a_terminal(self):
        _, out, _ = self.run_main("-p", self.root)
        self.assertNotIn("\033[", out)

    def test_invalid_path(self):
        code, _, err = self.run_main("--path", "/nonexistent_path_xyz")
        self.assertEqual(code, 1)
        self.assertIn("not a directory", err)

    def test_path_to_a_file(self):
        code, _, err = self.run_main("--path", os.path.join(self.root, "README.txt"))
        self.assertEqual(code, 1)
        self.assertIn("not a directory", err)


class TestInstalledScript(unittest.TestCase):
    """The website installs the script as a symlink in /usr/local/bin."""

    def test_runs_through_a_symlink_from_another_directory(self):
        if not os.access(TOOL, os.X_OK):
            self.skipTest("sizemap.py is not executable")
        with tempfile.TemporaryDirectory() as tmp:
            link = os.path.join(tmp, "sizemap")
            os.symlink(TOOL, link)
            write(os.path.join(tmp, "data", "blob"), 4096)
            result = subprocess.run([link], cwd=tmp, capture_output=True, text=True, timeout=30)
            version = subprocess.run([link, "-V"], cwd=tmp, capture_output=True, text=True,
                                     timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("data/", result.stdout)
        self.assertEqual(version.stdout, BANNER)

    def test_help_through_a_symlink_names_the_tool(self):
        if not os.access(TOOL, os.X_OK):
            self.skipTest("sizemap.py is not executable")
        with tempfile.TemporaryDirectory() as tmp:
            link = os.path.join(tmp, "sizemap")
            os.symlink(TOOL, link)
            result = subprocess.run([link, "--help"], cwd=tmp, capture_output=True,
                                    text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("sizemap v1.0.1 \u2014 "))

    def test_errors_name_the_tool_not_the_file(self):
        """Run as sizemap.py, messages still say sizemap."""
        result = subprocess.run([sys.executable, TOOL, "--bogus"], capture_output=True,
                                text=True, timeout=30)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "sizemap: unrecognized arguments: --bogus\n" + USAGE_HINT)

    def test_output_piped_into_head_exits_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(50):
                write(os.path.join(tmp, "d%02d" % i, "f"), i)
            proc = subprocess.Popen([sys.executable, TOOL, "-p", tmp, "--max-items", "100"],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            proc.stdout.readline()
            proc.stdout.close()
            err = proc.stderr.read().decode()
            proc.stderr.close()
            code = proc.wait(timeout=30)
        self.assertNotIn("Traceback", err)
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
