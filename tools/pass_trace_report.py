"""The render passes of one frame, from a pass trace (ASTROHYBRID_PASS_TRACE=<s> KYTY_DRAW_RUN=0, docs/kyty-switches.md).

    py -3 -I tools/pass_trace_report.py <stdout.log> [--flip N] [--min-width 600]

Neighbouring draws with the same colour targets are one line: how many draws, their pixel shaders, the targets, and the
images of at least --min-width that they sample. Dispatches count as one line per shader.
"""
import argparse
import re
from pathlib import Path


def images(text, tag):
    return re.findall(rf'\b{tag}:([0-9a-f]+):(\w+):(\d+)x(\d+)', text)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('log', type=Path)
    ap.add_argument('--flip', type=int, default=1, help='the traced frame, 0 to 2')
    ap.add_argument('--min-width', type=int, default=600)
    a = ap.parse_args()
    frame, groups = -1, []
    for line in a.log.read_text(encoding='utf-8', errors='replace').splitlines():
        if line.startswith('PassTrace flip'):
            frame += 1
            continue
        m = re.match(r'PassTrace (\d+) (\w+) ?(.*)', line)
        if not m or frame != a.flip:
            continue
        seq, kind, rest = int(m[1]), m[2], m[3]
        shaders = [f'{s}:{h[:8]}' for s, h in re.findall(r'st(\d+) ([0-9a-f]{16})', rest)]
        targets = tuple(re.findall(r'\b[CD]:[0-9a-f]+:\w+:\d+x\d+(?::depth)?', rest.partition('| RT')[2]))
        key = (kind, targets if kind != 'dispatch' else shaders[0] if shaders else '')
        if not groups or groups[-1]['key'] != key:
            groups.append({'key': key, 'seq': seq, 'n': 0, 'ps': {}, 'in': {}})
        g = groups[-1]
        g['n'] += 1
        last = shaders[-1] if shaders else '-'
        g['ps'][last] = g['ps'].get(last, 0) + 1
        for tag in 'TS':
            for address, fmt, w, h in images(rest, tag):
                if int(w) >= a.min_width:
                    g['in'][f'{tag}:{address}:{fmt}:{w}x{h}'] = 1
    for g in groups:
        kind, targets = g['key']
        shaders = ' '.join(f'{s}x{n}' for s, n in list(g['ps'].items())[:6])
        print(f'{g["seq"]:6} {kind} x{g["n"]:<4} {shaders}')
        if kind != 'dispatch' and targets:
            print('         to  ', *targets)
        big = [i for i in g['in'] if not re.search(r'Bc\d', i)]
        if big:
            print('         from', *big[:12])


if __name__ == '__main__':
    main()
