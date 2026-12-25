# -*- coding: utf-8 -*-
"""Tests for the ``wav`` subcommand of docs/latency/tools/rig_analyze.py (issue #309).

A short synthetic recording with a known 30 ms stimulus->eyepiece delay, saved as 16, 24
and 32 bit, must give one and the same measurement; an 8-bit recording, or a one-channel
recording without --mono-mix, must be refused with a single clear line and exit code 2.
"""

import importlib.util
from pathlib import Path
import sys
import wave

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[1]
RIG_PY = REPO / "docs" / "latency" / "tools" / "rig_analyze.py"

spec = importlib.util.spec_from_file_location("rig_analyze", str(RIG_PY))
rig = importlib.util.module_from_spec(spec)
sys.modules["rig_analyze"] = rig
spec.loader.exec_module(rig)

FS = 48000


def _synthetic():
    """Two-channel recording: a stimulus square wave plus the same wave delayed 30 ms; the
    eyepiece channel is modulated by a 100 Hz PWM so the flicker filter has a clear peak."""
    dur = 1.5
    n = int(FS * dur)
    t = np.arange(n) / FS
    stim = np.zeros(n)
    eye = np.zeros(n)
    tt, level = 0.2, 0
    while tt < dur - 0.3:
        level ^= 1
        stim[int(tt * FS):] = level
        eye[int((tt + 0.030) * FS):] = level
        tt += 0.25
    eye = eye * (np.sin(2 * np.pi * 100 * t) > -0.6)
    inter = np.empty((n, 2))
    inter[:, 0] = stim
    inter[:, 1] = eye
    return inter


def _write_wav(path, sampwidth, signal):
    signal = np.asarray(signal)
    if signal.ndim == 1:
        signal = signal.reshape(-1, 1)
    n, nch = signal.shape
    if sampwidth == 1:
        raw = np.round(signal * 255).astype(np.uint8).reshape(-1).tobytes()
    else:
        maxv = (1 << (sampwidth * 8 - 1)) - 1
        q = np.round(signal * maxv).astype(np.int64).reshape(-1)
        if sampwidth == 2:
            raw = q.astype("<i2").tobytes()
        elif sampwidth == 4:
            raw = q.astype("<i4").tobytes()
        else:  # 24-bit: three little-endian bytes per sample
            b = np.empty((q.size, 3), dtype=np.uint8)
            for k in range(3):
                b[:, k] = (q >> (8 * k)) & 0xFF
            raw = b.tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(nch)
        w.setsampwidth(sampwidth)
        w.setframerate(FS)
        w.writeframes(raw)


def test_16_24_32bit_give_one_result(tmp_path):
    inter = _synthetic()
    med = {}
    for sw in (2, 3, 4):
        p = tmp_path / ("rec_%dbit.wav" % (sw * 8))
        _write_wav(p, sw, inter)
        res = rig.analyze_wav(str(p))
        med[sw] = (res["onset"]["median"], res["mid"]["median"])
    assert med[3][0] == pytest.approx(med[2][0], abs=1e-6)
    assert med[3][1] == pytest.approx(med[2][1], abs=1e-6)
    assert med[4][0] == pytest.approx(med[2][0], abs=1e-6)
    assert med[4][1] == pytest.approx(med[2][1], abs=1e-6)
    assert med[3][0] == pytest.approx(30.0, abs=1.0)  # the known delay is 30 ms


def test_8bit_is_refused_with_one_line(tmp_path, capsys):
    p = tmp_path / "rec_8bit.wav"
    _write_wav(p, 1, _synthetic())
    with pytest.raises(SystemExit) as exc:
        rig.analyze_wav(str(p))
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err
    assert len(err.strip().splitlines()) == 1
    assert "not supported" in err


def test_one_channel_is_refused_with_one_line(tmp_path, capsys):
    p = tmp_path / "mono.wav"
    _write_wav(p, 2, _synthetic()[:, 0])
    with pytest.raises(SystemExit) as exc:  # default --stim 0 --eye 1 needs two channels
        rig.analyze_wav(str(p))
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err
    assert len(err.strip().splitlines()) == 1
    assert "channel" in err