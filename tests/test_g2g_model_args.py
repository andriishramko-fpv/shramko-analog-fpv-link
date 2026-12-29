# -*- coding: utf-8 -*-
"""Tests for the argparse validation of g2g_model.py (issue #358): --n must be at least 1,
--seed must not be negative.

Run: python -X utf8 -I -m pytest -q tests/test_g2g_model_args.py
"""
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
G2G_MODEL = os.path.join(REPO, "docs", "latency", "tools", "g2g_model.py")


def _run(args):
    """Run g2g_model.py with the given args, return (returncode, stdout, stderr)."""
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-I", G2G_MODEL] + args,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.returncode, result.stdout, result.stderr


def test_n_zero_rejected():
    """--n 0 is rejected with a clear error."""
    code, out, err = _run(["--n", "0"])
    assert code != 0, f"expected failure, got exit {code}"
    assert "--n must be at least 1" in err or "error" in err.lower()


def test_n_negative_rejected():
    """--n -5 is rejected with a clear error."""
    code, out, err = _run(["--n", "-5"])
    assert code != 0, f"expected failure, got exit {code}"
    assert "--n must be at least 1" in err or "error" in err.lower()


def test_seed_negative_rejected():
    """--seed -1 is rejected with a clear error."""
    code, out, err = _run(["--seed", "-1"])
    assert code != 0, f"expected failure, got exit {code}"
    assert "--seed must not be negative" in err or "error" in err.lower()


def test_n_positive_accepted():
    """--n 1 is valid (with a small run to keep the test fast)."""
    code, out, err = _run(["--n", "1"])
    assert code == 0, f"exit {code}, stderr: {err}"
    assert "DISPLAY-ROUTE.md" in out


def test_seed_zero_accepted():
    """--seed 0 is valid."""
    code, out, err = _run(["--seed", "0"])
    assert code == 0, f"exit {code}, stderr: {err}"
    assert "DISPLAY-ROUTE.md" in out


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