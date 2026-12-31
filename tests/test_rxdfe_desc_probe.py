# -*- coding: utf-8 -*-
"""Regression tests for tools/recon/rxdfe_desc_probe.py (analog issue #36).

Uses a fake runner that returns synthetic `s2_usb3_ctl r32` output; never starts adb or touches a
device. Verifies the r32 parser, the channel-block extraction (ring_base @+0xA4, tick @+0xB8) and
the descriptor field extraction (decim @+0x18, resamp @+0x80, cadence @+0x8C).
"""

import importlib.util
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "rxdfe_desc_probe", os.path.join(REPO, "tools", "recon", "rxdfe_desc_probe.py")
)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def _r32_lines(base, words):
    """Render a {addr: word} dict the way s2_usb3_ctl r32 does: contiguous, 4 words per line.

    The real tool always reads a contiguous run of words from `base`, so this fills any gap with 0
    to keep the rendering contiguous (matching what the parser expects)."""
    addrs = sorted(words)
    if not addrs:
        return "\n"
    lo = addrs[0]
    hi = addrs[-1] + 4
    full = {a: words.get(a, 0) for a in range(lo, hi, 4)}
    lines = []
    addrs = sorted(full)
    i = 0
    while i < len(addrs):
        chunk = addrs[i:i + 4]
        line = f"0x{chunk[0]:08x}:" + "".join(f" 0x{full[a]:08x}" for a in chunk)
        lines.append(line)
        i += 4
    return "\n".join(lines) + "\n"


def _fake_channel_words(ring_base, tick, desc_words, counter_0x1C=0):
    """Build the {addr: word} map for one channel block + its descriptor ring."""
    words = {}
    base = probe.RXDFE_CH_BASE  # ch0 for the fake
    words[base + probe.OFF_RING_BASE] = ring_base
    words[base + probe.OFF_TICK] = tick
    words[base + probe.OFF_COUNTER_0x1C] = counter_0x1C
    for addr, w in desc_words.items():
        words[addr] = w
    return words


def test_parse_r32_output_maps_addresses_to_words():
    text = _r32_lines(0x52041000, {0x52041000: 0x11111111, 0x52041004: 0x22222222,
                                   0x52041008: 0x33333333, 0x5204100c: 0x44444444})
    words = probe.parse_r32_output(text)
    assert words[0x52041000] == 0x11111111
    assert words[0x5204100c] == 0x44444444
    assert len(words) == 4


def test_parse_r32_output_ignores_garbage_lines():
    text = "some noise\n0x52041000: 0x00000001 0x00000002 0x00000003 0x00000004\n[stderr]\nboom\n"
    words = probe.parse_r32_output(text)
    assert words[0x52041000] == 0x00000001
    assert words[0x5204100c] == 0x00000004
    assert len(words) == 4


def test_probe_channel_extracts_ring_base_and_tick():
    ring_base = 0x71213680
    tick = 12345
    fake = _fake_channel_words(ring_base, tick, {})

    def runner(r32_args):
        addr_s, count_s = r32_args.split()
        addr = int(addr_s, 16)
        count = int(count_s)
        # Return only the words the fake has in the requested range.
        window = {a: w for a, w in fake.items() if addr <= a < addr + count * 4}
        return _r32_lines(addr, window)

    runner.desc_count = 1
    res = probe.probe_channel(runner, 0)
    assert res["ring_base"] == f"{ring_base:#010x}"
    assert res["tick"] == tick
    assert res["ring_base_ok"] is True


