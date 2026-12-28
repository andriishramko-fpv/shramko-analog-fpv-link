# -*- coding: utf-8 -*-
"""The device tree dumper must say plainly what is wrong with a bad file (#336).

``docs/latency/tools/fdt.py`` turns a ``.dtb`` into dts-like text. On a good file its
text must not change; on a cut-short file, a file of another kind, a missing file
name, or no argument at all it must end with one line on stderr that names the file
and says what is wrong, nothing on stdout, and a non-zero exit -- not a Python error.
The tiny device tree below is built with ``struct`` inside the test; no real device
tree from any device is added to the repository.
"""

import importlib.util
import os
import struct
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FDT = os.path.join(REPO, "docs", "latency", "tools", "fdt.py")
spec = importlib.util.spec_from_file_location("fdt", FDT)
fdt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fdt)


def build_dtb():
    """A tiny device tree: a root node with one text property and one number property.

    Header 40 bytes, structure block 52 bytes (root node, ``label = "goggles"``,
    ``reg = <0x1234>``, end node, end), strings block 10 bytes (``label\\0reg\\0``).
    """
    strings = b"label\0reg\0"                       # "label" at offset 0, "reg" at offset 6
    off_struct = 40
    off_strings = off_struct + 52
    body = (
        struct.pack(">I", 1) + b"\0\0\0\0" +                      # FDT_BEGIN_NODE, empty root name
        struct.pack(">III", 3, 8, 0) + b"goggles\0" +             # FDT_PROP  label = "goggles"
        struct.pack(">III", 3, 4, 6) + struct.pack(">I", 0x1234) +  # FDT_PROP  reg = <0x1234>
        struct.pack(">I", 2) +                                    # FDT_END_NODE
        struct.pack(">I", 9)                                      # FDT_END
    )
    total = off_strings + len(strings)
    header = struct.pack(">10I", 0xd00dfeed, total, off_struct, off_strings,
                         0, 16, 1, 16, len(strings), len(body))
    return header + body + strings


GOOD_TEXT = '/ {\n  label = "goggles";\n  reg = <0x1234>;\n};\n'


def test_a_good_file_keeps_its_exact_text(tmp_path, capsys):
    p = tmp_path / "good.dtb"
    p.write_bytes(build_dtb())
    fdt.main(str(p))
    assert capsys.readouterr().out == GOOD_TEXT


def test_a_cut_short_file_ends_with_one_line(tmp_path, capsys):
    full = build_dtb()
    # 4 and 20: header incomplete; 44, 64, 82, 92, 101: cut in the middle of the
    # structure, of a property value, of the strings block, or one byte short.
    for cut in (4, 20, 44, 64, 82, 92, 101):
        p = tmp_path / "cut.dtb"
        p.write_bytes(full[:cut])
        capsys.readouterr()
        with pytest.raises(SystemExit) as ei:
            fdt.main(str(p))
        msg = ei.value.code
        assert isinstance(msg, str), "must end with a message, not a traceback"
        assert "\n" not in msg, "one line only"
        assert p.name in msg, "the line must name the file"
        assert capsys.readouterr().out == "", "nothing on stdout"


def test_a_file_of_another_kind_ends_with_one_line(tmp_path, capsys):
    p = tmp_path / "foreign.dtb"
    p.write_bytes(b"this is not a device tree, just some bytes of text")
    capsys.readouterr()
    with pytest.raises(SystemExit) as ei:
        fdt.main(str(p))
    msg = ei.value.code
    assert isinstance(msg, str) and "\n" not in msg and p.name in msg
    assert capsys.readouterr().out == ""


def test_a_missing_file_ends_with_one_line(tmp_path, capsys):
    p = tmp_path / "nonexistent.dtb"
    capsys.readouterr()
    with pytest.raises(SystemExit) as ei:
        fdt.main(str(p))
    msg = ei.value.code
    assert isinstance(msg, str) and "\n" not in msg and p.name in msg
    assert capsys.readouterr().out == ""


def test_no_argument_shows_usage():
    r = subprocess.run([sys.executable, FDT], capture_output=True, text=True)
    assert r.returncode != 0
    assert r.stdout == ""
    assert "usage" in r.stderr
    assert r.stderr.count("\n") == 1, "one line only"