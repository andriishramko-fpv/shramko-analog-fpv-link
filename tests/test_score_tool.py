# -*- coding: utf-8 -*-
"""Tests for demod/cvbs_snap/tools/score.py (issue #299).

The side-by-side comparison is saved in the folder of the first compared picture, named
from that picture's full name (first.pgm -> first_compare.png); with fewer than two files
the tool prints one usage line and exits 2. The printed scores are unchanged.
"""

from pathlib import Path
import subprocess
import sys

import numpy as np

REPO = Path(__file__).resolve().parents[1]
SCORE_PY = REPO / "demod" / "cvbs_snap" / "tools" / "score.py"


def _write_pgm(path, arr):
    h, w = arr.shape
    path.write_bytes(b"P5\n%d %d\n255\n" % (w, h) + arr.astype(np.uint8).tobytes())


def _pictures(tmp_path):
    folder = tmp_path / "my_runs"  # a folder with "_" in its name, as in the issue example
    folder.mkdir()
    ref = folder / "ref.pgm"
    first = folder / "first.pgm"
    _write_pgm(ref, np.full((16, 640), 128, np.uint8))
    _write_pgm(first, np.tile(np.arange(640, dtype=np.uint8), (16, 1)))
    return folder, ref, first


def _run(tmp_path, *args):
    return subprocess.run([sys.executable, "-X", "utf8", "-I", str(SCORE_PY), *args],
                          capture_output=True, text=True, cwd=str(tmp_path))


def test_compare_is_saved_in_the_first_pictures_folder_under_its_full_name(tmp_path):
    folder, ref, first = _pictures(tmp_path)
    res = _run(tmp_path, str(ref), str(first))
    assert res.returncode == 0, res.stderr
    assert (folder / "first_compare.png").is_file()
    assert not list(tmp_path.glob("*_compare.png"))  # nothing lands one folder higher
    assert "wrote" in res.stdout


def test_fewer_than_two_files_prints_one_usage_line_and_exit_2(tmp_path):
    folder, ref, first = _pictures(tmp_path)
    for args in ((), (str(ref),)):  # without any file, or with only the clean one
        res = _run(tmp_path, *args)
        assert res.returncode == 2
        assert "usage" in res.stderr
        assert len(res.stderr.strip().splitlines()) == 1