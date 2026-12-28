# SPDX-License-Identifier: AGPL-3.0-or-later
"""Vertical jaggedness of decoded fields: mean |row(i) - row(i+1)| over pairs of written rows, after removing
each row's mean (so brightness steps between rows do not count, only shapes that shift sideways or scatter).
Usage: python -P vjag.py a.pgm b.pgm ...  Prints the whole field and its top/bottom halves."""
import sys
import numpy as np


def load_pgm(p):
    """Read one binary PGM (P5) picture. The header may carry comment lines (GIMP writes one); a picture
    that is not P5, not 8-bit (maxval 255), narrower than 640 px, or cut short raises ValueError with the
    reason, so the caller can name the file and go on with the next one."""
    with open(p, "rb") as f:
        raw = f.read()
    pos = 0

    def skip_space():
        nonlocal pos
        while pos < len(raw):
            c = raw[pos:pos + 1]
            if c == b"#":                       # a comment runs to the end of its line
                while pos < len(raw) and raw[pos:pos + 1] != b"\n":
                    pos += 1
                pos += 1
            elif c.isspace():
                pos += 1
            else:
                break

    def token():
        nonlocal pos
        start = pos
        while pos < len(raw) and not raw[pos:pos + 1].isspace():
            pos += 1
        return raw[start:pos]

    skip_space()
    magic = token()
    if magic != b"P5":
        raise ValueError("not a PGM (P5) file")
    skip_space()
    w = int(token())
    skip_space()
    h = int(token())
    skip_space()
    maxval = int(token())
    if maxval != 255:
        raise ValueError("not 8-bit (maxval is %d, expected 255)" % maxval)
    if w < 640:
        raise ValueError("too narrow (%d px wide, at least 640 needed)" % w)
    if pos >= len(raw) or not raw[pos:pos + 1].isspace():
        raise ValueError("expected a whitespace after the maxval")
    pos += 1                                    # the one whitespace that ends the header
    data = raw[pos:]
    if len(data) != w * h:
        raise ValueError("cut short (expected %d bytes of picture, got %d)" % (w * h, len(data)))
    return np.frombuffer(data, np.uint8).reshape(h, w)


def jag(im, r0, r1):
    x = im[r0:r1, 8:632].astype(np.float64)
    written = x.std(axis=1) > 1.0
    x = x - x.mean(axis=1, keepdims=True)
    d = [np.abs(x[i] - x[i + 1]).mean() for i in range(len(x) - 1) if written[i] and written[i + 1]]
    return (np.mean(d) if d else float("nan")), len(d)


def main(argv):
    paths = argv[1:]
    if not paths:
        print("usage: python -P vjag.py a.pgm b.pgm ...", file=sys.stderr)
        return 2
    bad = False
    for p in paths:
        try:
            im = load_pgm(p)
        except (OSError, ValueError) as e:
            print("%s: %s" % (p, e), file=sys.stderr)
            bad = True
            continue
        h = im.shape[0]
        a, na = jag(im, 0, h)
        t, nt = jag(im, 0, h // 2)
        b, nb = jag(im, h // 2, h)
        print(f"{p:50s} all {a:6.2f} ({na:3d} pairs)  top {t:6.2f} ({nt:3d})  bottom {b:6.2f} ({nb:3d})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))