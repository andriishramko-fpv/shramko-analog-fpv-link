# -*- coding: utf-8 -*-
"""Tests for the delay measurement tools in docs/latency/tools (issue #360):
run test_rig_gate.py, rig_analyze.py loopselftest, test_g2g_refusal.py, and test_g2g_video.py
as separate programs and expect exit code 0.

Run: python -X utf8 -I -m pytest -q tests/test_delay_tools.py
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOLS_DIR = REPO / "docs" / "latency" / "tools"


def _run_tool(script_name, *args):
    """Run a tool from docs/latency/tools as a separate program, return (returncode, stdout, stderr)."""
    script = TOOLS_DIR / script_name
    cmd = [sys.executable, "-X", "utf8", "-I", str(script)] + list(args)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return result.returncode, result.stdout, result.stderr


def test_rig_gate():
    """test_rig_gate.py should exit with code 0."""
    code, out, err = _run_tool("test_rig_gate.py")
    if code != 0:
        # Show the end of the output to help diagnose
        tail = (out + err)[-500:] if (out + err) else "(no output)"
        raise AssertionError(f"test_rig_gate.py exited with {code}, tail:\n{tail}")


def test_rig_analyze_loopselftest():
    """rig_analyze.py loopselftest should exit with code 0."""
    code, out, err = _run_tool("rig_analyze.py", "loopselftest")
    if code != 0:
        tail = (out + err)[-500:] if (out + err) else "(no output)"
        raise AssertionError(f"rig_analyze.py loopselftest exited with {code}, tail:\n{tail}")


def test_g2g_refusal():
    """test_g2g_refusal.py should exit with code 0 (requires FFmpeg)."""
    # Check if FFmpeg is available
    if not shutil.which("ffmpeg"):
        # FFmpeg not installed, skip this test
        import pytest
        pytest.skip("FFmpeg not installed, skipping test_g2g_refusal.py")

    code, out, err = _run_tool("test_g2g_refusal.py")
    if code != 0:
        tail = (out + err)[-500:] if (out + err) else "(no output)"
        raise AssertionError(f"test_g2g_refusal.py exited with {code}, tail:\n{tail}")


def test_g2g_video():
    """test_g2g_video.py should exit with code 0 (requires FFmpeg)."""
    # Check if FFmpeg is available
    if not shutil.which("ffmpeg"):
        # FFmpeg not installed, skip this test
        import pytest
        pytest.skip("FFmpeg not installed, skipping test_g2g_video.py")

    code, out, err = _run_tool("test_g2g_video.py")
    if code != 0:
        tail = (out + err)[-500:] if (out + err) else "(no output)"
        raise AssertionError(f"test_g2g_video.py exited with {code}, tail:\n{tail}")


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