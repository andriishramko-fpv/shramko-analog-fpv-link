# SPDX-License-Identifier: GPL-3.0-or-later
"""Antenna weights that null an interferer (demod/dsp/n3_mrc4_pi/n3_mrc4_ls.h through the QUAD_PI_LS path of
s2_quad_pi.h) and the rule of the A55 that starts them again when a loud signal is not video
(demod/dsp/n3_mrc4_pi/n3_lscma_ctrl.h). Ported from OpenN3Display v0.7.1 tests/test_quad_lscma.py; the harness, the
shipped 10 MHz probe and the hook source come from tests/test_quad_pi.py as there. The daemon-capability tests and the
decoder test of the upstream file are dropped until the v0.7.1 daemon and hook land here: they need the LSCMA count of
the daemon (FM flag bits 24 to 26, ODJI_CAP_LSCMA), HOOK_CAP_LSCMA in the hook and the cvbs/n3_iq_dc.h picture rule.

All OFFLINE, on the real headers: synthetic rings, synthetic levels. The host builds trap on signed overflow, bad shifts,
array bounds and division by zero. What this cannot say: cycles, stack and the picture on goggles."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from test_quad_pi import HARNESS, ROOT, SHIPPED, SHIPPED_10, SDR, MRC4_IQ

LS_DIR = ROOT / "demod" / "dsp" / "n3_mrc4_pi"
TRAPS = ("-fsanitize=signed-integer-overflow,shift,bounds,integer-divide-by-zero", "-fsanitize-undefined-trap-on-error")


def _gcc() -> str:
    gcc = shutil.which("gcc") or shutil.which("cc")
    if not gcc:
        pytest.skip("no host C compiler")
    return gcc


def _build(tmp_path: Path, src: str, *flags: str) -> Path:
    c, exe = tmp_path / "t.c", tmp_path / "t.exe"
    c.write_text(src, encoding="utf-8")
    r = subprocess.run([_gcc(), "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Wno-unused-function", "-Wno-attributes", "-Werror",
                        *TRAPS, *flags, "-I", str(LS_DIR), "-I", str(SDR / "quad_pi"), "-I", str(MRC4_IQ), str(c), "-o", str(exe)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return exe


def _run(tmp_path: Path, src: str, *args: str) -> list[dict]:
    r = subprocess.run([str(_build(tmp_path, src)), *args], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, f"trapped (overflow?) or failed: {r.returncode}\n{r.stdout[-2000:]}"
    return [json.loads(line) for line in r.stdout.splitlines()]


def _probe(tmp_path: Path, body: str) -> list[dict]:
    return _run(tmp_path, HARNESS.replace("@SHIPPED@", SHIPPED).replace("@SHIPPED_10@", SHIPPED_10).replace("@BODY@", body))


# ---------------------------------------------------------------- the rule of the A55

CTRL = r"""
#include <stdio.h>
#include <stdlib.h>
#include "n3_lscma_ctrl.h"
/* one stream epoch every 82 ms (PAL). Prints the time of every restart, ms since the start */
static struct n3_lscma_ctrl c;
static unsigned long long now = 5000000ull;
static unsigned long long t0 = 5000000ull;
static void run(int epochs, int dbm, int video, int settled)
{
    while (epochs--) {
        now += 82000ull;
        const unsigned was = c.count;
        const int hit = n3_lscma_step(&c, now, dbm, video, settled);
        if (hit != (c.count != was) || c.count > 7u || (hit && c.count != ((was + 1u) & 7u))) exit(3);
        if (hit) printf("{\"at\":%llu,\"n\":%u}\n", (now - t0) / 1000ull, c.count);
    }
}
int main(int argc, char **argv)
{
    (void)argc; (void)argv;
    n3_lscma_reset(&c);
@BODY@
    return 0;
}
"""


def _ctrl(tmp_path: Path, body: str) -> list[dict]:
    return _run(tmp_path, CTRL.replace("@BODY@", body))


def test_a_loud_steady_signal_without_video_starts_the_weights_again(tmp_path: Path) -> None:
    """The first time after half a second, then each wait twice the last one, 8 s at most: four starts within 8 s."""
    at = [j["at"] for j in _ctrl(tmp_path, "run(500, -34, 0, 1);")]
    gaps = [b - a for a, b in zip([0] + at, at)]
    assert 500 <= gaps[0] <= 700
    for want, got in zip((1000, 2000, 4000, 8000, 8000), gaps[1:]):
        assert want <= got <= want + 100, gaps
    assert [j["n"] for j in _ctrl(tmp_path, "run(1000, -34, 0, 1);")][:9] == [1, 2, 3, 4, 5, 6, 7, 0, 1]


@pytest.mark.parametrize("body", [
    "run(5000, -34, 1, 1);",                                        # a picture
    "run(5000, -66, 0, 1);",                                        # nothing but receiver noise
    "run(5000, -59, 0, 1);",                                        # a weak transmitter that has just been lost
    "run(5000, -34, 0, 0);",                                        # the gain is still on its way, or the input is overloaded
    "for (int i = 0; i < 900; i++) { run(4, -34, 0, 1); run(1, -34, 1, 1); }",      # gaps of 330 ms in the picture
    "for (int i = 0; i < 900; i++) { run(4, -34, 0, 1); run(1, -34, 0, 0); }",      # a gain step every 400 ms
    "for (int i = 0; i < 900; i++) { run(3, -30, 0, 1); run(3, -45, 0, 1); }",      # a level that comes and goes
    "for (int i = 0; i < 900; i++) { run(4, -40, 0, 1); n3_lscma_reset(&c); }"])    # channel changes
def test_it_leaves_these_alone(tmp_path: Path, body: str) -> None:
    assert _ctrl(tmp_path, body) == []


def test_a_picture_that_holds_makes_the_first_wait_short_again(tmp_path: Path) -> None:
    out = _ctrl(tmp_path, "run(60, -34, 0, 1); t0 = now; run(6, -34, 1, 1); run(20, -34, 0, 1); printf(\"{}\\n\");"
                          "run(20, -34, 1, 1); t0 = now; run(20, -34, 0, 1);")
    at = out.index({})
    assert len(out[:at]) == 3                                       # half a second of picture: the wait stays at 4 s
    assert out[at + 1]["at"] < 700


def test_a_reset_keeps_the_count(tmp_path: Path) -> None:
    """The hook compares the count with that of its last job: going back to 0 would be a restart of its own."""
    out = _ctrl(tmp_path, "run(20, -34, 0, 1); n3_lscma_reset(&c); printf(\"{\\\"n\\\":%u}\\n\", c.count); t0 = now; run(8, -34, 0, 1);")
    assert [j["n"] for j in out] == [1, 1, 2] and out[2]["at"] < 700


def test_the_rule_on_random_input(tmp_path: Path) -> None:
    """300,000 epochs with any level, any state and gaps of up to 3 s: never a restart in an epoch with a picture, below the
    level or not settled, and never two within half a second."""
    out = _run(tmp_path, r"""
