#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""real_table.py — markdown table of iq_stats.py JSON files (real recordings or synthetic files)."""
import json
import sys

COLS = [("rms_z", "%.0f"), ("peak", "%d"), ("rail_pm", "%.1f"), ("rho_raw", "%.3f"), ("irr_db", "%.1f"),
        ("phase_imb_deg", "%.1f"), ("clicks_pm", "%.1f"), ("decoder_lines", "%d"), ("tip", "%.3f"),
        ("blank", "%.3f"), ("sync_h", "%.3f"), ("white_lp", "%.3f"), ("white_lp_ire", "%.0f"), ("porch_noise", "%.3f")]


def _rows(p):
    """The table rows of one iq_stats JSON file. The file is read as bytes so json.loads finds
    UTF-8 or UTF-16 by itself (PowerShell's `>` redirection saves UTF-16). A missing file, or a
    file that is not from iq_stats.py, ends the run with one line — before any of the table is
    printed, so a bad file never leaves a half table behind (issue #330)."""
    try:
        with open(p, "rb") as f:
            r = json.loads(f.read())
        # The table is made to be posted in public: only the file's own name, never the folder
        # path, which holds the person's name (Windows backslashes included).
        name = r["file"].replace("\\", "/").rsplit("/", 1)[-1]
        fs_ms = r["fs"] / 1e6
        rows = []
        for li, m in enumerate(r["lanes"]):
            cells = [(f % m[c]) if c in m and m[c] is not None else "–" for c, f in COLS]
            rows.append(f"| {name} | {fs_ms:.2f} | {li} | " + " | ".join(cells) + " |")
    except OSError:
        raise SystemExit("real_table: no such file: %s" % p)
    except (json.JSONDecodeError, UnicodeDecodeError, KeyError, TypeError, AttributeError):
        raise SystemExit("real_table: %s is not an iq_stats.py JSON file" % p)
    return rows


def main():
    paths = sys.argv[1:]
    if not paths:
        raise SystemExit("usage: real_table.py FILE.json [FILE.json ...]  (files from iq_stats.py --json)")
    rows = []
    for p in paths:  # read and check every file first, then print the table
        rows.extend(_rows(p))
    print("| file | fs MS/s | lane | " + " | ".join(c for c, _ in COLS) + " |")
    print("|" + "---|" * (len(COLS) + 3))
    for row in rows:
        print(row)


if __name__ == "__main__":
    main()