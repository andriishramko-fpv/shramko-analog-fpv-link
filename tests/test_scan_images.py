# -*- coding: utf-8 -*-
"""Tests for tools/analyze_sparrow2/scan_images.py (issue #300).

A wrong, missing or empty folder must not look like a result: name the folder
and exit 2 without writing a report. A folder holding at least one known image
still scans as before.
"""

from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
SCAN_PY = REPO / "tools" / "analyze_sparrow2" / "scan_images.py"


def _run(image_dir, *extra):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", str(SCAN_PY), str(image_dir), *extra],
        capture_output=True,
        text=True,
        cwd=str(REPO),
    )


def test_empty_folder_is_named_and_exits_2_without_report(tmp_path):
    report = tmp_path / "report.md"
    res = _run(tmp_path, "-o", str(report))
    assert res.returncode == 2, res.stderr
    assert str(tmp_path) in res.stderr
    assert not report.exists()


def test_missing_folder_is_named_and_exits_2(tmp_path):
    missing = tmp_path / "no_such_dir"
    res = _run(missing)
    assert res.returncode == 2, res.stderr
    assert str(missing) in res.stderr


def test_folder_with_a_known_image_still_scans(tmp_path):
    (tmp_path / "cp.img").write_bytes(b"made-up firmware bytes for the test\n")
    res = _run(tmp_path)
    assert res.returncode == 0, res.stderr
    assert "# Sparrow2 images: offline strings scan" in res.stdout