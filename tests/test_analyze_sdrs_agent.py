# -*- coding: utf-8 -*-
"""Tests for tools/recon/analyze_sdrs_agent.py (issue #315).

A tiny made-up re_xref helper is written into the temporary folder, so neither
the real helper nor any firmware file is needed.
"""

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOOL_PY = REPO / "tools" / "recon" / "analyze_sdrs_agent.py"

spec = importlib.util.spec_from_file_location("analyze_sdrs_agent", TOOL_PY)
analyze_sdrs_agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyze_sdrs_agent)

GOOD_HELPER = """\
import os, sys
log = os.path.join(os.path.dirname(os.path.abspath(__file__)), "calls.log")
with open(log, "a", encoding="utf-8") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
print("ok")
"""

BAD_HELPER = """\
import sys
sys.exit(1)
"""


def _setup(tmp_path: Path, helper: str = GOOD_HELPER):
    d = tmp_path / "helper"
    d.mkdir()
    (d / "re_xref.py").write_text(helper, encoding="utf-8")
    elf = tmp_path / "dji_sdrs_agent"
    elf.write_bytes(b"\x7fELF fake")
    return d / "re_xref.py", elf


def test_working_helper_runs_nine_searches(tmp_path, capsys):
    helper, elf = _setup(tmp_path)
    rc = analyze_sdrs_agent.main([str(elf), "--re-xref", str(helper)])
    assert rc == 0
    calls = (tmp_path / "helper" / "calls.log").read_text(encoding="utf-8").splitlines()
    assert len(calls) == 9                       # 8 string xrefs + 1 immediate xref
    assert calls[0].endswith("str 0x2f")
    assert calls[-1] == f"{elf} imm 0x2f 0x2c"
    assert "Traceback" not in capsys.readouterr().err


def test_failing_helper_exits_1(tmp_path, capsys):
    helper, elf = _setup(tmp_path, helper=BAD_HELPER)
    rc = analyze_sdrs_agent.main([str(elf), "--re-xref", str(helper)])
    assert rc == 1
    assert "Traceback" not in capsys.readouterr().err


def test_missing_helper_is_one_line(tmp_path, capsys):
    _, elf = _setup(tmp_path)
    rc = analyze_sdrs_agent.main([str(elf), "--re-xref", str(tmp_path / "no_such_re_xref.py")])
    assert rc == 2
    err = capsys.readouterr().err
    assert "no_such_re_xref.py" in err
    assert "Traceback" not in err


def test_missing_file_is_one_line(tmp_path, capsys):
    helper, _ = _setup(tmp_path)
    rc = analyze_sdrs_agent.main([str(tmp_path / "no_such_elf"), "--re-xref", str(helper)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "no_such_elf" in err
    assert "Traceback" not in err