# tools/recon — read-only Goggles 3 diagnostic (Phase 1)

`goggles_recon.py` answers the make-or-break question for a software-only analog path: does Goggles 3 expose an
authorized way to get the radio's raw I/Q samples to the CPU? (See [../../docs/ROADMAP.md](../../docs/ROADMAP.md).)

**It is read-only.** It runs only a fixed list of read commands (`getprop`, `cat /proc/...`, `dmesg`, `ls`,
`sha256sum` of modem-firmware files for cataloguing). It never writes to the device — no partition writes, no
remount, no firmware change, no `/system`, no bootloader, no modem write — and there is no code path that could.
It does not modify or disassemble firmware, and it does not bypass anything.

## Prerequisites

1. A DJI Goggles 3 connected over USB with temporary root enabled by
   [Shramko Goggles Link](https://github.com/AndriiShramko/shramko-goggles-link) (one in-memory DUML frame; no
   flash write). That root goes away on power-off.
2. `adb` available (e.g. `platform-tools`).

## Run

```bash
# see exactly what it would do, run nothing:
python -X utf8 -I tools/recon/goggles_recon.py --dry-run

# real read-only run (writes results to a folder OUTSIDE git):
python -X utf8 -I tools/recon/goggles_recon.py --serial <ADB_SERIAL> --out /u/DJI-analog/recon-out
```

It refuses to run unless the device reports model `e3t_zv902` (Goggles 3), so you cannot point it at the wrong
device by accident (`--force-model` overrides, for your own other unit).

## What to send

A test report is one of the most useful contributions. Run `--dry-run` to see the commands, run the real scan on
your goggles, **review the output and remove any serial numbers**, and attach `recon-report.json` plus the
relevant `*.txt` to an issue with the `test-on-your-goggles` label. That builds the evidence base across firmware
versions without anyone writing to a device.

---

# `integra_recon.py`: read-only Goggles Integra inventory (issue #74, medium)

