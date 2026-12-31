#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
rxdfe_desc_probe.py — READ-ONLY RXDFE descriptor probe for DJI Goggles N3 / Goggles 3.

Purpose (analog issue #36): give the maintainer a reproducible, read-only snapshot of the RXDFE
submit-ring descriptors so the "GOOD vs 2x bring-up" question can be answered from evidence.
Run it once in the known-good state and once in the 2x bring-up state, then diff the two reports.

WHAT IT READS (all via `s2_usb3_ctl r32`, i.e. CMD_R32 — pure volatile reads, no writes):
  * Per RXDFE channel c (0..3): the channel control block at DTCM `0x52041000 + c*0x1000`.
      - `+0xA4`  ring_base pointer (where the descriptor ring lives, L1C DTCM `0x712xxxxx`)
      - `+0xB8`  tick counter (non-zero => the chain is live)
      - `+0x1C`  a LIVE counter/accumulator paired with `+0x18` (old-Jerry 31.12, G3 01.00.1300
                 l1c_bllk disasm + live Probe-8 capture). It moves on its own between reads, so it
                 is reported raw as a liveness cross-check only — it is NOT the ADC clock. The real
                 adc_clk_hz is `[r6+0x1C]` in the L1C DTCM *software* channel-config struct
                 (0xA8 B/entry; three discrete tiers 247/123.5/61.75 MHz), which this probe does not
                 read (software state at an L1C-dependent address).
  * The descriptor ring at ring_base: each descriptor is 0xA0 (160) bytes. For every descriptor
    the probe records the three fields the maintainer asked about:
      - `+0x18`  decimation mask
      - `+0x80`  resampler step
      - `+0x8C`  output cadence
    It reports the raw 32-bit words; interpretation (what GOOD vs 2x means) is left to the reader.

READ-ONLY, BY DESIGN:
  * It only ever runs `s2_usb3_ctl ping` and `s2_usb3_ctl r32 ...`. There is deliberately no code
    path that issues a write (`w32`), a capture, a tune, or anything that changes device state.
  * Root/transport is provided externally (Shramko Goggles Link temporary root + the loaded hook).
    This tool assumes the device is already in that state and simply reads from it.

PREREQUISITES on the device:
  * The volatile AP hook (`s2_ap_hook`) must be loaded so `usb0bulk10` (2ca3:1020 iface 10) is served.
  * `s2_usb3_ctl` must be present (default `/data/local/tmp/s2_usb3_ctl`, see --ctl).
  * The SDR daemon must NOT be running: it holds the same usb0bulk10 interface. Stop it first
    (`adb shell pkill -f s2_sdr_daemon` or just don't start it), otherwise the open will fail.

Usage:
  python -X utf8 -I tools/recon/rxdfe_desc_probe.py --dry-run            # print the plan, run nothing
  python -X utf8 -I tools/recon/rxdfe_desc_probe.py --serial <S> --label good --out rxdfe-good
  python -X utf8 -I tools/recon/rxdfe_desc_probe.py --serial <S> --label 2x   --out rxdfe-2x
  # then diff the two <out>/rxdfe-desc-report.json files

The tool refuses to run against a device model it does not recognise (N3 e3t_zv300 / Goggles 3
e3t_zv902) unless --force-model is passed. Output is written locally for review; strip the serial
before attaching a report to an issue.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

# --- RXDFE layout (verified against findings/sdr/rxdfe-and-iq-streaming.md and the daemon) -------
RXDFE_CH_BASE = 0x52041000      # channel c block = RXDFE_CH_BASE + c*0x1000
RXDFE_CH_STRIDE = 0x1000
RXDFE_NCH = 4                   # RXDFE0..RXDFE3
OFF_RING_BASE = 0xA4            # ring_base pointer word inside the channel block
OFF_TICK = 0xB8                 # tick counter word inside the channel block
OFF_COUNTER_0x1C = 0x1C         # hardware 0x5204101C word. old-Jerry 31.12 (G3 01.00.1300 l1c_bllk
                                # disasm): this is a LIVE counter/accumulator paired with +0x18 (live
                                # Probe-8 capture: 0x52041018=0x00005FA6, 0x5204101C=0x00005E78) — it
                                # moves on its own between reads, so it is NOT the ADC clock and must
                                # not be diffed across bring-ups as one. The real adc_clk_hz is
                                # [r6+0x1C] in the L1C DTCM *software* channel-config struct (0xA8 B/
                                # entry; three discrete tiers 247/123.5/61.75 MHz set by l1c_bllk
                                # 0x352a4..0x352ae via helper 0x3573c(mode)) — software state at an
                                # L1C-dependent address, which this probe does not read. Reported raw
                                # as a liveness cross-check only.
CH_BLOCK_WORDS = 48             # read 0x00..0xBF of the block (covers +0x1C, +0xA4 and +0xB8)

DESC_SIZE = 0xA0                # 160 bytes per descriptor
DESC_WORDS = DESC_SIZE // 4     # 40 words
OFF_DECIM = 0x18                # decimation mask
OFF_RESAMP = 0x80               # resampler step
OFF_CADENCE = 0x8C              # output cadence

# The descriptor ring lives in L1C DTCM (AP-reachable R6 window). Used only as a sanity hint.
L1C_DTCM_LO = 0x71200000
L1C_DTCM_HI = 0x712FFFFF

# Fixed, read-only command plan. (key, human description, device shell command template).
# Every command only reads. Do not add a command that changes device state.
# The {ctl} placeholder is the on-device path to s2_usb3_ctl; the {addr}/{count} placeholders are
# filled in at run time by build_plan().
READ_ONLY_PLAN = [
    ("ping",  "hook liveness (tick, dump id, rxdfetop)", "{ctl} ping"),
    ("chblk", "RXDFE channel control block (ring_base @+0xA4, tick @+0xB8)",
     "{ctl} r32 0x{addr} {count}"),
    ("desc",  "RXDFE descriptor ring (decim @+0x18, resamp @+0x80, cadence @+0x8C)",
     "{ctl} r32 0x{addr} {count}"),
]

ALLOWED_FIRST_TOKENS = {"ping", "r32"}  # s2_usb3_ctl subcommands the plan may invoke (read-only)


def _guard(subcommand: str) -> None:
    first = subcommand.strip().split()[0]
    if first not in ALLOWED_FIRST_TOKENS:
        raise SystemExit(f"refusing non-read-only s2_usb3_ctl command: {subcommand!r}")


def run_adb(adb: str, serial: str, shell_cmd: str, timeout: int = 60) -> str:
    argv = [adb, "-s", serial, "shell", shell_cmd]
    try:
        res = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return (res.stdout or "") + (("\n[stderr]\n" + res.stderr) if res.stderr.strip() else "")
    except subprocess.TimeoutExpired:
        return "[timeout]"
    except FileNotFoundError:
        raise SystemExit(f"adb not found: {adb}")


def detect_model(adb: str, serial: str) -> str:
    out = run_adb(adb, serial, "getprop ro.product.device")
    return out.strip().splitlines()[0] if out.strip() else ""


# --- r32 output parser ---------------------------------------------------------------------------
# s2_usb3_ctl r32 prints lines of the form:  0x<addr>: 0x<w0> 0x<w1> 0x<w2> 0x<w3>
# (four 32-bit words per line, addr is the byte address of the first word on the line).
_R32_LINE = re.compile(r"^0x([0-9a-fA-F]+):((?:\s+0x[0-9a-fA-F]{8})+)\s*$")


def parse_r32_output(text: str) -> dict:
    """Parse `s2_usb3_ctl r32` stdout into an {address: word} map. Unknown lines are ignored."""
    words = {}
    for line in text.splitlines():
        m = _R32_LINE.match(line.strip())
        if not m:
            continue
        base = int(m.group(1), 16)
        vals = [int(v, 16) for v in m.group(2).split()]
        for i, v in enumerate(vals):
            words[base + i * 4] = v
    return words


def read_block(runner, addr: int, count: int) -> dict:
    """Read `count` words starting at `addr` via the injected runner; return {addr: word}."""
    out = runner(f"{addr:#x} {count}")
    return parse_r32_output(out)


def probe_channel(runner, ch: int) -> dict:
    """Read one RXDFE channel block and, if ring_base looks valid, its descriptor ring."""
    base = RXDFE_CH_BASE + ch * RXDFE_CH_STRIDE
    blk = read_block(runner, base, CH_BLOCK_WORDS)
    ring_base = blk.get(base + OFF_RING_BASE, 0)
    tick = blk.get(base + OFF_TICK, 0)
    counter_0x1c = blk.get(base + OFF_COUNTER_0x1C, 0)
    result = {
        "channel": ch,
        "block_base": f"{base:#010x}",
        "ring_base": f"{ring_base:#010x}",
        "tick": tick,
        # Raw hardware [channel_base+0x1C]: a live counter/accumulator paired with +0x18 (old-Jerry
        # 31.12), NOT the ADC clock — moves between reads, liveness cross-check only (see the
        # OFF_COUNTER_0x1C comment). The real adc_clk_hz lives in the L1C software cfg struct.
        "counter_0x1C_raw": f"{counter_0x1c:#010x}",
        "ring_base_ok": bool(L1C_DTCM_LO <= ring_base <= L1C_DTCM_HI),
        "descriptors": [],
    }
    if not result["ring_base_ok"]:
        return result
    # Read the descriptor ring: desc_count descriptors, DESC_WORDS words each, in <=512-word chunks.
    desc_count = runner.desc_count
    descs = []
    done = 0
    while done < desc_count:
        n = min(desc_count - done, 512 // DESC_WORDS)  # whole descriptors that fit in one call
        words = read_block(runner, ring_base + done * DESC_SIZE, n * DESC_WORDS)
        for i in range(n):
            d = ring_base + (done + i) * DESC_SIZE
            descs.append({
                "index": done + i,
                "decim_mask": f"{words.get(d + OFF_DECIM, 0):#010x}",
                "resampler_step": f"{words.get(d + OFF_RESAMP, 0):#010x}",
                "output_cadence": f"{words.get(d + OFF_CADENCE, 0):#010x}",
            })
        done += n
    result["descriptors"] = descs
    return result


def build_report(serial: str, model: str, label: str, channels: list) -> dict:
    return {
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "serial": serial,
        "model": model,
        "label": label,
        "read_only": True,
        "transport": "s2_usb3_ctl r32 (CMD_R32)",
        "channels": channels,
    }


def summarize(report: dict) -> str:
    lines = []
    for c in report["channels"]:
        state = "live" if c["tick"] else ("ring_base set, tick=0" if c["ring_base"] != "0x00000000" else "idle/empty")
        lines.append(f"  ch{c['channel']} @{c['block_base']}: ring_base={c['ring_base']} tick={c['tick']} "
                     f"ctr0x1C={c.get('counter_0x1C_raw', '0x00000000')} ({state})")
        for d in c["descriptors"]:
            lines.append(
                f"      desc[{d['index']:2d}] decim={d['decim_mask']} "
                f"resamp={d['resampler_step']} cadence={d['output_cadence']}"
            )
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only RXDFE descriptor probe (analog #36).")
    ap.add_argument("--serial", help="adb serial of the (already temp-rooted, hook-loaded) goggles.")
    ap.add_argument("--adb", default="adb", help="path to adb (default: adb on PATH).")
    ap.add_argument("--ctl", default="/data/local/tmp/s2_usb3_ctl", help="on-device path to s2_usb3_ctl.")
    ap.add_argument("--out", default="rxdfe-desc-out", help="output directory (kept out of git).")
    ap.add_argument("--label", default="snapshot", help="free-form label stamped into the report (e.g. good / 2x).")
    ap.add_argument("--desc-count", type=int, default=12, help="how many descriptors per ring to read (default 12).")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and exit; touch no device.")
    ap.add_argument("--force-model", action="store_true", help="run even if the model is not N3/Goggles 3.")
    args = ap.parse_args()

    if args.desc_count < 1 or args.desc_count > 32:
        raise SystemExit("--desc-count must be between 1 and 32")

    print("Read-only RXDFE descriptor probe plan (no writes to the device):")
    for key, desc, tmpl in READ_ONLY_PLAN:
        # The subcommand is the token right after the on-device ctl path; guard that, not the path.
        sub = tmpl.split("{ctl}", 1)[1].strip().split()[0]
        _guard(sub)
        print(f"  - {key:6s} {desc}\n        $ adb shell {tmpl.format(ctl=args.ctl, addr='<addr>', count='<count>')}")

    if args.dry_run:
        print("\n--dry-run: plan validated as read-only, nothing was run.")
        return 0

    if not args.serial:
        raise SystemExit("a real run needs --serial (get it from `adb devices` after Shramko Goggles Link enabled root).")
    adb = shutil.which(args.adb) or args.adb

    model = detect_model(adb, args.serial)
    if model not in ("e3t_zv300", "e3t_zv902") and not args.force_model:
        raise SystemExit(f"device model is {model!r}, not N3 (e3t_zv300) or Goggles 3 (e3t_zv902). "
                         "Refusing. Use --force-model for your own unit.")

    def runner(r32_args: str) -> str:
        _guard("r32")
        return run_adb(adb, args.serial, f"{args.ctl} r32 {r32_args}")

    runner.desc_count = args.desc_count

    # Liveness check (informational; a failure here is reported but does not abort the reads).
    ping_out = run_adb(adb, args.serial, f"{args.ctl} ping")
    print("[read] ping ...")
    print(ping_out.strip())

    os.makedirs(args.out, exist_ok=True)
    channels = []
    for ch in range(RXDFE_NCH):
        print(f"[read] ch{ch} control block + descriptor ring ...")
        channels.append(probe_channel(runner, ch))

    report = build_report(args.serial, model, args.label, channels)
    with open(os.path.join(args.out, "rxdfe-desc-report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "rxdfe-desc-report.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"RXDFE descriptor probe — label={args.label} model={model} serial={args.serial}\n")
        fh.write(f"generated {report['generated']}  transport={report['transport']}\n\n")
        fh.write(summarize(report))
        fh.write("\n")

    print("\n" + summarize(report))
    print(f"\nWrote read-only RXDFE descriptor report to {args.out}. "
          "Review and strip the serial before sharing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())