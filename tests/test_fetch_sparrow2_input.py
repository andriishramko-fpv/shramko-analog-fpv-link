# -*- coding: utf-8 -*-
"""Tests for the input checks of tools/fetch_sparrow2/fetch_sparrow2.py (issue #356): a --targets entry that is
not one plain file name, a device command that smuggles a shell metacharacter, a silent or failing getprop and a
file that could not be copied are each handled with one clear line and no bad side effect. run_adb is replaced by
a small stand-in, so nothing is started and no goggles are needed. tests/test_fetch_sparrow2_guard.py must still
pass (the read-only first-token check is unchanged; the new metacharacter check is added on top of it).

Run: python -X utf8 -I -m pytest -q tests/test_fetch_sparrow2_input.py   (or, without pytest:
python -X utf8 -I tests/test_fetch_sparrow2_input.py)
"""
import contextlib
import hashlib
import importlib.util
import io
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "fetch_sparrow2", os.path.join(REPO, "tools", "fetch_sparrow2", "fetch_sparrow2.py")
)
fs2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs2)

try:
    import pytest  # noqa: F401  (kept for parity with the other tests)
except ImportError:
    pytest = None


class FakeCompleted:
    """A tiny stand-in for subprocess.CompletedProcess."""

    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _run(argv, device):
    """Run fs2.main with the given argv and a stand-in device (device(adb, serial, argv_tail) -> FakeCompleted);
    return (exit_code, stderr, calls). exit_code is 0/1 when main returned, otherwise the SystemExit code.
    Nothing is started: run_adb is replaced, so no adb and no goggles are touched."""
    calls = []

    def stand_in(adb, serial, argv_tail, timeout=180):
        calls.append(list(argv_tail))
        return device(adb, serial, argv_tail)

    old_argv, old_run = sys.argv, fs2.run_adb
    fs2.run_adb = stand_in
    err = io.StringIO()
    try:
        sys.argv = ["fetch_sparrow2.py", *argv]
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            try:
                rc = fs2.main()
            except SystemExit as e:
                return e.code, err.getvalue(), calls
            return rc, err.getvalue(), calls
    finally:
        sys.argv, fs2.run_adb = old_argv, old_run


def _nothing(adb, serial, tail):
    return FakeCompleted(0, "", "")


def test_targets_reject_a_path_outside_out():
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o")
        code, err, calls = _run(["--serial", "S", "--out", out, "--targets", "../../../x.bin"], _nothing)
        assert code == 2, (code, err)
        assert "--targets" in err and "Traceback" not in err, err
        assert calls == []                      # stopped before the first device call


def test_targets_reject_a_smuggled_second_command():
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o")
        code, err, calls = _run(["--serial", "S", "--out", out, "--targets", "cp.img;id"], _nothing)
        assert code == 2, (code, err)
        assert "--targets" in err, err
        assert calls == []


def test_targets_reject_an_empty_entry_that_asks_for_the_folder():
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o")
        code, err, calls = _run(["--serial", "S", "--out", out, "--targets", "cp.img,"], _nothing)
        assert code == 2, (code, err)
        assert "--targets" in err, err
        assert calls == []


def test_guard_rejects_shell_metacharacters():
    for bad in ("sha256sum cp.img;id", "sha256sum cp.img && ls", "cat a | wc", "cat a > out",
                "cat a < in", "cat $(id)", "cat `id`", "cat a\nls"):
        try:
            fs2._guard(bad)
        except SystemExit:
            continue
        raise AssertionError(f"guard accepted a metacharacter command: {bad!r}")
    # the 2>/dev/null the tool adds itself stays allowed
    fs2._guard(fs2.hash_cmd(fs2.DEFAULT_TARGETS))


def test_getprop_failing_or_silent_is_one_clear_line():
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o")
        # (a) getprop errors (device not connected): the old code showed the model as '[stderr]'
        code, err, calls = _run(["--serial", "S", "--out", out, "--targets", "cp.img"],
                                lambda a, s, t: FakeCompleted(1, "", "error: device not found"))
        assert isinstance(code, str) and "did not answer" in code and "[stderr]" not in code, (code, err)
        assert not any(t[0] == "pull" for t in calls)
        # (b) getprop answers nothing at all: the old code raised IndexError on an empty list
        code, err, calls = _run(["--serial", "S", "--out", out, "--targets", "cp.img"], _nothing)
        assert isinstance(code, str) and "did not answer" in code, (code, err)


def test_a_file_that_was_not_copied_gets_no_line_in_sha256sums():
    data = b"cp-img-data"
    data_sha = hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o")

        def device(adb, serial, tail):
            joined = " ".join(tail)
            if tail[0] == "shell" and "getprop" in joined:
                return FakeCompleted(0, "e3t_zv902\n", "")
            if tail[0] == "shell" and "sha256sum" in joined:
                return FakeCompleted(0, data_sha + "  /vendor/modem_firmware/sparrow2/cp.img\n"
                                      + "b" * 64 + "  /vendor/modem_firmware/sparrow2/miss.img\n", "")
            if tail[0] == "pull":
                if os.path.basename(tail[-1]) == "cp.img":
                    with open(tail[-1], "wb") as fh:
                        fh.write(data)
                    return FakeCompleted(0, "", "")
                return FakeCompleted(1, "", "not found")
            return FakeCompleted(1, "", "unexpected: " + joined)

        code, err, calls = _run(["--serial", "S", "--out", out, "--targets", "cp.img,miss.img"], device)
        sums_path = os.path.join(out, "sha256sums.txt")
        assert os.path.isfile(sums_path)
        lines = [l for l in open(sums_path, encoding="utf-8").read().splitlines() if l.strip()]
        assert any(l.split()[-1] == "cp.img" for l in lines), lines
        assert not any("miss.img" in l for l in lines), lines       # the uncopied file has no line
        assert all(len(l.split()) == 2 and len(l.split()[0]) == 64 for l in lines), lines   # no blank checksum


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v)):
        try:
            fn()
            print("PASS", name)
        except Exception as e:                        # noqa: BLE001
            failed += 1
            print("FAIL", name, type(e).__name__, e)
    sys.exit(1 if failed else 0)