def test_probe_channel_reports_counter_0x1C_raw():
    # The [channel_base+0x1C] word is a live counter/accumulator paired with +0x18 (old-Jerry 31.12),
    # NOT the ADC clock; it is reported raw as a liveness cross-check only.
    fake = _fake_channel_words(0x71213680, 5, {}, counter_0x1C=0x00005E78)

    def runner(r32_args):
        addr_s, count_s = r32_args.split()
        addr = int(addr_s, 16)
        count = int(count_s)
        window = {a: w for a, w in fake.items() if addr <= a < addr + count * 4}
        return _r32_lines(addr, window)

    runner.desc_count = 1
    res = probe.probe_channel(runner, 0)
    assert res["counter_0x1C_raw"] == "0x00005e78"
    # The mislabelled field must be gone: the probe no longer claims +0x1C is the ADC clock.
    assert "adc_clock_candidate" not in res


def test_probe_channel_marks_idle_when_ring_base_zero():
    def runner(r32_args):
        return _r32_lines(probe.RXDFE_CH_BASE, {})  # all-zero block

    runner.desc_count = 1
    res = probe.probe_channel(runner, 0)
    assert res["ring_base"] == "0x00000000"
    assert res["tick"] == 0
    assert res["ring_base_ok"] is False
    assert res["descriptors"] == []


def test_probe_channel_extracts_descriptor_fields():
    ring_base = 0x71213680
    # One descriptor with distinctive values at the three offsets.
    desc_words = {
        ring_base + probe.OFF_DECIM: 0x000000ff,
        ring_base + probe.OFF_RESAMP: 0x00010000,
        ring_base + probe.OFF_CADENCE: 0x00000007,
    }
    fake = _fake_channel_words(ring_base, 999, desc_words)

    def runner(r32_args):
        addr_s, count_s = r32_args.split()
        addr = int(addr_s, 16)
        count = int(count_s)
        window = {a: w for a, w in fake.items() if addr <= a < addr + count * 4}
        return _r32_lines(addr, window)

    runner.desc_count = 1
    res = probe.probe_channel(runner, 0)
    assert len(res["descriptors"]) == 1
    d = res["descriptors"][0]
    assert d["decim_mask"] == "0x000000ff"
    assert d["resampler_step"] == "0x00010000"
    assert d["output_cadence"] == "0x00000007"


def test_probe_channel_reads_multiple_descriptors():
    ring_base = 0x71213680
    desc_words = {}
    for i in range(3):
        desc_words[ring_base + i * probe.DESC_SIZE + probe.OFF_DECIM] = 0x10000000 | i
    fake = _fake_channel_words(ring_base, 7, desc_words)

    def runner(r32_args):
        addr_s, count_s = r32_args.split()
        addr = int(addr_s, 16)
        count = int(count_s)
        window = {a: w for a, w in fake.items() if addr <= a < addr + count * 4}
        return _r32_lines(addr, window)

    runner.desc_count = 3
    res = probe.probe_channel(runner, 0)
    assert len(res["descriptors"]) == 3
    assert res["descriptors"][2]["decim_mask"] == "0x10000002"


def test_summarize_labels_live_and_idle_channels():
    report = {
        "channels": [
            {"channel": 0, "block_base": "0x52041000", "ring_base": "0x00000000", "tick": 0,
             "ring_base_ok": False, "descriptors": []},
            {"channel": 2, "block_base": "0x52043000", "ring_base": "0x71213680", "tick": 5,
             "ring_base_ok": True,
             "descriptors": [{"index": 0, "decim_mask": "0x0000000f", "resampler_step": "0x00000000",
                              "output_cadence": "0x00000001"}]},
        ]
    }
    text = probe.summarize(report)
    assert "idle/empty" in text
    assert "live" in text
    assert "decim=0x0000000f" in text


if __name__ == "__main__":
    test_parse_r32_output_maps_addresses_to_words()
    test_parse_r32_output_ignores_garbage_lines()
    test_probe_channel_extracts_ring_base_and_tick()
    test_probe_channel_reports_counter_0x1C_raw()
    test_probe_channel_marks_idle_when_ring_base_zero()
    test_probe_channel_extracts_descriptor_fields()
    test_probe_channel_reads_multiple_descriptors()
    test_summarize_labels_live_and_idle_channels()
    print("OK")