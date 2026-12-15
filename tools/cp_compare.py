"""Inclusive time per function in two parts of the CP's samples, side by side.

Usage: py -3 -I tools/cp_compare.py <dll> <cp-sample files...> --a ShadowCommit --b Engine::Commit
                                    [--a-draws N --b-draws N] [--top 40] [--period-us 500]

KYTY_CP_SAMPLER files (tools/cp_profile.py's format), named with inlined frames (a DLL with line tables,
the "prof" variant). Part A: samples with a frame (inlined ones too) containing --a. Part B: samples with
a frame containing --b and none containing --a (e.g. the real commit without the shadow worker commit it
runs first). For each function, the samples whose stack holds it, in A and in B; with --a-draws and
--b-draws (draws in the sampled time, e.g. from ShadowTiming lines), also microseconds a draw
(samples x period / draws). Sorted by A - B.
"""

import argparse
import collections
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import cp_profile  # noqa: E402  (our own script, next to this one)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dll")
    parser.add_argument("files", nargs="+")
    parser.add_argument("--a", required=True)
    parser.add_argument("--b", required=True)
    parser.add_argument("--a-draws", type=float, default=0)
    parser.add_argument("--b-draws", type=float, default=0)
    parser.add_argument("--period-us", type=float, default=500)
    parser.add_argument("--top", type=int, default=40)
    args = parser.parse_args()
    stacks, total = cp_profile.read_samples(args.files)
    kyty = {}
    for frames in stacks:
        for f in frames:
            if f.lower().startswith("kyty_gpu.dll+"):
                kyty[f] = int(f.split("+", 1)[1], 16)
    names = cp_profile.symbolize(args.dll, set(kyty.values()), inline=True)
    parts = {"a": collections.Counter(), "b": collections.Counter()}
    sums = {"a": 0, "b": 0}
    for frames, count in stacks.items():
        flat = []
        for f in frames:
            flat.extend(n for n, _ in names[kyty[f]]) if f in kyty else flat.append(f.split("+", 1)[0])
        in_a = any(args.a in n for n in flat)
        in_b = not in_a and any(args.b in n for n in flat)
        if not (in_a or in_b):
            continue
        part = "a" if in_a else "b"
        sums[part] += count
        for n in set(flat):
            parts[part][n] += count

    def per_draw(samples, draws):
        return samples * args.period_us / draws if draws else 0.0

    print(f"{total} samples; A ({args.a}) {sums['a']}, B ({args.b} without A) {sums['b']}")
    if args.a_draws and args.b_draws:
        print(f"A {per_draw(sums['a'], args.a_draws):.2f} us a draw, B {per_draw(sums['b'], args.b_draws):.2f} us a draw")
    print(f"{'A':>8} {'B':>8} {'A-B':>8} {'A us':>7} {'B us':>7}  function")
    rows = sorted(set(parts["a"]) | set(parts["b"]), key=lambda n: parts["a"][n] - parts["b"][n], reverse=True)
    for n in rows[:args.top]:
        a, b = parts["a"][n], parts["b"][n]
        print(f"{a:8d} {b:8d} {a - b:8d} {per_draw(a, args.a_draws):7.2f} {per_draw(b, args.b_draws):7.2f}  {n[:150]}")


if __name__ == "__main__":
    sys.exit(main())
