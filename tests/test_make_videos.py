# -*- coding: utf-8 -*-
"""make_test_video.py and make_g2g_videos.py must fail cleanly when FFmpeg is missing or broken.

No real FFmpeg is needed: the checks are exercised with shutil.which and subprocess.Popen
replaced, so the tests run anywhere (issue #329).
"""

import importlib.util
import os
import shutil
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(REPO, "docs", "latency", "tools")


def _load(name):
    # The old make_test_video.py ran at import time and read sys.argv; pin argv so that
    # loading the module never depends on how pytest was invoked.
    saved = sys.argv
    sys.argv = [name]
    try:
        spec = importlib.util.spec_from_file_location(name, os.path.join(TOOLS, name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


make_test_video = _load("make_test_video")
make_g2g_videos = _load("make_g2g_videos")


class _FakeStdin:
    def __init__(self, broken=False):
        self.broken = broken

    def write(self, b):
        if self.broken:
            raise BrokenPipeError

    def close(self):
        pass


class _FakeProc:
    def __init__(self, argv, broken=False, rc=1, **kw):
        self.argv = argv
        self.stdin = _FakeStdin(broken)
        self.returncode = None
        self._rc = rc

    def wait(self):
        self.returncode = self._rc
        return self._rc


def _failing_popen(broken=False, rc=1):
    def fake(argv, **kw):
        return _FakeProc(argv, broken=broken, rc=rc)
    return fake


def _no_popen(*a, **k):
    raise AssertionError("Popen must not be started when FFmpeg is missing")


# --------------------------------------------------------------------------------- FFmpeg missing
def test_test_video_without_ffmpeg_creates_no_file(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(subprocess, "Popen", _no_popen)
    out = tmp_path / "test240.mp4"
    rc = make_test_video.main([str(out)])
    assert rc != 0
    err = capsys.readouterr().err
    assert "ffmpeg" in err.lower()
    assert "Traceback" not in err
    assert not out.exists()


def test_g2g_without_ffmpeg_creates_no_folder(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(subprocess, "Popen", _no_popen)
    outdir = tmp_path / "g2g"
    rc = make_g2g_videos.main([str(outdir)])
    assert rc != 0
    err = capsys.readouterr().err
    assert "ffmpeg" in err.lower()
    assert "Traceback" not in err
    assert not outdir.exists()


# --------------------------------------------------------------------------------- FFmpeg fails
def test_test_video_ffmpeg_fails_reports_one_line(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(shutil, "which", lambda name: "C:/fake/ffmpeg.exe")
    monkeypatch.setattr(subprocess, "Popen", _failing_popen(broken=False, rc=1))
    out = tmp_path / "test240.mp4"
    rc = make_test_video.main([str(out)])
    assert rc != 0
    cap = capsys.readouterr()
    assert "ffmpeg" in cap.err.lower()
    assert "Traceback" not in cap.err
    assert "truth" not in cap.out          # the truth line waits for a successful encode


def test_test_video_ffmpeg_dies_early_no_traceback(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(shutil, "which", lambda name: "C:/fake/ffmpeg.exe")
    monkeypatch.setattr(subprocess, "Popen", _failing_popen(broken=True, rc=1))
    out = tmp_path / "test240.mp4"
    rc = make_test_video.main([str(out)])
    assert rc != 0
    cap = capsys.readouterr()
    assert "Traceback" not in cap.err
    assert "truth" not in cap.out


def test_test_video_prints_truth_only_after_success(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(shutil, "which", lambda name: "C:/fake/ffmpeg.exe")
    monkeypatch.setattr(subprocess, "Popen", _failing_popen(broken=False, rc=0))
    out = tmp_path / "test240.mp4"
    rc = make_test_video.main([str(out)])
    assert rc == 0
    assert capsys.readouterr().out.startswith("truth mean")


def test_g2g_ffmpeg_dies_early_reports(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(shutil, "which", lambda name: "C:/fake/ffmpeg.exe")
    monkeypatch.setattr(subprocess, "Popen", _failing_popen(broken=True, rc=1))
    outdir = tmp_path / "g2g"
    with pytest.raises(SystemExit) as exc:
        make_g2g_videos.main([str(outdir)])
    assert "ffmpeg" in str(exc.value.code).lower()