#include <stdio.h>
#include "n3_lscma_ctrl.h"
static unsigned rs = 1u;
static unsigned R(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs; }
int main(void)
{
    struct n3_lscma_ctrl c = { 0 };
    n3_lscma_reset(&c);
    unsigned long long now = 0ull, last = 0ull;
    int hits = 0, bad = 0, level = -40, video = 0, settled = 1;
    for (int i = 0; i < 300000; i++) {
        now += R() % 50u ? 60000u + R() % 40000u : R() % 3000000u;
        if (R() % 40u == 0u) level = -115 + (int)(R() % 96u);
        if (R() % 25u == 0u) video = !video;
        if (R() % 12u == 0u) settled = R() % 4u != 0u;
        const int dbm = R() % 500u ? level + (int)(R() % 5u) - 2 : (int)R();
        if (R() % 700u == 0u) n3_lscma_reset(&c);
        if (n3_lscma_step(&c, now, dbm, video, settled)) {
            hits++;
            bad += video || !settled || dbm < N3_LSCMA_DBM_MIN || (last && now - last < N3_LSCMA_WAIT_US);
            last = now;
        }
        bad += c.count > 7u || c.wait_us < N3_LSCMA_WAIT_US || c.wait_us > N3_LSCMA_WAIT_MAX_US;
    }
    printf("{\"hits\":%d,\"bad\":%d}\n", hits, bad);
    return 0;
}""")[0]
    assert out["bad"] == 0 and out["hits"] > 500, out


# ---------------------------------------------------------------- the weights

# On top of HARNESS: a second signal on the four chains, FM or noise, in bursts or all the time, and what the output is
# worth: power of the video over that of the interferer and the noise, with the true channels. jobs() goes on where it was.
JAM = r"""
static double jamp[4], jph[4] = { 2.2, 0.4, 5.1, 3.0 };
static int jfm = 1;
static double jon = 1, joff = 0;                    /* ms */
static int jact(double t) { return joff <= 0 || fmod(t * 1000, jon + joff) >= joff; }
static uint32_t count_;                             /* the A55's restart count, QUAD_PI_REQ */
static int jno;
static void jobs(int n, uint32_t mode)
{
    static double phi, pj, f, fj;
    while (n--) {
        int8_t *b = (int8_t *)ring;
        const long at = 2048L * jno;
        for (long k = 0; k < 2048; k++) {
            const double t = (at + k) / 15.36e6;
            if (k % 40 == 0) { f = (k % 976 < 72) ? -2.4e6 : -0.4e6 + 3.4e6 * rnd(); fj = -3e6 + 6e6 * rnd(); }
            phi += PI2 * f / 15.36e6; pj += PI2 * fj / 15.36e6;
            const int on = jact(t);
            const double jr = on ? (jfm ? cos(pj) : gauss() * 0.7) : 0, ji = on ? (jfm ? sin(pj) : gauss() * 0.7) : 0;
            for (int c = 0; c < 4; c++) {
                double hr, hi;
                h_at(c, at + k, &hr, &hi);
                const double gr = jamp[c] * cos(jph[c]), gi = jamp[c] * sin(jph[c]);
                b[8 * k + 2 * c]     = s8(hr * cos(phi) - hi * sin(phi) + gr * jr - gi * ji + dci[c] + sigma * nz[c] * gauss());
                b[8 * k + 2 * c + 1] = s8(hr * sin(phi) + hi * cos(phi) + gr * ji + gi * jr + dcq[c] + sigma * nz[c] * gauss());
            }
        }
        const uint32_t drop = mode & QUAD_PI_DROP;
        if (!jno) (void)quad_pi_probe(ring, 256u, QUAD_PI_COLD | drop);
        const uint32_t ma = quad_pi_probe(ring, 2048u, mode | (jno ? 0u : QUAD_PI_COLD) | QUAD_PI_IQ | QUAD_PI_SLOW | count_);
        double sr = 0, si = 0, qr = 0, qi = 0, nn = 0;
        for (int c = 0; c < 4; c++) {
            double hr, hi;
            const double wr = half(g_pi.w.par + 4, c, 0), wi = half(g_pi.w.par + 4, c, 1);
            const double gr = jamp[c] * cos(jph[c]), gi = jamp[c] * sin(jph[c]);
            h_at(c, at + 1024, &hr, &hi);
            sr += wr * hr - wi * hi; si += wr * hi + wi * hr;
            qr += wr * gr - wi * gi; qi += wr * gi + wi * gr;
            nn += (wr * wr + wi * wi) * 2 * sigma * sigma * nz[c] * nz[c];
        }
        const int on = jact((at + 1024) / 15.36e6);
        printf("{\"db\":%.2f,\"jam\":%d,\"ma\":%u,\"w\":[%d,%d,%d,%d,%d,%d,%d,%d]}\n",
               10 * log10((sr * sr + si * si + 1e-9) / ((on ? qr * qr + qi * qi : 0) + nn + 1e-9)), on, ma,
               half(g_pi.w.par + 4, 0, 0), half(g_pi.w.par + 4, 1, 0), half(g_pi.w.par + 4, 2, 0), half(g_pi.w.par + 4, 3, 0),
               half(g_pi.w.par + 4, 0, 1), half(g_pi.w.par + 4, 1, 1), half(g_pi.w.par + 4, 2, 1), half(g_pi.w.par + 4, 3, 1));
        jno++;
    }
}
"""


def _jam(tmp_path: Path, body: str) -> list[dict]:
    return _probe(tmp_path, JAM + "int main(void) {" + body + " return 0; }")


VIDEO = "for (int c = 0; c < 4; c++) amp[c] = 9; sigma = 0.8;"
LOUD = "for (int c = 0; c < 4; c++) jamp[c] = 45;"             # 14 dB over the video, on all four chains


def _mean(v: list[float]) -> float:
    return sum(v) / len(v)


@pytest.mark.parametrize("fm", [0, 1])
@pytest.mark.parametrize("amp,jam", [(9, 45), (5, 60)])
def test_bursts_are_nulled_from_their_first_job_on(tmp_path: Path, amp: int, jam: int, fm: int) -> None:
    """2.5 ms on, 4 ms off, 14 and 22 dB louder than the video on every chain. The weights of v0.7.0 follow the burst, and
    at 22 dB so do these without the second pass (25 dB under it, instead of 16 over)."""
    loud = f"for (int c = 0; c < 4; c++) {{ amp[c] = {amp}; jamp[c] = {jam}; }}"
    body = f"{VIDEO} jobs(20, 0u); {loud} jfm = {fm}; jon = 2.5; joff = 4; jobs(400, 0u);"
    out = _jam(tmp_path, body)[20:]
    hit = [j["db"] for j in out if j["jam"]]
    first = [b["db"] for a, b in zip(out, out[1:]) if b["jam"] and not a["jam"]]
    assert len(hit) > 120 and _mean(hit) > 13 and sum(x < 6 for x in hit) < 0.05 * len(hit), (_mean(hit), sum(x < 6 for x in hit))
    assert _mean(first) > 11, first
    assert _mean([j["db"] for j in out if not j["jam"]]) > 15
    src = HARNESS.replace("@SHIPPED@", SHIPPED).replace("@SHIPPED_10@", SHIPPED_10).replace("@BODY@", JAM + "int main(void) {" + body + " return 0; }")
    r = subprocess.run([str(_build(tmp_path, src, "-DODJI_QUAD_POWER_WEIGHTS"))], capture_output=True, text=True, timeout=60)
    old = [json.loads(x) for x in r.stdout.splitlines()][20:]
    assert _mean([j["db"] for j in old if j["jam"]]) < 0


def test_a_steady_carrier_that_was_there_first_needs_the_restart(tmp_path: Path) -> None:
    """The weights hold on to it until the A55 counts up; then the video is there within 12 jobs (1.6 ms) and stays."""
    for n in (1, 2, 3, 4):                                      # the count names the chain the search starts from
        out = _jam(tmp_path, f"{VIDEO} {LOUD} count_ = {(n - 1) * 256}u; jobs(100, 0u); count_ = {n % 8 * 256}u; jobs(100, 0u);")
        assert max(j["db"] for j in out[20:100]) < -10
        assert min(j["db"] for j in out[112:]) > 6, (n, [j["db"] for j in out[100:115]])


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_a_restart_on_a_clean_picture_is_over_in_a_few_jobs(tmp_path: Path, n: int) -> None:
    """Counted up by mistake: with nothing else on the channel the weights come back to the video."""
    out = _jam(tmp_path, f"{VIDEO} count_ = {(n - 1) * 256}u; jobs(60, 0u); count_ = {n * 256}u; jobs(60, 0u);")
    assert min(j["db"] for j in out[72:]) > min(j["db"] for j in out[30:60]) - 1.0, [j["db"] for j in out[58:75]]


def test_the_same_count_never_restarts(tmp_path: Path) -> None:
    """Whatever the count is: only a change counts, and a new stream takes it over without a restart."""
    ref = _jam(tmp_path, f"{VIDEO} jobs(40, 0u);")
    for count in (1, 5, 7):
        assert _jam(tmp_path, f"{VIDEO} count_ = {count * 256}u; jobs(40, 0u);") == ref


@pytest.mark.parametrize("keep", [0x4, 0x8, 0x1, 0x2, 0xC])
def test_the_count_goes_with_dual_and_one_antenna_too(tmp_path: Path, keep: int) -> None:
    """The daemon sends it on, unchanged. Chains left out keep the weight 0, and QUAD comes back without a restart."""
    drop = 16 * (15 & ~keep)
    out = _jam(tmp_path, f"{VIDEO} count_ = 0x300u; jobs(20, 0u); jobs(20, {drop}u); jobs(20, 0u);")
    for j in out[20:40]:
        for c in range(4):
            assert bool(j["w"][c] or j["w"][c + 4]) == bool(keep >> c & 1), j
    assert min(j["db"] for j in out[50:]) > 19


@pytest.mark.parametrize("keep", [0x4, 0x2, 0xC])
def test_another_count_with_chains_left_out_gives_them_no_weight(tmp_path: Path, keep: int) -> None:
    """A daemon that starts again during DUAL begins to count at 0. With nothing on the chains in use, weight given to
    another chain would stay there."""
    drop = 16 * (15 & ~keep)
    silent = "".join(f"amp[{c}] = 0;" for c in range(4) if keep >> c & 1)
    out = _jam(tmp_path, f"{VIDEO} count_ = 0x300u; jobs(20, {drop}u); sigma = 0; {silent} count_ = 0u; jobs(20, {drop}u);")
    assert all(not j["w"][c] and not j["w"][c + 4] for j in out for c in range(4) if not keep >> c & 1)


def test_a_stream_that_starts_without_a_signal_finds_it_later(tmp_path: Path) -> None:
    """Zeros give no direction. The weights must not become 0: nothing would ever come out of the combiner again."""
    out = _jam(tmp_path, "for (int c = 0; c < 4; c++) amp[c] = 0; jobs(300, 0u);" + VIDEO + "jobs(40, 0u);")
    assert all(any(j["w"]) for j in out)
    assert min(j["db"] for j in out[312:]) > 18, [j["db"] for j in out[298:320]]


def test_after_a_gap_the_video_is_back_within_two_milliseconds(tmp_path: Path) -> None:
    """Receiver noise alone turns the weights away. The power method had them back in one job."""
    out = _jam(tmp_path, "sigma = 5; jobs(30, 0u); for (int c = 0; c < 4; c++) amp[c] = 0; jobs(60, 0u);"
                         "for (int c = 0; c < 4; c++) amp[c] = 40; jobs(40, 0u);")
    best = _mean([j["db"] for j in out[15:30]])
    assert min(j["db"] for j in out[90 + 15:]) > best - 1.0, [j["db"] for j in out[88:106]]


def test_a_gain_step_under_interference_keeps_the_null(tmp_path: Path) -> None:
    out = _jam(tmp_path, f"{VIDEO} jobs(20, 0u); {LOUD} jobs(100, 0u);"
                         "for (int c = 0; c < 4; c++) { amp[c] /= 2; jamp[c] /= 2; } sigma /= 2; jobs(1, QUAD_PI_COLD); jobs(60, 0u);")
    assert min(j["db"] for j in out[24:]) > 5, [j["db"] for j in out[116:130]]


# ---------------------------------------------------------------- integers

def test_no_ring_content_overflows(tmp_path: Path) -> None:
    """120,000 jobs of rails, zeros, single live or stuck chains, random bytes and loud carriers, with cold seeds, other
    antennas, restarts, both rates and every length: traps on overflow, a bad shift, a bad index or a division by zero.
    The weights stay in the range of the CP's arithmetic, never all become 0, and a chain left out has none."""
    out = _run(tmp_path, r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "s2_dcf.h"
static struct { int32_t dc_q10[8]; uint32_t ma[4]; uint32_t idle[4]; } g_qdc;
#include "s2_quad_pi.h"
static uint32_t rs = 1u, ring[2 * 4096 + 16];
static uint32_t R(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs; }
static int32_t half(const uint32_t *w, int c, int im) { return ((const int16_t *)w)[c + (c & 2) + 2 * im]; }
int main(void)
{
    int bad = 0, restarts = 0;
    uint32_t base = QUAD_PI_IQ, req = 0u, kind[4] = { 0 };
    for (int j = 0; j < 120000; j++) {
        if (R() % 40u == 0u || !j) {
            base = QUAD_PI_IQ | (R() & (QUAD_PI_SLOW | QUAD_PI_X2)) | (R() % 3u ? 0u : R() & QUAD_PI_DROP);
            for (int c = 0; c < 4; c++) kind[c] = R() % 9u;
            if (R() % 4u == 0u) kind[1] = kind[2] = kind[3] = kind[0];
        }
        if (R() % 16u == 0u) kind[R() & 3u] = R() % 9u;
        if (R() % 10u == 0u) { req = (req + 0x100u * (1u + R() % 7u)) & QUAD_PI_REQ; restarts++; }
        const uint32_t n = R() % 6u ? 2048u : 4u * (1u + R() % 512u), slots = base & QUAD_PI_X2 ? 2u * n : n;
        int8_t *b = (int8_t *)ring;
        /* only what the probe reads matters: a pattern of 64 slots, repeated, keeps this quick */
        for (uint32_t k = 0; k < 64u; k++) for (uint32_t c = 0; c < 4u; c++) for (uint32_t h = 0; h < 2u; h++) {
            const uint32_t s = R();
            b[8 * k + 2 * c + h] = (int8_t)(kind[c] == 0u ? 0 : kind[c] == 1u ? 127 : kind[c] == 2u ? -128 : kind[c] == 3u ? (s & 1u ? 127 : -128)
                : kind[c] == 4u ? (int)(s & 0xffu) - 128 : kind[c] == 5u ? -(int)(s & 1u) : kind[c] == 6u ? (k & 4u ? 127 : -128)
                : kind[c] == 7u ? (h ? -128 : 127) : (int)(s % 9u) - 4);
        }
        for (uint32_t k = 64u; k < slots; k++) memcpy(&ring[2 * k], &ring[2 * (k & 63u)], 8u);
        (void)quad_pi_probe(ring, n, base | req | (R() % 20u ? 0u : QUAD_PI_COLD));
        int sum = 0, dcs = 0;
        for (int c = 0; c < 4; c++) {
            const int w = abs(half(g_pi.w.par + 4, c, 0)) + abs(half(g_pi.w.par + 4, c, 1));
            sum += w;
            if ((base & QUAD_PI_DROP) >> 4 >> c & 1u) bad += w != 0 && n >= 108u;
            for (int i = 0; i < 2; i++) if (abs(half(g_pi.w.par, c, i)) > dcs) dcs = abs(half(g_pi.w.par, c, i));
        }
        /* the CP: w x (sample + DC word), summed in 32 bits */
        bad += sum > 1448 || dcs > 256 || g_pi.w.gain < 0 || g_pi.w.gain > N3_PI_GMAX;
        uint32_t any = 0u;
        for (int c = 0; c < 4; c++) any |= g_pi.w.u[c];
        bad += n >= 108u && (base & QUAD_PI_DROP) != QUAD_PI_DROP && !any;
    }
    printf("{\"bad\":%d,\"restarts\":%d}\n", bad, restarts);
    return 0;
}""")[0]
    assert out["bad"] == 0 and out["restarts"] > 10000, out


def test_no_probe_and_no_dc_word_overflows(tmp_path: Path) -> None:
    """300,000 steps on probes and DC words that a ring cannot even give together: rails against a DC word at the other
    end (+-256 codes), changing from step to step. Without the halving of the probes this traps."""
    out = _run(tmp_path, r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "s2_dcf.h"
#define N3_PI_SHARED_ONLY
#include "n3_mrc4_ls.h"
static uint32_t rs = 3u;
static uint32_t R(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs; }
static int32_t end(int32_t lo, int32_t hi) { const uint32_t r = R() % 5u; return r < 2u ? lo : r < 4u ? hi : lo + 16 * (int32_t)(R() % (uint32_t)((hi - lo) / 16 + 1)); }
int main(void)
{
    static n3_mrc4_pi_t st;
    static n3_ls_t ls;
    int bad = 0, big = 0;
    for (int t = 0; t < 300000; t++) {
        uint32_t z[5][N3_PI_PROBES];
        const int still = R() % 3u == 0u;
        for (int c = 0; c < 4; c++) {
            const int32_t di = end(-4096, 4096), dq = end(-4096, 4096);
            if (t % 7 == 0 || !t) st.dc[c] = (uint32_t)(uint16_t)di | (uint32_t)(uint16_t)dq << 16;
            for (uint32_t k = 0; k < N3_PI_PROBES; k++)
                z[c][k] = still && k ? z[c][0] : (uint32_t)(uint16_t)end(-2048, 2032) | (uint32_t)(uint16_t)end(-2048, 2032) << 16;
        }
        if (R() % 50u == 0u) st.nb = 0;
        n3_mrc4_ls_update(&st, &ls, z, (R() % 20u ? 0u : N3_LS_COLD) | (R() % 9u ? ls.req : R() & N3_LS_REQ));
        int l1 = 0;
        for (int c = 0; c < 4; c++) { l1 += n3_pi_abs((int16_t)st.u[c]) + n3_pi_abs((int32_t)st.u[c] >> 16); big += ls.c[c][c][0] > 800000000; }
        bad += l1 > 256 || l1 == 0 || st.gain < 0 || st.gain > N3_PI_GMAX;
    }
    printf("{\"bad\":%d,\"big\":%d}\n", bad, big);
    return 0;
}""")[0]
    assert out["bad"] == 0 and out["big"] > 100, out            # and the top of the range was reached


