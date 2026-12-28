# -*- coding: utf-8 -*-
"""Tests for docs/latency/tools/asmloops.py (issue #316).

The assembly text is written inside the tests, so no compiler is needed.
"""

import importlib.util
import os
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parent.parent
ASMLOOPS_PY = REPO / "docs" / "latency" / "tools" / "asmloops.py"


def _load():
    # The old asmloops.py read sys.argv at import time; pin it to an empty file so
    # that loading the module never depends on how pytest was invoked.
    saved = sys.argv
    sys.argv = ["asmloops", os.devnull]
    try:
        spec = importlib.util.spec_from_file_location("asmloops", ASMLOOPS_PY)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.argv = saved
    return mod


asmloops = _load()


def _run(tmp_path: Path, text: str, capsys):
    s = tmp_path / "t.s"
    s.write_text(text, encoding="utf-8")
    rc = asmloops.main([str(s)])
    return rc, capsys.readouterr()


# A loop that clang follows with a label: listed today, its numbers must not change.
LABELED_LOOP = """\
decode_frame:
.LBB0_1:
        ldr     w9, [x0], #4
        subs    x1, x1, #1
        b.ne    .LBB0_1
.LBB0_2:
        ret
"""

# The same loop with only a '// %bb.2:' comment after it (issue #316): clang wrote no
# label, so the old code glued 'ret' onto the loop block and never saw the jump back.
UNLABELED_LOOP = """\
f:
.LBB0_1:
        ldr     w9, [x0], #4
        subs    x1, x1, #1
        add     w8, w9, w8
        b.ne    .LBB0_1
// %bb.2:
        ret
"""


def test_loop_with_label_after_is_listed(tmp_path, capsys):
    rc, cap = _run(tmp_path, LABELED_LOOP, capsys)
    assert rc == 0
    assert "insns=   3" in cap.out          # ldr + subs + b.ne, same numbers as before
    assert "no inner loops found" not in cap.out


def test_loop_without_label_after_is_listed(tmp_path, capsys):
    rc, cap = _run(tmp_path, UNLABELED_LOOP, capsys)
    assert rc == 0
    assert "insns=   4" in cap.out          # ldr + subs + add + b.ne
    assert "no inner loops found" not in cap.out


def test_both_kinds_in_one_file(tmp_path, capsys):
    rc, cap = _run(tmp_path, LABELED_LOOP + UNLABELED_LOOP, capsys)
    assert rc == 0
    assert cap.out.count("vec_insns=") == 2
    assert "insns=   3" in cap.out
    assert "insns=   4" in cap.out


def test_forward_jump_is_not_a_loop(tmp_path, capsys):
    rc, cap = _run(
        tmp_path,
        "f:\n.LBB0_1:\n        subs    x1, x1, #1\n"
        "        b.ne    .LBB0_2\n.LBB0_2:\n        ret\n",
        capsys,
    )
    assert rc == 0
    assert "insns=" not in cap.out          # nothing listed as a loop
    assert "no inner loops found" in cap.out


def test_missing_file_is_one_line(tmp_path, capsys):
    rc = asmloops.main([str(tmp_path / "does_not_exist.s")])
    cap = capsys.readouterr()
    assert rc != 0
    assert "file not found" in cap.err
    assert "Traceback" not in cap.err


def test_no_file_name_is_one_line(capsys):
    rc = asmloops.main([])
    cap = capsys.readouterr()
    assert rc != 0
    assert "usage" in cap.err.lower()
    assert "Traceback" not in cap.err