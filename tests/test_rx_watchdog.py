"""Host-side tests for the N3 analog receiver watchdog (s2_rx_watchdog.sh).

The watchdog is a POSIX sh script that runs on the goggles, but its whole restart loop is
shell-portable, so these tests drive it under a host POSIX shell (Git bash on Windows, /bin/sh
elsewhere) against a fake receiver in a temp dir. ODJI_DIR / RX_TICK_S / RX_START_S / RX_GOOD_S
are the watchdog's own test seams: they let the loop run fast and in a sandbox.
"""
import os
import shutil
import subprocess
import sys
import time

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCHDOG = os.path.join(
    REPO, "release", "v0.7.0", "models", "n3", "source", "sdr", "s2_rx_watchdog.sh"
)


def _find_shell():
    """A POSIX shell to run the watchdog with. On Windows only a real Git bash is accepted —
    the bare `bash` on PATH there is a broken WSL stub."""
    if os.name == "nt":
        for cand in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
            r"C:\Program Files (x86)\Git\bin\bash.exe",
        ):
            if os.path.exists(cand):
                return cand
        return None
    return shutil.which("bash") or shutil.which("sh")


def _write(path, text):
    with open(path, "w", newline="\n", encoding="utf-8") as fh:
        fh.write(text)


def _fast_env(tmp_path, **extra):
    env = dict(os.environ)
    env["ODJI_DIR"] = str(tmp_path).replace("\\", "/")
    env["RX_TICK_S"] = "0.05"
    env["RX_START_S"] = "0.1"
    env.update(extra)
    return env


def test_watchdog_script_present():
    """Static guard: the watchdog exists and keeps the pieces the loop depends on."""
    assert os.path.exists(WATCHDOG), WATCHDOG
    body = open(WATCHDOG, encoding="utf-8").read()
    assert "RX_TRIES_MAX=3" in body
    assert "trap 'wd_cleanup;" in body
    assert "TERM INT HUP" in body
    assert "resume_analog()" in body
    assert 'kill -0 "$RX_PID"' in body
    assert "set-mode analog" in body


@pytest.mark.skipif(_find_shell() is None, reason="no host POSIX shell (Git bash) available")
def test_watchdog_restarts_then_gives_up_and_resends_set_mode(tmp_path):
    """Analog session live, receiver keeps crashing: three restarts with backoff, each re-sending
    the last set-mode, then the watchdog logs the exit reason and gives up (rc=1)."""
    shell = _find_shell()
    _write(tmp_path / "s2_sdr_daemon", "#!/bin/sh\nexit 42\n")
    os.chmod(tmp_path / "s2_sdr_daemon", 0o755)
    _write(tmp_path / "analog-on", "")
    _write(tmp_path / "analog.cmd", "set-mode analog band E ch 5 freq 5806\n")

    r = subprocess.run(
        [shell, WATCHDOG], env=_fast_env(tmp_path), capture_output=True, text=True, timeout=90
    )
    out = r.stdout
    assert r.returncode == 1
    assert "watchdog started" in out
    # three restarts, each announced with its try number and the receiver's exit reason
    assert "try 1 of 3" in out
    assert "try 2 of 3" in out
    assert "try 3 of 3" in out
    assert out.count("rc=42") == 4  # initial death + three restart deaths
    assert "stopped after 3 restarts" in out
    # the original line plus one re-send per restart
    cmd = (tmp_path / "analog.cmd").read_text(encoding="utf-8")
    assert cmd.count("set-mode analog band E ch 5 freq 5806") == 4
    # the watchdog removes its pid file on the way out
    assert not (tmp_path / "s2_rx_watchdog.pid").exists()


@pytest.mark.skipif(_find_shell() is None, reason="no host POSIX shell (Git bash) available")
def test_watchdog_digital_standby_does_not_resend(tmp_path):
    """No analog-on flag: the receiver still restarts, but a DIGITAL standby is never pushed into
    analog — analog.cmd is left untouched."""
    shell = _find_shell()
    _write(tmp_path / "s2_sdr_daemon", "#!/bin/sh\nexit 42\n")
    os.chmod(tmp_path / "s2_sdr_daemon", 0o755)
    _write(tmp_path / "analog.cmd", "set-mode analog band E ch 5 freq 5806\n")
    # deliberately no analog-on

    r = subprocess.run(
        [shell, WATCHDOG], env=_fast_env(tmp_path), capture_output=True, text=True, timeout=90
    )
    assert "stopped after 3 restarts" in r.stdout
    cmd = (tmp_path / "analog.cmd").read_text(encoding="utf-8")
    assert cmd.count("set-mode analog band E ch 5 freq 5806") == 1  # original only, no re-send


@pytest.mark.skipif(_find_shell() is None, reason="no host POSIX shell (Git bash) available")
def test_watchdog_health_reset_clears_try_counter(tmp_path):
    """First receiver crashes; the restarted one stays up with a rising frames= count. After
    RX_GOOD_S of steady picture the try counter resets, so a later crash would not count against
    the old restarts."""
    shell = _find_shell()
    # Stateful fake receiver: the very first start crashes, every start after it stays alive and
    # reports a rising frames= count. It stops on a .stop sentinel — on Windows terminate() is a
    # hard TerminateProcess (the watchdog's TERM trap never runs), so without the sentinel the
    # still-alive receiver would be orphaned and outlive the test.
    _write(
        tmp_path / "s2_sdr_daemon",
        "#!/bin/sh\n"
        'MARKER="$ODJI_DIR/.crashed_once"\n'
        'STATUS="$ODJI_DIR/analog.status"\n'
        'STOP="$ODJI_DIR/.stop"\n'
        'if [ ! -f "$MARKER" ]; then touch "$MARKER"; exit 42; fi\n'
        "i=0\n"
        'while [ ! -f "$STOP" ]; do i=$((i+1)); echo "frames=$i" > "$STATUS"; sleep 0.2; done\n',
    )
    os.chmod(tmp_path / "s2_sdr_daemon", 0o755)
    _write(tmp_path / "analog-on", "")
    _write(tmp_path / "analog.cmd", "set-mode analog band E ch 5 freq 5806\n")

    env = _fast_env(tmp_path, RX_TICK_S="0.2", RX_GOOD_S="2")
    p = subprocess.Popen(
        [shell, WATCHDOG], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    seen_fine = False
    try:
        deadline = time.time() + 40
        assert p.stdout is not None
        for line in p.stdout:
            if "receiver fine for 2 s after its restart" in line:
                seen_fine = True
                break
            if time.time() > deadline:
                break
    finally:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()
        # let the still-alive fake receiver wind down so nothing is orphaned
        _write(tmp_path / ".stop", "")
        time.sleep(0.5)
    assert seen_fine, "the try counter was never reset by steady picture"