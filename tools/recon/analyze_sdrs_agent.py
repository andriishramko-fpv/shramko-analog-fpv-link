#!/usr/bin/env python3
"""Standard offline analysis of dji_sdrs_agent (aarch64 ELF, stripped).

Goal: locate the context of the `-c 0x2f` command and the CP command contract
(group/target/subcommand encoding used by dji_mb_ctrl).

Usage:
  python analyze_sdrs_agent.py <path-to-dji_sdrs_agent> [--re-xref PATH]

Runs a battery of re_xref.py queries (string xrefs + immediate xrefs for 0x2f,
0x2c, group 9, target 6) and prints disassembly of each function found.
re_xref.py is not part of this repository: point --re-xref at it, or keep it
in the refs folder next to the repository clone. Exit code: 2 when the helper
or the file to search is missing, 1 when one of the searches fails.
"""
import argparse, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
# default: the refs folder next to the repository clone (the old fallback to one
# private drive is gone; --re-xref overrides this, issue #315)
DEFAULT_RE_XREF = os.path.normpath(os.path.join(HERE, "..", "..", "..",
                                                "refs", "Rosiv-analog-rx", "recon-out", "re_xref.py"))


def run(args):
    print(f"\n$ {' '.join(args)}")
    r = subprocess.run([sys.executable] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    print(r.stdout.rstrip() or "(no output)")
    if r.stderr.strip():
        print("STDERR:", r.stderr.strip())
    return r.returncode


def main(argv=None):
    ap = argparse.ArgumentParser(prog="analyze_sdrs_agent.py",
                                 description="re_xref battery on dji_sdrs_agent")
    ap.add_argument("elf", help="path to the dji_sdrs_agent file from the goggles")
    ap.add_argument("--re-xref", metavar="PATH", default=DEFAULT_RE_XREF,
                    help="path to re_xref.py (default: the refs folder next to the repository)")
    args = ap.parse_args(argv)

    if not os.path.isfile(args.re_xref):
        print(f"re_xref helper not found: {args.re_xref}", file=sys.stderr)
        return 2
    if not os.path.isfile(args.elf):
        print(f"file not found: {args.elf}", file=sys.stderr)
        return 2

    print(f"=== re_xref on {args.elf} ===")
    # 1. strings hinting at the command contract
    for sub in ("0x2f", "diag", "-c", "sdrs", "mb_ctrl", "group", "subcmd", "target"):
        if run([args.re_xref, args.elf, "str", sub]) != 0:
            return 1
    # 2. immediates: the probe command bytes
    if run([args.re_xref, args.elf, "imm", "0x2f", "0x2c"]) != 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())