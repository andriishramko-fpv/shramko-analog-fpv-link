# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the number checks of demod/synth/gen_iq.py (issue #355): a bad number is rejected before generate()
with one line naming the option, exit code 2, and no file written. Every case below fails on the old code, which
wrote a garbage file with only numpy warnings (--knee 0, --level-a nan, --ppm nan, --start-line nan), looped or went
dead (--scan --scan-period 0), silently ignored the value (--holes -1, --clicks -4), or stopped deep inside
generate() with a long traceback (--rx-bw 0, --rx-bw -5, --hole-min 9000 --hole-max 100, --seed -1, a missing
output folder). A recording made with good numbers is unchanged (test_synth_iq.py covers the signal and must pass
untouched).

Run: python -X utf8 -I -m pytest -q tests/test_gen_iq_limits.py   (or, without pytest:
python -X utf8 -I tests/test_gen_iq_limits.py)
"""
import contextlib
import io
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYNTH = os.path.join(ROOT, "demod", "synth")
sys.path.insert(0, SYNTH)
import gen_iq  # noqa: E402

try:
    import pytest  # noqa: F401  (kept for parity with the other synth tests)
except ImportError:
    pytest = None


def _run(out, *args):
    """Run gen_iq.main with the given output path; return (exit_code, stderr_text). exit_code is 0 when main
    returned normally, otherwise the SystemExit code (ap.error / argparse exits with 2)."""
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            rc = gen_iq.main([out, *args])
    except SystemExit as e:
        return e.code, err.getvalue()
    return rc, err.getvalue()


def _rejected(option, *args):
    """Each bad number must stop with exit 2, one line naming the option, and write no file."""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o.iq")
        code, err = _run(out, *args)
        assert code == 2, (args, code, err)
        assert option in err, (args, err)
        assert "Traceback" not in err, err
        assert not os.path.exists(out), (args, "a file was written despite the error")
        return err


def test_knee_zero_is_rejected():
    _rejected("--knee", "--knee", "0", "--duration", "0.001")


def test_level_nan_is_rejected():
    _rejected("--level-a", "--level-a", "nan", "--duration", "0.001")


def test_scan_period_zero_is_rejected():
    _rejected("--scan-period", "--scan", "--scan-period", "0", "--duration", "0.001")


def test_holes_negative_is_rejected():
    _rejected("--holes", "--holes", "-1", "--duration", "0.001")


def test_clicks_negative_is_rejected():
    _rejected("--clicks", "--clicks", "-4", "--duration", "0.001")


def test_hole_min_above_hole_max_is_rejected():
    _rejected("--hole-min", "--holes", "2", "--hole-min", "9000", "--hole-max", "100", "--duration", "0.001")


def test_hole_min_below_one_is_rejected():
    _rejected("--hole-min", "--holes", "2", "--hole-min", "0", "--duration", "0.001")


def test_rx_bw_zero_is_rejected():
    _rejected("--rx-bw", "--rx-bw", "0", "--duration", "0.001")


def test_rx_bw_negative_is_rejected():
    _rejected("--rx-bw", "--rx-bw", "-5", "--duration", "0.001")


def test_ppm_nan_is_rejected():
    _rejected("--ppm", "--ppm", "nan", "--duration", "0.001")


def test_start_line_nan_is_rejected():
    _rejected("--start-line", "--start-line", "nan", "--duration", "0.001")


def test_seed_negative_is_rejected():
    _rejected("--seed", "--seed", "-1", "--duration", "0.001")


def test_missing_output_folder_is_rejected():
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "no_such_folder", "o.iq")
        code, err = _run(out, "--duration", "0.001")
        assert code == 2, (code, err)
        assert "Traceback" not in err, err
        assert not os.path.exists(out)


def test_good_numbers_still_work():
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o.iq")
        code, err = _run(out, "--duration", "0.001", "--start-line", "200", "--seed", "1",
                         "--layout", "pair", "--clicks", "50", "--fades", "5", "--holes", "1",
                         "--scan", "--scan-period", "0.01", "--level-a", "1700", "--level-b", "900")
        assert code == 0, (code, err)
        assert os.path.getsize(out) > 0
        assert os.path.exists(out + ".json")


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            print("PASS", name)
        except Exception as e:                        # noqa: BLE001
            failed += 1
            print("FAIL", name, type(e).__name__, e)
    sys.exit(1 if failed else 0)