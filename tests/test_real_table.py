"""real_table.py must show only the file name, read PowerShell's UTF-16, and fail cleanly (issue #330)."""
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "demod", "synth", "real_table.py")


def _run(*files):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-I", TOOL, *map(str, files)],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def _stats(file_field):
    """One lane of iq_stats.py --json output, with a made-up person's name in the path."""
    return {"file": file_field, "layout": "single", "fs": 15360000, "samples": 100,
            "lanes": [{"rms_z": -3.2, "peak": 100, "rail_pm": 0.5, "rho_raw": 0.9, "irr_db": -1.0,
                       "phase_imb_deg": 1.0, "clicks_pm": 0.1, "decoder_lines": 10, "tip": 0.3,
                       "blank": 0.01, "sync_h": 0.3, "white_lp": 0.9, "white_lp_ire": 100,
                       "porch_noise": 0.02}]}


def _write(tmp_path, name, stats, encoding="utf-8"):
    f = tmp_path / name
    f.write_bytes(json.dumps(stats).encode(encoding))
    return f


def test_table_keeps_the_numbers(tmp_path):
    f = _write(tmp_path, "good.json", _stats("/home/jane.doe/rec/a.iq"))
    r = _run(f)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[2] == ("| a.iq | 15.36 | 0 | -3 | 100 | 0.5 | 0.900 | -1.0 | 1.0 | "
                                        "0.1 | 10 | 0.300 | 0.010 | 0.300 | 0.900 | 100 | 0.020 |")


def test_windows_path_shows_only_the_file_name(tmp_path):
    f = _write(tmp_path, "win.json", _stats("C:\\Users\\John Smith\\rec\\a.iq"))
    r = _run(f)
    assert r.returncode == 0, r.stderr
    assert "a.iq" in r.stdout
    assert "John Smith" not in r.stdout
    assert "C:" not in r.stdout


def test_utf16_file_from_powershell_is_read(tmp_path):
    f = _write(tmp_path, "u16.json", _stats("/home/jane.doe/rec/a.iq"), encoding="utf-16")
    r = _run(f)
    assert r.returncode == 0, r.stderr
    assert "| a.iq | 15.36 | 0 |" in r.stdout


def test_missing_file_is_one_line_and_no_table(tmp_path):
    r = _run(tmp_path / "nope.json")
    assert r.returncode != 0
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1


def test_file_that_is_not_from_iq_stats_is_one_line_and_no_table(tmp_path):
    f = tmp_path / "other.json"
    f.write_text('{"foo": 1}', encoding="utf-8")
    r = _run(f)
    assert r.returncode != 0
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1


def test_no_files_shows_usage(tmp_path):
    r = _run()
    assert r.returncode != 0
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1
    assert "usage" in r.stderr.lower()


def test_a_bad_file_never_leaves_a_half_table(tmp_path):
    good = _write(tmp_path, "good.json", _stats("/home/jane.doe/rec/a.iq"))
    bad = tmp_path / "bad.json"
    bad.write_text('{"foo": 1}', encoding="utf-8")
    r = _run(good, bad)
    assert r.returncode != 0
    assert r.stdout == ""
    assert len(r.stderr.splitlines()) == 1