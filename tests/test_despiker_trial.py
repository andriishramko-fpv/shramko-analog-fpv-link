# -*- coding: utf-8 -*-
"""The despiker trial must run on a real recording and name a bad input (#338).

``demod/cvbs_snap/tools/despiker_trial.py`` runs the 3-tap median despiker trial on a
committed I/Q recording. These tests pin down what it does with each kind of input: the
committed clean recording (demod/data/s8_1.iq) runs the full trial and ends with exit code
0; an empty file, a file of a few bytes and a missing file each end with one line on stderr
that names the file and says why, no trial table, and exit code 2; a made-up random-noise
recording fails the tool's own clean-capture check, still prints the table (it is the
evidence), and ends with exit code 1.
"""

import importlib.util
import os
import sys

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESPIKER = os.path.join(REPO, "demod", "cvbs_snap", "tools", "despiker_trial.py")
CLEAN = os.path.join(REPO, "demod", "data", "s8_1.iq")
spec = importlib.util.spec_from_file_location("despiker_trial", DESPIKER)
despiker_trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(despiker_trial)


def run(tmp_path, name, data, monkeypatch, capsys):
    """Write ``data`` to a temp recording, run the trial on it, return (code, out, err)."""
    p = tmp_path / name
    p.write_bytes(data)
    monkeypatch.setattr(sys, "argv", ["despiker_trial.py", str(p)])
    code = despiker_trial.main()
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def test_the_committed_recording_runs_the_trial_and_passes(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["despiker_trial.py", CLEAN])
    code = despiker_trial.main()
    cap = capsys.readouterr()
    assert code == 0
    assert "PASS: no loss" in cap.out          # the clean check passed
    assert cap.err == ""                       # nothing complained
    # the trial table is still there, with all five click rates and the verdict
    assert "clicks/1000" in cap.out
    for rate in (1, 5, 10, 20, 50):
        assert f"\n{rate:>11} |" in cap.out
    assert "Verdict target" in cap.out


def test_an_empty_file_is_named_and_the_run_stops(tmp_path, monkeypatch, capsys):
    code, out, err = run(tmp_path, "empty.iq", b"", monkeypatch, capsys)
    assert code == 2
    assert out == ""                           # no trial table from nothing
    assert err.count("\n") == 1 and "empty.iq" in err
    assert "1000" in err                       # the reason names the bar


def test_a_few_bytes_are_named_and_the_run_stops(tmp_path, monkeypatch, capsys):
    # 10 bytes = 5 int16 = a couple of I/Q samples: far too few for a meaningful trial.
    code, out, err = run(tmp_path, "few.iq", bytes(range(10)), monkeypatch, capsys)
    assert code == 2
    assert out == ""                           # no trial table from a handful of samples
    assert err.count("\n") == 1 and "few.iq" in err
    assert "1000" in err


def test_a_missing_file_is_named_and_the_run_stops(tmp_path, monkeypatch, capsys):
    p = tmp_path / "nonexistent.iq"
    monkeypatch.setattr(sys, "argv", ["despiker_trial.py", str(p)])
    code = despiker_trial.main()
    cap = capsys.readouterr()
    assert code == 2
    assert cap.out == ""
    assert cap.err.count("\n") == 1 and "nonexistent.iq" in cap.err


def test_random_noise_fails_the_clean_check_and_the_run_fails(tmp_path, monkeypatch, capsys):
    # Enough samples to pass the length bar, but pure noise: the despiker must modify it,
    # so the clean-capture check fails and the run ends with exit code 1 (table still shown).
    rng = np.random.default_rng(7)
    iq = rng.integers(-32768, 32767, size=10000, dtype="<i2")
    code, out, err = run(tmp_path, "noise.iq", iq.tobytes(), monkeypatch, capsys)
    assert code == 1
    assert "FAIL: loss on clean" in out        # the clean check failed
    assert "clicks/1000" in out                # the table is still printed as the evidence
    assert err == ""