Answers issue [#74](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/74) steps 1 and 2 and proof
items 1 to 4 (device identification with serials masked, exact firmware, SHA-256 list, dry-run output).
Standard library only; runs on Linux, Windows and macOS (macOS untested).

- **Part A: host side, runs no command on the goggles.** Lists what the PC sees on USB for DJI's vendor ID
  `2ca3` only: VID:PID, product strings, interface classes (adb / serial / vendor bulk ...), and whether
  `adb devices -l` lists the unit. Linux reads `/sys/bus/usb/devices` (no `lsusb`), Windows asks PowerShell's
  `Get-PnpDevice`, macOS asks `system_profiler`. **Serials and Windows container ids are masked** everywhere.
- **Part B: on-device inventory (model, firmware, radio images, hashes): never run.** It needs a shell on the
  goggles, and no public Integra shell path is known. The tool prints the read-only plan, says why it stops and
  attempts no exploit. It can only parse recorded outputs (`--fixture`).
- **Identity gate.** `e3t` on USB is a platform name shared by several goggles, and no verified Integra model
  code is public yet, so the tool never says "Integra" from USB alone. It refuses a device whose strings name
  Goggles 2 / 3 / N3 (`zv900` / `zv902` / `zv300`), a BootROM-mode device (PID `0040`), and a menu model that is
  not an Integra. With several DJI devices plugged in it lists them and needs `--select <location>`.

```bash
# the plan, nothing read or run:
python -X utf8 -I tools/recon/integra_recon.py --dry-run
# offline run on the synthetic fixture (what the tests use):
python -X utf8 -I tools/recon/integra_recon.py --fixture tests/fixtures/integra_recon/synthetic --out recon-out/integra-dry
# real run: goggles on, on USB, in their normal mode. Model and firmware typed from the goggles' own menu:
python -X utf8 -I tools/recon/integra_recon.py --menu-model "DJI Goggles Integra" --menu-firmware "<as shown>"
```

On Windows run it from PowerShell or Git Bash (not WSL, which does not see the USB device). Output goes to
`recon-out/integra/` (git-ignored): `integra-recon-report.json` and `SHA256SUMS.txt` (the tool and the report).
Read the report before you attach it to the issue.

---

# `rxdfe_desc_probe.py`: read-only RXDFE descriptor probe (issue #36)

Answers the maintainer's "GOOD vs 2x bring-up" question on [issue #36](https://github.com/AndriiShramko/shramko-analog-fpv-link/issues/36)
with evidence from a real device, without writing anything. It reads the RXDFE submit-ring descriptors over the
volatile hook's `usb0bulk10` interface using `s2_usb3_ctl r32` (CMD_R32 — pure volatile reads).

**It is read-only.** It only ever runs `s2_usb3_ctl ping` and `s2_usb3_ctl r32 ...`. There is deliberately no code
path that issues a write (`w32`), a capture, a tune, or anything that changes device state.

## What it reads

- Per RXDFE channel `c` (0..3): the channel control block at DTCM `0x52041000 + c*0x1000` —
  `+0xA4` ring_base pointer, `+0xB8` tick counter (non-zero ⇒ the chain is live), and `+0x1C` reported raw as a
  liveness cross-check. **`+0x1C` is NOT the ADC clock:** old-Jerry's 31.12 follow-up on #36 (G3 01.00.1300
  `l1c_bllk` disassembly + a live Probe-8 capture) shows hardware `0x5204101C` is a live counter/accumulator
  paired with `+0x18` that moves on its own between reads. The real `adc_clk_hz` is `[r6+0x1C]` in the L1C DTCM
  *software* channel-config struct (0xA8 B/entry; three discrete tiers — 247 / 123.5 / 61.75 MHz — set by
  `l1c_bllk 0x352a4..0x352ae` via helper `0x3573c(mode)`); that is software state at an L1C-dependent address,
  which this probe does not read. The 1x-vs-2x latch question is answered by the descriptor fields below, not
  by `+0x1C`.
- The descriptor ring at `ring_base` (L1C DTCM `0x712xxxxx`): each descriptor is `0xA0` (160) bytes. For every
  descriptor it records the three fields the maintainer asked about — `+0x18` decimation mask, `+0x80` resampler
  step, `+0x8C` output cadence — as raw 32-bit words. Interpretation is left to the reader.

## Prerequisites

1. The volatile AP hook (`s2_ap_hook`) loaded, so `usb0bulk10` (`2ca3:1020` iface 10) is served.
2. `s2_usb3_ctl` on the device (default `/data/local/tmp/s2_usb3_ctl`; override with `--ctl`).
3. The SDR daemon must NOT be running — it holds the same `usb0bulk10` interface. Stop it first
   (`adb shell pkill -f s2_sdr_daemon`), otherwise the open fails.
4. Temporary root + `adb` (as for `goggles_recon.py`).

## Run

```bash
# see exactly what it would do, run nothing:
python -X utf8 -I tools/recon/rxdfe_desc_probe.py --dry-run

# snapshot in the known-good state, then in the 2x bring-up state:
python -X utf8 -I tools/recon/rxdfe_desc_probe.py --serial <ADB_SERIAL> --label good --out rxdfe-good
python -X utf8 -I tools/recon/rxdfe_desc_probe.py --serial <ADB_SERIAL> --label 2x   --out rxdfe-2x

# then diff the two reports:
diff rxdfe-good/rxdfe-desc-report.txt rxdfe-2x/rxdfe-desc-report.txt
```

It refuses to run unless the device reports model `e3t_zv300` (N3) or `e3t_zv902` (Goggles 3)
(`--force-model` overrides, for your own other unit). Output goes to the `--out` folder (keep it out of git):
`rxdfe-desc-report.json` and `rxdfe-desc-report.txt`. Review the report and strip the serial before attaching it
to an issue.