def test_the_solver_on_any_covariance_the_probes_can_give(tmp_path: Path) -> None:
    """200,000 covariances: the sum over two sets of 24 probes at the largest size there is (3072 = rail less the furthest DC
    word), of rank 1 to 4, down to 0. Every division, shift and 32-bit store is trapped. The result is held against the
    same system solved in floating point; and it only comes out as 0 where that has no direction either."""
    out = _run(tmp_path, r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "s2_dcf.h"
#define N3_PI_SHARED_ONLY
#include "n3_mrc4_ls.h"
static uint32_t rs = 7u;
static uint32_t R(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs; }
static double U(void) { return (R() >> 8) / 16777216.0; }
int main(void)
{
    double worst = 1.0, sum = 0.0;
    int n = 0, over = 0;
    for (int t = 0; t < 200000; t++) {
        n3_ls_t ls;
        n3_ls_vec_t b;
        memset(&ls, 0, sizeof ls);
        const int rank = 1 + (int)(R() % 4u), rails = R() % 3u == 0u;
        const double size = R() % 3u ? 3072.0 : pow(3072.0, U());
        double mix[4][4][2];
        for (int c = 0; c < 4; c++) for (int r = 0; r < 4; r++) for (int h = 0; h < 2; h++) mix[c][r][h] = r < rank ? 2 * U() - 1 : 0;
        for (int set = 0; set < 2; set++) {
            uint32_t z[4][N3_PI_PROBES];
            for (int k = 0; k < (int)N3_PI_PROBES; k++) {
                double s[4][2];
                for (int r = 0; r < 4; r++) for (int h = 0; h < 2; h++) s[r][h] = 2 * U() - 1;
                for (int c = 0; c < 4; c++) {
                    double v[2] = { 0, 0 };
                    for (int r = 0; r < rank; r++) { v[0] += mix[c][r][0] * s[r][0] - mix[c][r][1] * s[r][1]; v[1] += mix[c][r][0] * s[r][1] + mix[c][r][1] * s[r][0]; }
                    for (int h = 0; h < 2; h++) v[h] = rails ? (v[h] < 0 ? -size : size) : fmax(-size, fmin(size, v[h] * size));
                    z[c][k] = (uint32_t)(uint16_t)(int16_t)v[0] | (uint32_t)(uint16_t)(int16_t)v[1] << 16;
                }
            }
            for (int a = 0; a < 4; a++) for (int c = 0; c < 4; c++) n3_ls_dot(ls.c[a][c], z[a], z[c], N3_PI_PROBES);
        }
        int32_t p[4][2];
        for (int c = 0; c < 4; c++) for (int h = 0; h < 2; h++) p[c][h] = (int32_t)((2 * U() - 1) * (R() % 5u ? 2.2e8 : 900.0));
        n3_ls_pack(&b, p[0], 2u);
        uint32_t u[4] = { 1u, 2u, 3u, 4u };
        n3_ls_solve(u, &ls, &b);
        int l1 = 0;
        double wr[4], wi[4], xr[4], xi[4], ar[4][5], ai[4][5];
        for (int c = 0; c < 4; c++) { const int r = (int16_t)u[c], i = (int32_t)u[c] >> 16; l1 += abs(r) + abs(i); wr[c] = r; wi[c] = i; }
        over += l1 > 256;
        /* the same in floating point, with the loads as the header gives them; re and im by hand, the UCRT complex.h has no C11 complex */
        double load = b.sig + 128.0, lo = 0, mx = 0;
        for (int c = 0; c < 4; c++) mx = fmax(mx, ls.c[c][c][0]);
        for (int pass = 0; pass < 2; pass++) {
            load += mx / 8192 + lo / 2; lo = 1e300;
            for (int r = 0; r < 4; r++) { for (int c = 0; c < 4; c++) { ar[r][c] = ls.c[r][c][0] + (r == c ? load : 0); ai[r][c] = ls.c[r][c][1]; }
                ar[r][4] = (int16_t)b.v[r]; ai[r][4] = (int32_t)b.v[r] >> 16; }
            for (int j = 0; j < 4; j++) { lo = fmin(lo, ar[j][j]);
                for (int r = j + 1; r < 4; r++) { const double den = ar[j][j] * ar[j][j] + ai[j][j] * ai[j][j];
                    const double mr = (ar[r][j] * ar[j][j] + ai[r][j] * ai[j][j]) / den, mi = (ai[r][j] * ar[j][j] - ar[r][j] * ai[j][j]) / den;
                    for (int c = j; c < 5; c++) { ar[r][c] -= mr * ar[j][c] - mi * ai[j][c]; ai[r][c] -= mr * ai[j][c] + mi * ar[j][c]; } } }
        }
        for (int j = 3; j >= 0; j--) { xr[j] = ar[j][4]; xi[j] = ai[j][4];
            for (int c = j + 1; c < 4; c++) { xr[j] -= ar[j][c] * xr[c] - ai[j][c] * xi[c]; xi[j] -= ar[j][c] * xi[c] + ai[j][c] * xr[c]; }
            const double den = ar[j][j] * ar[j][j] + ai[j][j] * ai[j][j];
            const double nx = (xr[j] * ar[j][j] + xi[j] * ai[j][j]) / den, ny = (xi[j] * ar[j][j] - xr[j] * ai[j][j]) / den;
            xr[j] = nx; xi[j] = ny; }
        double dr = 0, di = 0, ww = 0, xx = 0;
        for (int c = 0; c < 4; c++) { dr += wr[c] * xr[c] + wi[c] * xi[c]; di += wr[c] * xi[c] - wi[c] * xr[c];
            ww += wr[c] * wr[c] + wi[c] * wi[c]; xx += xr[c] * xr[c] + xi[c] * xi[c]; }
        const double cs = (dr * dr + di * di) / (ww * xx + 1e-300);
        if (cs < worst) worst = cs;
        sum += cs; n++;
    }
    printf("{\"worst\":%.4f,\"mean\":%.5f,\"over\":%d,\"n\":%d}\n", worst, sum / n, over, n);
    return 0;
}""")[0]
    assert out["n"] == 200000 and out["over"] == 0
    assert out["mean"] > 0.998 and out["worst"] > 0.95, out        # 0.9988 and 0.966


# The upstream file also ties the daemon (s2_sdr_daemon_n3.c) and the hook to the rule: the LSCMA count in FM flag bits
# 24 to 26, ODJI_CAP_LSCMA in s2_cp_offload.h, HOOK_CAP_LSCMA in s2_ap_hook.c, and the decoder test behind
# N3_LSCMA_ON_TIME (cvbs + n3_iq_dc.h). Those land with the v0.7.1 daemon and hook port; until then the rule is tested
# through n3_lscma_ctrl.h alone and the weights through the QUAD_PI_LS path above.
