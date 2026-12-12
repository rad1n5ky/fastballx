# Draw read bindings

The wide-shot capture `cap-20261211-234927` measured 9.4 ms for the complete draw commit.
Only part of that time is buffer resolution. In the [earlier census](table-mode.md#draw-runs-off-with-table-mode-2026-12-09-the-default-in-toolshybrid-envcmd),
buffer work cost 2.3 µs per pipeline-change draw in the menu. The player's
repeat trace (`work/scratch/wide-repeat-20261211`)
found that almost all draws change addresses or user registers every frame.

## First experiment

Kyty patch 0006 adds `KYTY_DRAW_READS`, a live switch enabled by the hybrid launcher
in table mode. Set it to `0` to use the original resolver. With `1`, a graphics
stage using a buffer table qualifies if all its buffers are plain reads. The loop reads
alignment and range limits once per stage. Both paths use the same descriptor formatting
and table packing. Stages with writes, uniform views, formatted buffers, image synchronization
or worker probes keep the regular path, as does compute. The new code uses the existing
binding memo and keeps binding order. It checks the address, size and tracker signature, then
the ring tick and synchronization epoch for stream copies or the buffer structure generation
and epoch or existing clean proof for cached buffers.

On a small miss, one dirty-state query can establish that a fresh stream copy is needed.
This avoids separately testing for a clean cache buffer and then repeating the tracker
lookup. Both paths use the same copy, reservation, ordering and memo publication code.
An uncertain result goes through the full resolver. No shader, asset or render setting changes.

`verify` runs the original resolver and compares each predicted hit's buffer and offset or
the decision to make a fresh stream copy. The original result is used. It reports changed
tracker signatures separately from mismatches. The counters cover candidate reads with a
tracker signature and a populated memo slot. This check does not compare pixels.

The initial prototype tested each binding inside the general loop. In
`work/scratch/drawreads-menu2`, 6,291,456 reads gave zero mismatches. Mean CP time was
15.946 ms OFF and 16.197 ms ON. Present median / p95 was 16.674 / 17.041 ms OFF and
16.678 / 17.095 ms ON. This prompted the switch to whole-stage selection.

The revised loop in `work/scratch/drawreads-menu3` checked 6,291,456 reads, including
4,021,900 hits and 2,174,439 fresh copies. The other 95,117 took the full resolver.
There were zero signature races or mismatches.

| Menu | Frames | FPS | Mean CP (ms) | Mean GPU (ms) | Present median / p95 (ms) |
|---|---:|---:|---:|---:|---:|
| OFF | 947 | 58.96 | 15.492 | 11.867 | 16.675 / 17.087 |
| ON | 954 | 59.40 | 15.175 | 11.933 | 16.671 / 17.047 |

Frame time improved in six of eight pairs, CP time in four. The menu runs close to the cap.

## Player's wide shot, 2026-12-12

`work/scratch/drawreads-wide-28569-11920` completed all eight pairs. Before timing, the
verification log reached 29,622,272 candidate reads across startup and play. It recorded
18,476,851 hits, 10,595,498 fresh copies, 549,923 fallbacks, zero races and zero mismatches.

| Setting | Frames | FPS | Mean CP (ms) | Mean GPU (ms) | Present median / p95 (ms) | Missed refreshes |
|---|---:|---:|---:|---:|---:|---:|
| OFF | 758 | 47.24 | 20.992 | 14.555 | 16.778 / 33.526 | 186/694 (26.8%) |
| ON | 786 | 48.92 | 20.271 | 14.550 | 16.739 / 33.498 | 164/722 (22.7%) |

ON improved frame time and CP time in seven of eight pairs. Median paired savings were
0.554 ms per frame and 0.553 ms of CP time. The gain was 1.97 FPS in ON-first pairs and
1.39 FPS in OFF-first pairs. Omitting any one pair left a gain of 1.26 to 2.43 FPS.
The last column counts present intervals spanning at least two refreshes, using the same
edge exclusions as present timings. GPU busy time was nearly unchanged. Mean GPU time spent
waiting for commands fell from 5.47 to 4.81 ms per frame. The CP still limits throughput.

## Wide-shot test

Start `tools/bench-draw-reads.cmd` with the game closed. Set up the wide shot, press a key
in the console, return to the game within six seconds and keep the camera steady for
40 seconds without F12. Wait for the report. The launcher checks the scene in verify mode
for four seconds and requires at least two new summaries with no mismatches. It then measures
eight pairs of two-second slots in alternating order, with an extra warm-up and cool-down.
The final state is off. Frame and CP means use the live flip boundaries. Present intervals
exclude four frames at both edges of each measured slot.

Regenerate the report from the saved logs with
`tools/bench-draw-reads.cmd report work\scratch\drawreads-wide-<run>`.
Use the same camera throughout and discard a comparison if the scene changes.
