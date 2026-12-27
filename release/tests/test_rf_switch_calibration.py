# SPDX-License-Identifier: AGPL-3.0-or-later
"""The v0.7.0 radio-setup script must stage its calibration from the same image set as the
firmware, with the device's /cali only as the per-file fallback (TWGlass 069c83cd: mixing
/cali from another set made the CP hook loop on USB reads, e0xe0000005).

The staging block runs on the goggles, so these are structural checks of the two shipped
copies (bin/ and source/sdr/ must stay byte-identical) plus a shell syntax check when a
POSIX shell is available. The full behaviour needs a real G3 with a za530_lite set.

Run: python -X utf8 -m pytest -q release/tests/test_rf_switch_calibration.py
"""
import shutil
import subprocess
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.7.0' / 'models' / 'n3'
COPIES = [PKG / 'bin' / 's2_rf_switch.sh', PKG / 'source' / 'sdr' / 's2_rf_switch.sh']


def _text(path):
    return path.read_text(encoding='utf-8')


@pytest.mark.parametrize('script', COPIES)
def test_calibration_comes_from_the_firmware_set_with_a_cali_fallback(script):
    d = _text(script)
    # the three calibration files are selected per file: the set's own copy when it has one,
    # the device's /cali otherwise (the v0.4 za530_pro flow kept rf_nvram.bin in /cali)
    for name, var in (('share_info.bin', 'CAL_INFO'), ('cp_nvram.bin', 'CAL_CP'), ('rf_nvram.bin', 'CAL_RF')):
        assert '%s="/cali/sdr/nvram/%s"' % (var, name) in d, name
        assert '[ -f "$MODEM_SET/%s" ] && %s="$MODEM_SET/%s"' % (name, var, name) in d, name
    # the staging spec feeds the selected paths to the CP/RF partitions; amt.bin stays on /cali
    assert '"modem-sparrow-info:$CAL_INFO"' in d
    assert '"modem-sparrow-cpnvram:$CAL_CP"' in d
    assert '"modem-sparrow-rfnvram:$CAL_RF"' in d
    assert '"modem-sparrow-amt:/cali/sdr/nvram/amt.bin"' in d
    # no stale unconditional /cali references for the three moved files
    for stale in ('"modem-sparrow-info:/cali/sdr/nvram/share_info.bin"',
                  '"modem-sparrow-cpnvram:/cali/sdr/nvram/cp_nvram.bin"',
                  '"modem-sparrow-rfnvram:/cali/sdr/nvram/rf_nvram.bin"'):
        assert stale not in d


def test_the_two_shipped_copies_are_identical():
    assert COPIES[0].read_bytes() == COPIES[1].read_bytes()


def _working_sh():
    """The first POSIX shell on this host that actually runs (a bare `which` can find a
    broken WSL bash.exe that has no distribution installed)."""
    candidates = [shutil.which('sh'), shutil.which('bash'),
                  'C:/Program Files/Git/bin/sh.exe', 'C:/Program Files (x86)/Git/bin/sh.exe']
    for sh in candidates:
        if not sh:
            continue
        try:
            if subprocess.run([sh, '-n', '/dev/null'], capture_output=True, timeout=10).returncode == 0:
                return sh
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


@pytest.mark.parametrize('script', COPIES)
def test_script_still_parses(script):
    sh = _working_sh()
    if sh is None:
        pytest.skip('no working POSIX shell on this host')
    r = subprocess.run([sh, '-n', str(script)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr