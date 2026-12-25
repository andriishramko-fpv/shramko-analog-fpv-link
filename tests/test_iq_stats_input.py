# -*- coding: utf-8 -*-
"""Tests for demod/synth/iq_stats.py (issue #291): a missing, empty or too-short recording gets one clear
line naming the file and the reason, exit code 2, no traceback - and with --json stdout stays empty, so a
script never reads half a result. A small good file still gets its numbers."""

import json
from pathlib import Path
import subprocess
import sys

import numpy as np

REPO = Path(__file__).resolve().parents[1]
IQ_STATS_PY = REPO / "demod" / "synth" / "iq_stats.py"


def _run(path, layout="single", *extra):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(IQ_STATS_PY), str(path), layout, *extra],
        capture_output=True,
        text=True,
        cwd=str(REPO),
    )


def test_missing_file_is_named_and_exits_2(tmp_path):
    missing = tmp_path / "no_such_recording.iq"
    res = _run(missing)
    assert res.returncode == 2, res.stderr
    assert str(missing) in res.stderr
    assert "Traceback" not in res.stderr
    assert res.stdout == ""


def test_missing_file_with_json_keeps_stdout_empty(tmp_path):
    missing = tmp_path / "no_such_recording.iq"
    res = _run(missing, "single", "--json")
    assert res.returncode == 2, res.stderr
    assert res.stdout == ""
    assert str(missing) in res.stderr


def test_empty_file_is_named_and_exits_2(tmp_path):
    empty = tmp_path / "empty.iq"
    empty.write_bytes(b"")
    res = _run(empty)
    assert res.returncode == 2, res.stderr
    assert str(empty) in res.stderr
    assert "Traceback" not in res.stderr
    assert res.stdout == ""


def test_two_byte_file_is_named_and_exits_2(tmp_path):
    short = tmp_path / "short.iq"
    short.write_bytes(b"\x00\x01")  # one int16: not even one complete I/Q sample
    res = _run(short)
    assert res.returncode == 2, res.stderr
    assert str(short) in res.stderr
    assert "Traceback" not in res.stderr


def test_small_good_file_still_gets_its_numbers(tmp_path):
    good = tmp_path / "good.iq"
    good.write_bytes(np.array([1000, -500, 800, -300], dtype="<i2").tobytes())  # two complete I/Q samples
    res = _run(good)
    assert res.returncode == 0, res.stderr
    assert "lane 0" in res.stdout and "rms_z=" in res.stdout
    assert "Traceback" not in res.stderr
    js = _run(good, "single", "--json")
    assert js.returncode == 0, js.stderr
    assert json.loads(js.stdout)["samples"] == 2