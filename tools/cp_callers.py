"""Who calls a leaf: the kyty_gpu callers of samples whose leaf frame is in a given module or function.

Usage: py -3 -I tools/cp_callers.py <dll> <cp-sample files...> --leaf VCRUNTIME140.dll [--depth 2] [--top 30]

Reads KYTY_CP_SAMPLER files (tools/cp_profile.py's format). For every sample whose leaf frame's text
starts with --leaf (a module name such as "VCRUNTIME140.dll", or "kyty_gpu.DLL+0x..." for one address),
the first --depth kyty_gpu frames above the leaf are symbolized and counted as one caller chain. Prints
the chains by samples, with their share of all samples and of the leaf's.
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
    parser.add_argument("--leaf", required=True)
    parser.add_argument("--depth", type=int, default=2)
    parser.add_argument("--top", type=int, default=30)
    parser.add_argument("--inline", action="store_true",
                        help="name inlined functions (a DLL with line tables); a caller is its innermost one")
    parser.add_argument("--within", default=None,
                        help="only samples with a frame (inlined ones too with --inline) containing this name")
    args = parser.parse_args()
    stacks, total = cp_profile.read_samples(args.files)
    kyty = {}
    for frames in stacks:
        for f in frames:
            if f.lower().startswith("kyty_gpu.dll+"):
                kyty[f] = int(f.split("+", 1)[1], 16)
    names = cp_profile.symbolize(args.dll, set(kyty.values()), inline=args.inline)

    def frame_names(f):
        return [n for n, _ in names[kyty[f]]] if f in kyty else [f]

    chains = collections.Counter()
    leaf_total = 0
    for frames, count in stacks.items():
        if not frames or not frames[0].startswith(args.leaf):
            continue
        if args.within and not any(args.within in n for f in frames for n in frame_names(f)):
            continue
        leaf_total += count
        # Callers: the innermost names of the first --depth kyty_gpu frames above the leaf.
        own = [f for f in frames[1:] if f in kyty]
        chain = []
        for f in own:
            for n in frame_names(f):
                chain.append(n)
                if len(chain) == args.depth:
                    break
            if len(chain) == args.depth:
                break
        chains[tuple(chain)] += count
    print(f"{total} samples, {leaf_total} ({100.0 * leaf_total / max(total, 1):.2f}%) with leaf {args.leaf}"
          + (f" within {args.within}" if args.within else ""))
    for key, count in chains.most_common(args.top):
        text = " <- ".join(key) or "(no kyty_gpu frame)"
        print(f"{count:7d} {100.0 * count / max(total, 1):6.2f}% {100.0 * count / max(leaf_total, 1):6.1f}%  {text}")


if __name__ == "__main__":
    sys.exit(main())
