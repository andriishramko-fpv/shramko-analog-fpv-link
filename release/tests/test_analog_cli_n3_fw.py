# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline checks of the firmware gate in release/v0.7.0/models/n3/analog_cli_n3.py (no goggles).

The N3 reports its firmware as 01.00.09.00 in dji.prop.external_version (dotted, four groups), and the build number
lives in a separate property, ro.build.version.incremental (29024 on the tester's N3, issue #73). The gate must
recognise both spellings of the firmware string (01.00.0900 and 01.00.09.00), and --expect-incremental must compare
against the build-number property, not against the firmware string. A minimal fake adb stands in for the N3: it
answers the getprop / id / ps / existence probes the read-only `status` path makes, enough to reach the gate.

Run: python -X utf8 -m pytest -q release/tests/test_analog_cli_n3_fw.py
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / 'v0.7.0' / 'models' / 'n3'
CLI = PKG / 'analog_cli_n3.py'

# Minimal fake adb for the read-only status path. FAKE_FW is dji.prop.external_version (the firmware string, dotted
# as the N3 spells it); FAKE_INC is ro.build.version.incremental (the build number). Nothing of ours is staged or
# running, so read_state reports not_installed and the payload is never touched.
FAKE_ADB = r'''
import os, sys
a = sys.argv[1:]
if a[:1] == ['devices']:
    print('List of devices attached')
    if not os.environ.get('FAKE_ADB_EMPTY'):
        print('FAKE1\tdevice')
    sys.exit(0)
if a[:1] == ['-s'] and len(a) >= 4 and a[2] == 'shell':
    c = a[3]
    fw = os.environ.get('FAKE_FW', '01.00.09.00')
    inc = os.environ.get('FAKE_INC', '29024')
    if 'getprop ro.build.product' in c:
        print('e3t_zv300'); sys.exit(0)
    if 'getprop ro.product.device' in c:
        print('zv300'); sys.exit(0)
    if 'getprop ro.build.version.incremental' in c:
        print(inc); sys.exit(0)
    if c.strip().endswith('getprop'):
        print('[dji.prop.external_version]: [%s]' % fw)
        print('[ro.build.version.incremental]: [%s]' % inc)
        sys.exit(0)
    if c.strip().endswith(' id'):
        print('uid=0(root) gid=0(root) context=u:r:su:s0'); sys.exit(0)
    if '[ -e ' in c and 'echo __Y__' in c:
        print('__N__'); sys.exit(0)          # nothing staged, no foreign /vendor markers
    sys.exit(0)                              # ps -A and the /proc scan: nothing of ours is live
sys.exit(0)
'''


@pytest.fixture
def adb(tmp_path):
    py = tmp_path / 'fake_adb.py'
    py.write_text(FAKE_ADB, encoding='utf-8')
    cmd = tmp_path / 'adb.cmd'
    cmd.write_text('@"%s" -X utf8 -I "%s" %%*\n' % (sys.executable, py), encoding='ascii')
    return cmd


def _run(args, adb, tmp_path, env_extra=None):
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    r = subprocess.run([sys.executable, '-X', 'utf8', '-I', str(CLI), *args,
                        '--adb', str(adb), '--lock', str(tmp_path / 'lock'),
                        '--out', str(tmp_path / 'run'), '--json'],
                       capture_output=True, text=True, timeout=90, env=env)
    return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])


# --- read_firmware: both spellings of the N3 firmware string ------------------------------------------

def test_read_firmware_accepts_both_spellings(adb, monkeypatch):
    """The N3 spells its firmware 01.00.09.00 (dji.prop.external_version); FIRMWARE_WANT is 01.00.0900. Both must be
    recognised, and the build number (29024) is not a firmware version and must not be picked up."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('acn3_fw', CLI)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setenv('FAKE_FW', '01.00.09.00')
    assert m.read_firmware(str(adb), 'FAKE1') == '01.00.09.00'
    monkeypatch.setenv('FAKE_FW', '01.00.0900')
    assert m.read_firmware(str(adb), 'FAKE1') == '01.00.0900'
    monkeypatch.setenv('FAKE_FW', '29024')
    assert m.read_firmware(str(adb), 'FAKE1') == ''


# --- the firmware gate on the read-only status path ---------------------------------------------------

def test_status_passes_on_the_real_n3_firmware(adb, tmp_path):
    """The tester's N3 (fw 01.00.09.00, issue #73): before the fix read_firmware returned '' for the dotted spelling
    and the run was refused with 'firmware is ?'. The gate must now recognise it and let status through."""
    rc, o = _run(['status'], adb, tmp_path)
    assert rc == 0 and o['code'] == 'done'
    assert o['firmware'] == '01.00.09.00'
    assert o['state'] == 'not_installed'


def test_status_compact_firmware_spelling_still_passes(adb, tmp_path):
    rc, o = _run(['status'], adb, tmp_path, {'FAKE_FW': '01.00.0900'})
    assert rc == 0 and o['code'] == 'done' and o['firmware'] == '01.00.0900'


def test_wrong_firmware_still_refuses(adb, tmp_path):
    """The gate still gates: a firmware that is neither 01.00.0900 nor 01.00.09.00 is refused before any change."""
    rc, o = _run(['status'], adb, tmp_path, {'FAKE_FW': '01.00.1300'})
    assert rc == 3 and o['code'] == 'refused' and o['n3']['reason'] == 'wrong_firmware'
    assert '01.00.1300' in o['text']


# --- --expect-incremental is the build number, a property of its own ----------------------------------

def test_expect_incremental_matching_build_passes(adb, tmp_path):
    """--expect-incremental 29024 is ro.build.version.incremental on the tester's N3 (issue #73). Before the fix
    this was compared against the firmware string, so the correct build number could never match."""
    rc, o = _run(['status', '--expect-incremental', '29024'], adb, tmp_path)
    assert rc == 0 and o['code'] == 'done'


def test_expect_incremental_mismatch_refuses(adb, tmp_path):
    rc, o = _run(['status', '--expect-incremental', '32055'], adb, tmp_path)
    assert rc == 3 and o['code'] == 'wrong_device'
    assert '32055' in o['text'] and '29024' in o['text']


# --- the package's own checksum gate stays consistent after the fix -----------------------------------

def test_package_sums_are_consistent():
    """The module verifies its own SHA256SUMS.txt on every run; a fix that forgot to re-pin itself would be refused
    as tampered. Every listed file must be present with exactly that hash."""
    bad = []
    for line in (PKG / 'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        p = PKG / parts[1].lstrip('*')
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != parts[0].lower():
            bad.append(parts[1])
    assert bad == []