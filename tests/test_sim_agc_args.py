# -*- coding: utf-8 -*-
"""Tests for the argparse validation of sim_agc.py (issue #357): boot_index must be 0-13,
--out FOLDER is required when boot_index != 12 (to avoid overwriting repository pictures).

Run: python -X utf8 -I -m pytest -q tests/test_sim_agc_args.py
"""
import os
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM_AGC = os.path.join(REPO, "demod", "dsp", "agc", "sim_agc.py")


def _run(args):
    """Run sim_agc.py with the given args, return (returncode, stdout, stderr)."""
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-I", SIM_AGC] + args,
        capture_output=True,
        text=True,
        timeout=10,
    )
    return result.returncode, result.stdout, result.stderr


def test_boot_index_0_accepted():
    """boot_index 0 is valid (with --out to avoid overwriting repo pictures)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        code, out, err = _run(["0", "--out", tmpdir])
        assert code == 0, f"exit {code}, stderr: {err}"
        assert "boot index 0" in out


def test_boot_index_13_accepted():
    """boot_index 13 is valid (with --out)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        code, out, err = _run(["13", "--out", tmpdir])
        assert code == 0, f"exit {code}, stderr: {err}"
        assert "boot index 13" in out


def test_boot_index_12_accepted_without_out():
    """boot_index 12 (default) is valid without --out."""
    code, out, err = _run([])
    assert code == 0, f"exit {code}, stderr: {err}"
    assert "boot index 12" in out


def test_boot_index_negative_rejected():
    """boot_index -1 is rejected with a clear error."""
    code, out, err = _run(["-1"])
    assert code != 0, f"expected failure, got exit {code}"
    assert "boot_index must be 0-13" in err or "invalid" in err.lower()


def test_boot_index_too_large_rejected():
    """boot_index 99 is rejected with a clear error."""
    code, out, err = _run(["99"])
    assert code != 0, f"expected failure, got exit {code}"
    assert "boot_index must be 0-13" in err or "invalid" in err.lower()


def test_boot_index_non_integer_rejected():
    """boot_index 'abc' is rejected (argparse handles this)."""
    code, out, err = _run(["abc"])
    assert code != 0, f"expected failure, got exit {code}"
    # argparse prints a usage message and an error about invalid int value
    assert "invalid" in err.lower() or "error" in err.lower()


def test_boot_index_not_12_requires_out():
    """boot_index != 12 without --out is rejected."""
    code, out, err = _run(["5"])
    assert code != 0, f"expected failure, got exit {code}"
    assert "--out" in err or "required" in err.lower()


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            print("PASS", name)
        except Exception as e:
            failed += 1
            print("FAIL", name, type(e).__name__, e)
    sys.exit(1 if failed else 0)