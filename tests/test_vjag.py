# -*- coding: utf-8 -*-
"""The jaggedness tool must measure a good picture and name a bad one (#337).

``demod/cvbs_snap/tools/vjag.py`` measures how jagged the lines of a decoded
picture are. These tests build small PGM pictures in a temporary folder and pin
down what the tool does with each kind: a good picture is measured and the same
picture with a comment line in its header gives the same numbers; a cut-short,
foreign, missing, too-narrow or not-8-bit picture ends with one line on stderr
that names it and says why, the next picture is still measured, and the run ends
with exit code 1; no argument shows one usage line and ends with exit code 2.
"""

import importlib.util
import os

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VJAG = os.path.join(REPO, "demod", "cvbs_snap", "tools", "vjag.py")
spec = importlib.util.spec_from_file_location("vjag", VJAG)
vjag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vjag)

W = 640  # the narrowest picture the tool measures (columns 8..632 need width >= 640)


def picture(rows, maxval=255, comment=None):
    """A binary PGM (P5) of the given rows; ``comment`` adds a header comment line."""
    im = np.asarray(rows, dtype=np.uint8)
    h, w = im.shape
    head = b"P5\n"
    if comment is not None:
        c = comment if isinstance(comment, bytes) else comment.encode()
        head += c if c.endswith(b"\n") else c + b"\n"
    head += ("%d %d\n%d\n" % (w, h, maxval)).encode()
    return head + im.tobytes()


def varied(h=4):
    """Rows that differ from each other and from side to side, so the numbers are real."""
    base = np.arange(W * h).reshape(h, W) % 251
    return (base + (np.arange(h) * 37).reshape(h, 1)).astype(np.uint8)


def write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


def test_a_good_picture_is_measured(tmp_path, capsys):
    p = write(tmp_path, "good.pgm", picture(varied()))
    assert vjag.main(["vjag.py", p]) == 0
    out = capsys.readouterr().out
    assert "pairs" in out and "nan" not in out


def test_a_comment_line_gives_the_same_numbers(tmp_path, capsys):
    p = tmp_path / "pic.pgm"
    p.write_bytes(picture(varied()))
    assert vjag.main(["vjag.py", str(p)]) == 0
    plain = capsys.readouterr().out
    p.write_bytes(picture(varied(), comment=b"# Created by GIMP"))
    assert vjag.main(["vjag.py", str(p)]) == 0
    with_comment = capsys.readouterr().out
    assert with_comment == plain          # the same picture, the same numbers


def test_a_cut_short_picture_is_named_and_the_run_fails(tmp_path, capsys):
    full = picture(varied())
    p = write(tmp_path, "cut.pgm", full[: len(full) // 2])
    assert vjag.main(["vjag.py", p]) == 1
    err = capsys.readouterr()
    assert err.out == ""
    assert err.err.count("\n") == 1 and "cut.pgm" in err.err


def test_a_foreign_file_is_named(tmp_path, capsys):
    p = write(tmp_path, "foreign.pgm", b"this is not a picture, just some text\n")
    assert vjag.main(["vjag.py", p]) == 1
    err = capsys.readouterr()
    assert err.out == "" and err.err.count("\n") == 1 and "foreign.pgm" in err.err


def test_a_missing_file_is_named(tmp_path, capsys):
    p = str(tmp_path / "nonexistent.pgm")
    assert vjag.main(["vjag.py", p]) == 1
    err = capsys.readouterr()
    assert err.out == "" and err.err.count("\n") == 1 and "nonexistent.pgm" in err.err


def test_a_narrow_picture_is_refused(tmp_path, capsys):
    rows = (np.arange(100 * 4).reshape(4, 100) % 251).astype(np.uint8)
    p = write(tmp_path, "narrow.pgm", picture(rows))
    assert vjag.main(["vjag.py", p]) == 1
    err = capsys.readouterr()
    assert err.out == "" and err.err.count("\n") == 1 and "narrow.pgm" in err.err


def test_a_picture_that_is_not_8_bit_is_refused(tmp_path, capsys):
    p = write(tmp_path, "deep.pgm", picture(varied(), maxval=65535))
    assert vjag.main(["vjag.py", p]) == 1
    err = capsys.readouterr()
    assert err.out == "" and err.err.count("\n") == 1 and "deep.pgm" in err.err


def test_a_bad_picture_does_not_stop_the_next_one(tmp_path, capsys):
    bad = write(tmp_path, "bad.pgm", b"not a picture\n")
    good = write(tmp_path, "good.pgm", picture(varied()))
    assert vjag.main(["vjag.py", bad, good]) == 1     # one was bad
    cap = capsys.readouterr()
    assert "bad.pgm" in cap.err and cap.err.count("\n") == 1
    assert "good.pgm" in cap.out and "pairs" in cap.out   # the good one was still measured


def test_no_argument_shows_usage(capsys):
    assert vjag.main(["vjag.py"]) == 2
    cap = capsys.readouterr()
    assert cap.out == "" and cap.err.count("\n") == 1 and "usage" in cap.err