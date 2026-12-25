# -*- coding: utf-8 -*-
"""Input-error tests for docs/latency/tools/g2g_video.py (issue #307).

Each case must print ONE clear line to stderr and exit 2 -- no Python traceback.
The measurement itself (exit 0 = measured, exit 1 = refused) is untouched; these are the
input errors that previously crashed with a traceback. They are run with ffmpeg hidden from
PATH, so the whole file also passes on a machine that has no ffmpeg installed.
"""

import os
from pathlib import Path
import subprocess
import sys


REPO = Path(__file__).resolve().parents[1]
G2G_PY = REPO / "docs" / "latency" / "tools" / "g2g_video.py"


def _run(args, env=None):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(G2G_PY), "video", *args],
        capture_output=True,
        text=True,
        cwd=str(REPO),
        env=env,
    )


def test_region_with_three_numbers_is_named_and_exits_2(tmp_path):
    # --stim given three numbers: named, exit 2, caught before ffmpeg is ever needed.
    res = _run([str(tmp_path / "clip.mp4"), "--stim", "10,20,30", "--eye", "0,0,10,10"])
    assert res.returncode == 2, res.stderr
    assert "--stim" in res.stderr
    assert "Traceback" not in res.stderr


def test_missing_video_file_is_named_and_exits_2(tmp_path):
    missing = tmp_path / "no-such-clip.mp4"
    res = _run([str(missing), "--stim", "0,0,10,10", "--eye", "0,0,10,10"])
    assert res.returncode == 2, res.stderr
    assert str(missing) in res.stderr
    assert "Traceback" not in res.stderr


def test_missing_ffmpeg_is_reported_and_exits_2(tmp_path):
    # A clip that exists so the file check passes; ffmpeg is hidden from PATH so the tool
    # must report it is missing and exit 2. Passes with or without ffmpeg installed.
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"not a real video, but it exists")
    env = dict(os.environ)
    env["PATH"] = str(tmp_path)  # a directory that holds no ffmpeg
    res = _run([str(clip), "--stim", "0,0,10,10", "--eye", "0,0,10,10"], env=env)
    assert res.returncode == 2, res.stderr
    assert "ffmpeg" in res.stderr.lower()
    assert "Traceback" not in res.stderr