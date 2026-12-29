# -*- coding: utf-8 -*-
"""Tests for argument validation in decode_data.c and snap_probe.c (issue #361).

Both programs now reject misspelled recording types and invalid LANE values with
a clear error message and non-zero exit code, rather than silently treating them
as 'single' or antenna 0.

This test builds both programs with zig cc and verifies the validation works
correctly on real recordings from demod/data/.
"""

import os
import subprocess
import sys
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(REPO, "demod", "data")
CVBS_SNAP_DIR = os.path.join(REPO, "demod", "cvbs_snap")

# Check if ziglang is available
try:
    subprocess.run([sys.executable, "-m", "ziglang", "version"], 
                   capture_output=True, check=True, timeout=5)
    ZIGLANG_AVAILABLE = True
except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
    ZIGLANG_AVAILABLE = False


@pytest.fixture(scope="module")
def build_dir(tmp_path_factory):
    """Build both programs once for the test module."""
    if not ZIGLANG_AVAILABLE:
        pytest.skip("ziglang not installed")
    
    build_dir = tmp_path_factory.mktemp("c_tool_build")
    
    # Build decode_data
    decode_data_bin = os.path.join(str(build_dir), "decode_data")
    if sys.platform == "win32":
        decode_data_bin += ".exe"
    
    cmd = [
        sys.executable, "-m", "ziglang", "cc", "-O2",
        "-I", CVBS_SNAP_DIR,
        "-o", decode_data_bin,
        os.path.join(DATA_DIR, "decode_data.c"),
        os.path.join(CVBS_SNAP_DIR, "cvbs_snap.c"),
        "-lm"
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, timeout=30)
    if result.returncode != 0:
        pytest.skip(f"Failed to build decode_data: {result.stderr}")
    
    # Build snap_probe
    snap_probe_bin = os.path.join(str(build_dir), "snap_probe")
    if sys.platform == "win32":
        snap_probe_bin += ".exe"
    
    cmd = [
        sys.executable, "-m", "ziglang", "cc", "-O2",
        "-I", CVBS_SNAP_DIR,
        "-o", snap_probe_bin,
        os.path.join(REPO, "demod", "synth", "snap_probe.c"),
        "-lm"
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, timeout=30)
    if result.returncode != 0:
        pytest.skip(f"Failed to build snap_probe: {result.stderr}")
    
    return {
        "decode_data": decode_data_bin,
        "snap_probe": snap_probe_bin,
        "build_dir": str(build_dir)
    }


@pytest.mark.parametrize("recording_type", ["single", "pair"])
def test_decode_data_valid_types(build_dir, recording_type):
    """decode_data accepts 'single' and 'pair' recording types."""
    # Use a real recording
    test_file = os.path.join(DATA_DIR, "b5_0c.iq")
    if not os.path.exists(test_file):
        pytest.skip(f"Test recording not found: {test_file}")
    
    out_file = os.path.join(build_dir["build_dir"], "test_output.pgm")
    
    cmd = [
        build_dir["decode_data"],
        out_file,
        test_file,
        recording_type
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, timeout=10)
    
    # Should succeed (exit 0) or fail with a different error (file not found, etc.)
    # but NOT with "recording type must be" error
    assert "recording type must be" not in result.stderr, \
        f"decode_data rejected valid type '{recording_type}': {result.stderr}"


@pytest.mark.parametrize("bad_type", ["Single", "PAIR", "pair ", " single", "singl", "pr", "x"])
def test_decode_data_rejects_bad_types(build_dir, bad_type):
    """decode_data rejects misspelled recording types."""
    test_file = os.path.join(DATA_DIR, "b5_0c.iq")
    if not os.path.exists(test_file):
        pytest.skip(f"Test recording not found: {test_file}")
    
    out_file = os.path.join(build_dir["build_dir"], "test_output.pgm")
    
    cmd = [
        build_dir["decode_data"],
        out_file,
        test_file,
        bad_type
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, timeout=10)
    
    # Should fail with exit code 1 and clear error message
    assert result.returncode == 1, \
        f"decode_data should reject bad type '{bad_type}' with exit 1, got {result.returncode}"
    assert "recording type must be" in result.stderr, \
        f"decode_data error message should mention 'recording type must be', got: {result.stderr}"
    assert bad_type in result.stderr, \
        f"decode_data error message should mention the bad type '{bad_type}', got: {result.stderr}"


@pytest.mark.parametrize("lane", ["0", "1", "mrc", "div"])
def test_decode_data_valid_lanes(build_dir, lane):
    """decode_data accepts valid LANE values."""
    test_file = os.path.join(DATA_DIR, "b5_0c.iq")
    if not os.path.exists(test_file):
        pytest.skip(f"Test recording not found: {test_file}")
    
    out_file = os.path.join(build_dir["build_dir"], "test_output.pgm")
    
    # Set LANE environment variable
    env = os.environ.copy()
    env["LANE"] = lane
    
    cmd = [
        build_dir["decode_data"],
        out_file,
        test_file,
        "single"
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, env=env, timeout=10)
    
    # Should succeed or fail with a different error, but NOT with "LANE must be" error
    assert "LANE must be" not in result.stderr, \
        f"decode_data rejected valid LANE '{lane}': {result.stderr}"


