# -*- coding: utf-8 -*-
"""Regression tests for tools/recon/goggles_recon.py.

- summarize() hint matching (issue #298): uses short synthetic collected output only.
- adb-level failure handling (issue #327): subprocess.run is replaced with made-up answers.

The tests never start adb and never touch a real device.
"""

import importlib.util
import json
import os
import subprocess

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "goggles_recon", os.path.join(REPO, "tools", "recon", "goggles_recon.py"))
gr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gr)


def test_words_containing_hint_substrings_do_not_count():
    for word in ("unique", "version", "action"):
        report = gr.summarize({"dmesg": f"kernel: {word}"})
        assert report["possible_iq_node_hints"] == [], word
        assert report["dma_mentions"] == [], word
        assert "No I/Q hint strings" in report["note"], word


def test_real_iq_path_is_counted_and_note_names_it():
    report = gr.summarize({"dev_nodes": "crw------- 1 root root 10, 60 /dev/sdr_iq0"})
    assert "iq" in report["possible_iq_node_hints"]
    assert "sdr" in report["possible_iq_node_hints"]
    assert "No I/Q hint strings" not in report["note"]
    assert "sdr" in report["note"]
    assert "iq" in report["note"]
    assert "by hand" in report["note"].lower()


def test_real_ion_path_is_counted_and_note_names_it():
    report = gr.summarize({"dev_nodes": "crw------- 1 root root 10, 61 /dev/ion"})
    assert "ion" in report["dma_mentions"]
    assert "No I/Q hint strings" not in report["note"]
    assert "ion" in report["note"]
    assert "by hand" in report["note"].lower()


def test_iq_and_dma_hints_are_both_named_in_note():
    report = gr.summarize({"dev_nodes": "/dev/sdr_iq0\n/dev/ion"})
    assert report["possible_iq_node_hints"]
    assert report["dma_mentions"]
    assert "No I/Q hint strings" not in report["note"]
    for hint in ("sdr", "iq", "ion"):
        assert hint in report["note"]
    assert "by hand" in report["note"].lower()


def test_no_hints_shows_expected_note():
    report = gr.summarize({"model": "e3t_zv902", "dmesg": "nothing relevant"})
    assert report["possible_iq_node_hints"] == []
    assert report["dma_mentions"] == []
    assert "No I/Q hint strings" in report["note"]


class Res:
    def __init__(self, returncode, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _fake_run(model_res=None, plan=None):
    """A made-up adb. The model query answers with `model_res` (default: a Goggles 3);
    every plan command goes to `plan`, a callable shell-command -> Res."""
    calls = []

    def fake(argv, **kw):
        calls.append(list(argv))
        shell = argv[-1]
        if shell == "getprop ro.product.device":
            if model_res is not None:
                return model_res
            return Res(0, "e3t_zv902\n", "")
        if plan is not None:
            return plan(shell)
        return Res(0, "synthetic output\n", "")

    return fake, calls


def test_device_offline_stops_with_one_line_and_no_report(monkeypatch, tmp_path, capsys):
    # The cable comes loose after the first command: every later answer is only
    # "error: device offline". The old code wrote a report anyway and exited 0.
    offline = Res(1, "", "error: device offline\n")
    fake, calls = _fake_run(plan=lambda shell: offline)
    monkeypatch.setattr(subprocess, "run", fake)
    out = tmp_path / "out"
    rc = gr.main(["--serial", "SYNTHSERIAL01", "--out", str(out)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "device offline" in err
    assert "no recon-report.json was written" in err
    assert "Traceback" not in err
    assert not (out / "recon-report.json").exists()
    assert len(calls) == 2                      # model query + the first plan command


def test_unauthorized_shows_the_real_reason(monkeypatch, tmp_path, capsys):
    # The goggles are not unlocked for this PC: the real reason must be shown, not "[stderr]".
    fake, calls = _fake_run(
        model_res=Res(1, "", "error: device unauthorized\n"))
    monkeypatch.setattr(subprocess, "run", fake)
    out = tmp_path / "out"
    rc = gr.main(["--serial", "SYNTHSERIAL01", "--out", str(out)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "device unauthorized" in err
    assert "device model is" not in err         # the old "[stderr]" placeholder is gone
    assert "Traceback" not in err
    assert not (out / "recon-report.json").exists()
    assert len(calls) == 1


def test_no_answer_in_time_stops_with_one_line(monkeypatch, tmp_path, capsys):
    def slow(shell):
        raise subprocess.TimeoutExpired(["adb"], 60)

    fake, calls = _fake_run(plan=slow)
    monkeypatch.setattr(subprocess, "run", fake)
    out = tmp_path / "out"
    rc = gr.main(["--serial", "SYNTHSERIAL01", "--out", str(out)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "no answer" in err
    assert "no recon-report.json was written" in err
    assert "Traceback" not in err
    assert not (out / "recon-report.json").exists()


def test_adb_that_cannot_start_is_one_line_without_the_folder_path(monkeypatch, tmp_path, capsys):
    fake_adb = os.path.join("C:", "Users", "John Smith", "platform-tools", "adb.exe")

    def missing(argv, **kw):
        raise FileNotFoundError(2, "No such file or directory", argv[0])

    monkeypatch.setattr(subprocess, "run", missing)
    out = tmp_path / "out"
    rc = gr.main(["--serial", "SYNTHSERIAL01", "--adb", fake_adb, "--out", str(out)])
    assert rc == 2
    err = capsys.readouterr().err
    assert os.path.basename(fake_adb) in err    # the file name is enough
    assert os.path.dirname(fake_adb) not in err # never the folder: it holds the person's name
    assert "John Smith" not in err
    assert "Traceback" not in err
    assert not (out / "recon-report.json").exists()


def test_a_command_the_goggles_refuse_does_not_stop_the_run(monkeypatch, tmp_path):
    # "dmesg: klogctl: Permission denied" is normal: the run goes on and the report is written.
    def plan(shell):
        if shell.startswith("dmesg"):
            return Res(1, "", "dmesg: klogctl: Permission denied\n")
        return Res(0, "synthetic output\n", "")

    fake, calls = _fake_run(plan=plan)
    monkeypatch.setattr(subprocess, "run", fake)
    out = tmp_path / "out"
    rc = gr.main(["--serial", "SYNTHSERIAL01", "--out", str(out)])
    assert rc == 0
    rep = json.loads((out / "recon-report.json").read_text(encoding="utf-8"))
    assert rep["model"] == "e3t_zv902"
    assert "klogctl: Permission denied" in (out / "dmesg.txt").read_text(encoding="utf-8")
    assert len(calls) == 1 + len(gr.READ_ONLY_PLAN)


if __name__ == "__main__":
    test_words_containing_hint_substrings_do_not_count()
    test_real_iq_path_is_counted_and_note_names_it()
    test_real_ion_path_is_counted_and_note_names_it()
    test_iq_and_dma_hints_are_both_named_in_note()
    test_no_hints_shows_expected_note()
    print("OK")