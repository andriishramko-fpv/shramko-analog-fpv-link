# n3_mrc4_pi — coherent 4-antenna fading-tracking MRC weights (OpenN3Display v0.7.0 `b5589e73`)

Vendor port of the OpenN3Display **v0.7.0** (tag `v0.7.0`, commit
`b5589e73089f2b954ca37b533dcc6fd0d6b8018e`, 2026-12-28, GPL-3.0-or-later) weight tracker for the N3
analog work: `n3_mrc4_pi.h` — the coherent 4-antenna MRC weights that **follow fading** (one step of
the power method per job, on differences of nearby samples, plus one common peak-hold scale that
fills the int8 I/Q the CP sends). Introduced upstream at `adc79cd` ("analog: bench AP hook variant
with fast QUAD weights and a working DC restart", 2026-12-23). It **replaces** `n3_mrc4_iq.h` as the
main weight tracker of every coherent I/Q stream — 10 MHz QUAD (`CP_OP_MRC4_IQ_15M`) and 20 MHz on 2
or 4 antennas (`CP_OP_MRC4_IQ_30M`, op 10 of the v0.7.0 ABI, `demod/dsp/s2_cp_offload/`); the
comparison build (`build_hooks.ps1 -OldQuad`) keeps the old `n3_mrc4_iq.h` kernel at 10 MHz.

Ported under AGPL-3.0 section 13 (GPL-3.0 code combines with ours; the SPDX headers are kept), the
same way PR #273 vendored `n3_mrc4_iq.h`. See [`THIRD_PARTY.md`](../../THIRD_PARTY.md).

## Files

| file | what |
|---|---|
| `n3_mrc4_pi.h` | the kernel: fading-tracking coherent 4-ant weights (power method on probe differences + noise-aware `f_c` + peak-hold scale), self-contained — includes only `<stdint.h>` and the sibling `dcf/s2_dcf.h` (`dcf_sub`) |
| `s2_quad_pi.h` | the QUAD (mask `0x0f`) probe / per-chain DC / weights layer of `s2_ap_hook.c`: cold-seed rule, per-chain noise, empty-chain rule, chain drop (FM flag bits 20–23, `ODJI_CAP_CHAIN_DROP`). One flattened include (`"sdr/n3_mrc4_pi.h"` → `"n3_mrc4_pi.h"`, like the `n3_mrc4_iq` folder); it is **not** self-contained — it reads the hook's globals (`g_qdc` and friends from `s2_ap_hook.c`) |
| `test_n3_mrc4_pi.c` | **ours** (AGPL-3.0-or-later): host unit test for the `n3_mrc4_pi.h` kernel — runs on x64 with no goggles |

The hook-level test of `s2_quad_pi.h` (upstream `tests/test_quad_pi.py`, tied to `s2_ap_hook.c`) is
the follow-up PR against `release/next/source/hook_r13/s2_ap_hook.c`; this PR ports the kernels and
tests the weight math standalone.

## Run the host test (no goggles)

Plain C11, integer-only (no libm), so the digest is the same on any conforming compiler:

```
python -m ziglang cc -O2 -I demod/dsp/n3_mrc4_pi -I demod/dsp/dcf -o test_n3_mrc4_pi demod/dsp/n3_mrc4_pi/test_n3_mrc4_pi.c
./test_n3_mrc4_pi   # ends with ALL PASS
```

## What the test checks

1. `n3_pi_put` packing: the CP's `{Wr01, Wi01, Wr23, Wi23}` words, `v x gain` in Q8, at x1.0 and x0.5.
2. `n3_mrc4_dc30`: the DC of a weighted 30.72 MSPS pair for `CP_OP_MRC4_IQ_30M`, against the hand-computed `k`.
3. Cold start + convergence: one live chain, the rest silent — the silent chains hold weight **exactly 0** and the live one at least half of 256 after 50 jobs; pinned digest `da4aa2d2`.
4. The peak-hold scale: after a steady scene the output peak sits inside `[N3_PI_LOW, N3_PI_HIGH]` and the gain stays inside `(0, N3_PI_GMAX]`.
5. Noise-aware `f_c`: the same carrier on two chains, one 64x noisier — the quiet chain holds >= 4x the weight (measured 27x, `f_c` is 128 vs 5).
6. Dropped chain (`ODJI_CAP_CHAIN_DROP`): probes 0 + noise `N3_PI_OUT` give weight **exactly 0**, the live chain still converges.
7. Silent ring: nothing received — the weights stay at the cold equal 64, `nb` stays 0, the gain goes to `N3_PI_GMAX`.

## Scope

- Vendor port of OpenN3Display pinned to v0.7.0 `b5589e73…` (2026-12-28); no behavioural edits by us
  (`n3_mrc4_pi.h` byte-identical, `s2_quad_pi.h` only the flattened include). Prior art:
  [`docs/prior-art/n3-mrc4-pi-2026-12-28.md`](../../../docs/prior-art/n3-mrc4-pi-2026-12-28.md).
- Nothing here is wired into the live pipeline yet — it lands in `demod/dsp/` ahead of the N3
  bring-up that consumes it, the same state as the other vendored kernels. The 20 MHz QUAD live
  behaviour (N3 + 4 antennas) is for the testers (#113), as with the rest of this folder.