@pytest.mark.parametrize("bad_lane", ["2", "7", "x", "-1", "m", "d"])
def test_decode_data_rejects_bad_lanes(build_dir, bad_lane):
    """decode_data rejects invalid LANE values."""
    test_file = os.path.join(DATA_DIR, "b5_0c.iq")
    if not os.path.exists(test_file):
        pytest.skip(f"Test recording not found: {test_file}")
    
    out_file = os.path.join(build_dir["build_dir"], "test_output.pgm")
    
    # Set LANE environment variable
    env = os.environ.copy()
    env["LANE"] = bad_lane
    
    cmd = [
        build_dir["decode_data"],
        out_file,
        test_file,
        "single"
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, env=env, timeout=10)
    
    # Should fail with exit code 1 and clear error message
    assert result.returncode == 1, \
        f"decode_data should reject bad LANE '{bad_lane}' with exit 1, got {result.returncode}"
    assert "LANE must be" in result.stderr, \
        f"decode_data error message should mention 'LANE must be', got: {result.stderr}"


def test_decode_data_rejects_odd_arguments(build_dir):
    """decode_data rejects odd number of file arguments."""
    test_file = os.path.join(DATA_DIR, "b5_0c.iq")
    if not os.path.exists(test_file):
        pytest.skip(f"Test recording not found: {test_file}")
    
    out_file = os.path.join(build_dir["build_dir"], "test_output.pgm")
    
    # Pass 5 arguments: out_file, file1, type1, file2 (no type for file2)
    # This should trigger the "arguments must come in pairs" error
    cmd = [
        build_dir["decode_data"],
        out_file,
        test_file,
        "single",
        test_file  # Second file without type
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, timeout=10)
    
    # Should fail with exit code 1 and clear error message
    assert result.returncode == 1, \
        f"decode_data should reject odd arguments with exit 1, got {result.returncode}"
    assert "arguments must come in pairs" in result.stderr, \
        f"decode_data error message should mention 'arguments must come in pairs', got: {result.stderr}"


@pytest.mark.parametrize("recording_type", ["single", "pair"])
def test_snap_probe_valid_types(build_dir, recording_type):
    """snap_probe accepts 'single' and 'pair' recording types."""
    test_file = os.path.join(DATA_DIR, "b5_0c.iq")
    if not os.path.exists(test_file):
        pytest.skip(f"Test recording not found: {test_file}")
    
    cmd = [
        build_dir["snap_probe"],
        test_file,
        recording_type
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, timeout=10)
    
    # Should succeed (exit 0) or fail with a different error
    # but NOT with "recording type must be" error
    assert "recording type must be" not in result.stderr, \
        f"snap_probe rejected valid type '{recording_type}': {result.stderr}"


@pytest.mark.parametrize("bad_type", ["Single", "PAIR", "pair ", " single", "singl", "pr", "x"])
def test_snap_probe_rejects_bad_types(build_dir, bad_type):
    """snap_probe rejects misspelled recording types."""
    test_file = os.path.join(DATA_DIR, "b5_0c.iq")
    if not os.path.exists(test_file):
        pytest.skip(f"Test recording not found: {test_file}")
    
    cmd = [
        build_dir["snap_probe"],
        test_file,
        bad_type
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, timeout=10)
    
    # Should fail with exit code 2 and clear error message
    assert result.returncode == 2, \
        f"snap_probe should reject bad type '{bad_type}' with exit 2, got {result.returncode}"
    assert "recording type must be" in result.stderr, \
        f"snap_probe error message should mention 'recording type must be', got: {result.stderr}"
    assert bad_type in result.stderr, \
        f"snap_probe error message should mention the bad type '{bad_type}', got: {result.stderr}"


@pytest.mark.parametrize("lane", ["0", "1", "mrc", "div"])
def test_snap_probe_valid_lanes(build_dir, lane):
    """snap_probe accepts valid lane values."""
    test_file = os.path.join(DATA_DIR, "b5_0c.iq")
    if not os.path.exists(test_file):
        pytest.skip(f"Test recording not found: {test_file}")
    
    cmd = [
        build_dir["snap_probe"],
        test_file,
        "single",
        lane
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, timeout=10)
    
    # Should succeed or fail with a different error, but NOT with "lane must be" error
    assert "lane must be" not in result.stderr, \
        f"snap_probe rejected valid lane '{lane}': {result.stderr}"


@pytest.mark.parametrize("bad_lane", ["2", "7", "x", "-1", "m", "d"])
def test_snap_probe_rejects_bad_lanes(build_dir, bad_lane):
    """snap_probe rejects invalid lane values."""
    test_file = os.path.join(DATA_DIR, "b5_0c.iq")
    if not os.path.exists(test_file):
        pytest.skip(f"Test recording not found: {test_file}")
    
    cmd = [
        build_dir["snap_probe"],
        test_file,
        "single",
        bad_lane
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, timeout=10)
    
    # Should fail with exit code 2 and clear error message
    assert result.returncode == 2, \
        f"snap_probe should reject bad lane '{bad_lane}' with exit 2, got {result.returncode}"
    assert "lane must be" in result.stderr, \
        f"snap_probe error message should mention 'lane must be', got: {result.stderr}"