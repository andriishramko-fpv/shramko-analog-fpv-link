/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Host unit test for n3_mrc4_pi.h (no goggles): the packing helpers, the cold start, convergence of the
 * power method onto the one live chain, the noise-aware f_c weighting, dropped chains, the silent ring and
 * the peak-hold scale. Synthetic probes only, integer-only generation (no libm), so the digest below is
 * the same on any conforming compiler. */
#include <stdio.h>
#include <stdint.h>
#include "n3_mrc4_pi.h"

static int g_fail = 0;
#define CHECK(cond, ...) \
    do { if (!(cond)) { printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); g_fail++; } } while (0)

/* Rotating carrier per chain, integer-only: radius amp[c] at 16x the ring's int8, one step of ~0.3 rad
 * per probe ((7826, 2421) ~ 2^13 x (cos 0.3, sin 0.3)). amp[c] = 0 leaves the chain silent. Each job
 * starts (job % 8) steps further round, so the tracker sees varying input across jobs. */
static void fill_carrier(uint32_t z[4][N3_PI_PROBES], const int32_t amp[4], uint32_t job)
{
    for (uint32_t c = 0u; c < 4u; c++) {
        int32_t i = amp[c], q = 0;
        for (uint32_t k = 0u; k < (job % 8u); k++) {
            const int32_t ni = (i * 7826 - q * 2421) >> 13;
            const int32_t nq = (i * 2421 + q * 7826) >> 13;
            i = ni; q = nq;
        }
        for (uint32_t k = 0u; k < N3_PI_PROBES; k++) {
            z[c][k] = (uint32_t)(uint16_t)(int16_t)i | ((uint32_t)(uint16_t)(int16_t)q << 16);
            const int32_t ni = (i * 7826 - q * 2421) >> 13;
            const int32_t nq = (i * 2421 + q * 7826) >> 13;
            i = ni; q = nq;
        }
    }
}

static uint32_t digest(const n3_mrc4_pi_t *st)
{
    uint32_t h = 2166136261u;
    const uint8_t *b = (const uint8_t *)st;
    for (size_t i = 0; i < sizeof(*st); i++) { h ^= b[i]; h *= 16777619u; }
    return h;
}

