# -*- coding: utf-8 -*-
"""Tests for gallery.py changes (issue #359):
1. render_html adds "No picture" message when rows_filled is 0.
2. main() rejects when output path is a file.

Run: python -X utf8 -I -m pytest -q tests/test_gallery_no_picture.py
"""
import os
import sys
import tempfile
from pathlib import Path

# Add the demod/tools directory to the path so we can import gallery
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "demod" / "tools"))

import gallery


def test_render_html_no_picture_when_rows_filled_zero():
    """When rows_filled is 0, the card should show 'No picture' message."""
    entry = gallery.GalleryEntry(
        id="test",
        title="Test Recording",
        files=["test.iq"],
        format="single",
        lane="0",
        png="test.png",
        width=640,
        height=480,
        lines_written=0,
        lines_rejected=0,
        rows_filled=0,
        total_rows=480,
        clicks_pm=0,
        sample_rate_hz=1000000,
        line_samples=1.0,
        n_h=0,
        n_eq=0,
        n_broad=0,
        vsync_found=False,
    )
    html = gallery.render_html([entry])
    assert "No picture: the decoder found no usable line in this recording." in html


def test_render_html_no_picture_not_shown_when_rows_filled_positive():
    """When rows_filled > 0, the 'No picture' message should NOT appear."""
    entry = gallery.GalleryEntry(
        id="test",
        title="Test Recording",
        files=["test.iq"],
        format="single",
        lane="0",
        png="test.png",
        width=640,
        height=480,
        lines_written=100,
        lines_rejected=5,
        rows_filled=95,
        total_rows=480,
        clicks_pm=10,
        sample_rate_hz=1000000,
        line_samples=1.0,
        n_h=10,
        n_eq=5,
        n_broad=2,
        vsync_found=True,
    )
    html = gallery.render_html([entry])
    assert "No picture: the decoder found no usable line in this recording." not in html


def test_main_rejects_output_path_is_file():
    """When out_dir is a file, main() should return 2 and print an error."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
        f.write("test")
        temp_file = f.name

    try:
        # main() should return 2 when out_dir is a file
        exit_code = gallery.main([temp_file])
        assert exit_code == 2, f"Expected exit code 2, got {exit_code}"
    finally:
        os.unlink(temp_file)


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