sizemap 1.0.1
Compact directory tree with human-readable sizes. Sortable, filterable,
depth-limited.

Walks a directory tree and shows a compact, colourised view of disk usage.
Shows total size per directory including all children, with human-readable
units (KB, MB, GB, TB). Supports depth limiting, size-based sorting,
minimum-size filtering, and JSON output. Skips hidden directories by default.
Uses os.scandir for performance. Better than du -sh because it shows the full
tree structure.

  Version:   1.0.1
  Language:  Python
  Platform:  Linux, with Python 3.10 or newer
  Licence:   MIT
  Manual:    https://labs.stech-sol.com/tools/sizemap
  Source:    https://github.com/s-tech-labs/sizemap

FEATURES
  - Compact tree view with human-readable sizes (KB, MB, GB, TB)
  - Depth limiting, size sorting, and minimum-size filtering
  - Hidden directory skipping with --all flag
  - JSON output for scripting
  - Single os.scandir pass over the tree

INSTALL
  curl -LO https://labs.stech-sol.com/downloads/sizemap/1.0.1/sizemap_1.0.1.tar.gz
  tar xzf sizemap_1.0.1.tar.gz
  chmod +x sizemap/sizemap.py
  sudo ln -s $PWD/sizemap/sizemap.py /usr/local/bin/sizemap

  Check the download against the published SHA-256 checksums:
    curl -LO https://labs.stech-sol.com/downloads/sizemap/1.0.1/sizemap_1.0.1_checksums.txt
    sha256sum --check --ignore-missing sizemap_1.0.1_checksums.txt

USAGE
  sizemap v1.0.1 — Compact directory tree with human-readable sizes. Sortable, filterable, depth-limited.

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

REQUIREMENTS
  - Python 3.10 or newer, standard library only.
  - Dependencies: stdlib only — os, sys, stat

BUILD FROM SOURCE
  git clone https://github.com/s-tech-labs/sizemap.git
  cd sizemap
  chmod +x sizemap.py
  ./sizemap.py --version

TEST
  python3 -m unittest -v

LICENCE
  MIT. Copyright (c) 2026 S-Tech Solutions. See LICENSE.

---
Part of S-Tech Labs (https://labs.stech-sol.com), the open source side of
S-Tech Solutions (https://stech-sol.com). For work bigger than a small tool,
Corporate IO (https://corporate-io.com) is S-Tech's custom software house.