int main(void)
{
    /* 1. n3_pi_put: {Wr01, Wi01, Wr23, Wi23}, v x gain in Q8. gain = 256 is x1.0, so the words are v. */
    {
        uint32_t par[8] = {0};
        const uint32_t v[4] = { 100u | (200u << 16), 0u, 0u | (300u << 16), 0u };
        n3_pi_put(par, v, 256);
        CHECK(par[0] == 100u && par[1] == 200u && par[2] == 0u && par[3] == 300u,
              "n3_pi_put x1.0: par = {%u, %u, %u, %u}, expected {100, 200, 0, 300}",
              par[0], par[1], par[2], par[3]);
        n3_pi_put(par, v, 128);   /* x0.5: 50, 100, 0, 150 */
        CHECK(par[0] == 50u && par[1] == 100u && par[2] == 0u && par[3] == 150u,
              "n3_pi_put x0.5: par = {%u, %u, %u, %u}, expected {50, 100, 0, 150}",
              par[0], par[1], par[2], par[3]);
    }

    /* 2. n3_mrc4_dc30: k[0] = 2 (dI0 Wr0 - dQ0 Wi0), k[1] = 2 (dI0 Wi0 + dQ0 Wr0) for the one live pair. */
    {
        volatile uint32_t k[2];
        const uint32_t p[8] = { 1u, 2u, 0u, 0u, 3u, 4u, 0u, 0u };   /* dI0=1, dQ0=2, Wr0=3, Wi0=4 */
        n3_mrc4_dc30((uint32_t *)k, p);
        CHECK(k[0] == (uint32_t)(int32_t)-10 && k[1] == 20u,
              "n3_mrc4_dc30: k = {%u, %u}, expected {-10, 20}", k[0], k[1]);
    }

    /* 3. Cold start + convergence: one live chain (radius 100 codes), the rest silent, equal noise.
     * After the first job the silent chains hold weight exactly 0 and the live one at least half of 256. */
    n3_mrc4_pi_t st = {0};
    uint32_t z[4][N3_PI_PROBES];
    {
        const int32_t amp[4] = { 1600, 0, 0, 0 };
        const int32_t noise[4] = { 256, 256, 256, 256 };
        for (uint32_t job = 0u; job < 50u; job++) {
            fill_carrier(z, amp, job);
            n3_mrc4_pi_update(&st, z, noise);
        }
        const int32_t ur = (int16_t)st.u[0], ui = (int16_t)(st.u[0] >> 16);
        CHECK(st.u[1] == 0u && st.u[2] == 0u && st.u[3] == 0u,
              "silent chains must hold weight 0, got u = {%u, %u, %u, %u}",
              st.u[0], st.u[1], st.u[2], st.u[3]);
        CHECK(n3_pi_abs(ur) >= 128 || n3_pi_abs(ui) >= 128,
              "live chain weight too small: u0 = {%d, %d}, expected at least 128 in one half", ur, ui);
        CHECK(st.nb > 0, "nb must grow with a live signal, got %d", st.nb);
        CHECK(digest(&st) == 0xda4aa2d2u, "digest changed: %08x, expected da4aa2d2", digest(&st));
        printf("scenario 3 (cold + convergence): u0 = {%d, %d}, nb = %d, gain = %d, peak = %d, digest %08x\n",
               ur, ui, st.nb, st.gain, st.peak, digest(&st));
    }

    /* 4. The peak-hold scale: after a steady scene the output peak sits inside [N3_PI_LOW, N3_PI_HIGH]. */
    {
        const int32_t out = (st.peak * st.gain) >> 11;
        CHECK(st.gain > 0 && st.gain <= N3_PI_GMAX, "gain out of bounds: %d", st.gain);
        CHECK(st.peak > 0, "peak must be positive after a live job, got %d", st.peak);
        CHECK(out >= (int32_t)N3_PI_LOW && out <= (int32_t)N3_PI_HIGH,
              "output peak %d outside [%u, %u] with gain %d, peak %d",
              out, N3_PI_LOW, N3_PI_HIGH, st.gain, st.peak);
    }

    /* 5. Noise-aware f_c: the same carrier on chains 0 and 1, chain 1 64x noisier (16384 vs 256).
     * f_c is 128 vs 5, so chain 0 must hold at least 4x the weight of chain 1. */
    {
        n3_mrc4_pi_t s5 = {0};
        const int32_t amp[4] = { 1600, 1600, 0, 0 };
        const int32_t noise[4] = { 256, 16384, 256, 256 };
        for (uint32_t job = 0u; job < 50u; job++) {
            fill_carrier(z, amp, job);
            n3_mrc4_pi_update(&s5, z, noise);
        }
        const int32_t r0 = (int16_t)s5.u[0], i0 = (int16_t)(s5.u[0] >> 16);
        const int32_t r1 = (int16_t)s5.u[1], i1 = (int16_t)(s5.u[1] >> 16);
        const int32_t m0 = n3_pi_abs(r0) > n3_pi_abs(i0) ? n3_pi_abs(r0) : n3_pi_abs(i0);
        const int32_t m1 = n3_pi_abs(r1) > n3_pi_abs(i1) ? n3_pi_abs(r1) : n3_pi_abs(i1);
        CHECK(m1 > 0, "chain 1 must keep some weight, got 0");
        CHECK(m0 >= 4 * m1, "noise-aware weighting failed: |u0| = %d, |u1| = %d, expected >= 4x", m0, m1);
        printf("scenario 5 (noise-aware f_c): |u0| = %d, |u1| = %d\n", m0, m1);
    }

    /* 6. Dropped chain (QUAD_PI_DROP / ODJI_CAP_CHAIN_DROP): probes 0 and noise N3_PI_OUT give weight
     * exactly 0, and the live chain still converges. */
    {
        n3_mrc4_pi_t s6 = {0};
        const int32_t amp[4] = { 1600, 0, 0, 0 };
        int32_t noise[4] = { 256, 256, (int32_t)N3_PI_OUT, 256 };
        for (uint32_t job = 0u; job < 50u; job++) {
            fill_carrier(z, amp, job);
            z[2][0] = 0u;   /* quad_pi_probe() zeroes the probes of a dropped chain */
            for (uint32_t k = 1u; k < N3_PI_PROBES; k++) z[2][k] = 0u;
            n3_mrc4_pi_update(&s6, z, noise);
        }
        CHECK(s6.u[2] == 0u, "dropped chain must hold weight exactly 0, got %u", s6.u[2]);
        const int32_t ur = (int16_t)s6.u[0], ui = (int16_t)(s6.u[0] >> 16);
        CHECK(n3_pi_abs(ur) >= 128 || n3_pi_abs(ui) >= 128,
              "live chain weight too small with a dropped chain: u0 = {%d, %d}", ur, ui);
    }

    /* 7. Silent ring: nothing received, the weights stay at the cold equal 64 and the gain goes to GMAX. */
    {
        n3_mrc4_pi_t s7 = {0};
        const int32_t amp[4] = { 0, 0, 0, 0 };
        const int32_t noise[4] = { 256, 256, 256, 256 };
        fill_carrier(z, amp, 0);
        n3_mrc4_pi_update(&s7, z, noise);
        CHECK(s7.u[0] == 64u && s7.u[1] == 64u && s7.u[2] == 64u && s7.u[3] == 64u,
              "silent ring: weights must stay at the cold 64, got {%u, %u, %u, %u}",
              s7.u[0], s7.u[1], s7.u[2], s7.u[3]);
        CHECK(s7.nb == 0, "silent ring: nb must stay 0, got %d", s7.nb);
        CHECK(s7.gain == (int32_t)N3_PI_GMAX, "silent ring: gain must go to GMAX, got %d", s7.gain);
    }

    if (g_fail) { printf("%d FAIL\n", g_fail); return 1; }
    printf("ALL PASS\n");
    return 0;
}