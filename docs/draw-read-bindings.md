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

## Batched stream copies (patch 0007)

`KYTY_DRAW_COPIES=1` groups up to 16 fresh copies within one eligible graphics stage.
It requires `KYTY_DRAW_READS=1`, a coherent stream ring and a threaded recorder accepting
deferred copies. The switch is off by default. The first copy reserves its usual slot.
Later copies extend that reservation with the normal alignment while they fit before the
ring end and the next pending GPU wait. Each stage ends its packet before the general
resolver, before a wrap or a new wait, at capacity, or at the end of the stage.

The recorder processes the exact source ranges in order from a single packet. The CPU
tracks each pending range separately at the end position of that packet, so an overlapping
write still waits for the recorder. Unrelated gaps are never read. Direct recording and
fragments use the original path.

`KYTY_DRAW_COPIES=verify` checks the alignment, spacing and bounds of each destination.
Every 64th packet also runs the original single-copy operation for each binding into
separate scratch space. The CP reads each source before queuing its single copy and
again after draining both copies. The two outputs must agree byte for byte, both reads
must succeed and at least one read must match the outputs. If only one matches, the
verifier counts a source change. A failed check reports its reason, packet, item,
address and size. Any failure during the launch invalidates the comparison.

Use `tools/bench-draw-copies.cmd` for the same 40-second procedure above. Both sides keep
draw reads enabled. Only copy batching changes. The launcher requires new verification
summaries showing combined packets and sampled byte comparisons in the scene. Replay the
report with `tools/bench-draw-copies.cmd report work\scratch\drawcopies-wide-<run>`.

The initial menu smoke run `work/scratch/drawcopies-menu1` checked 1,993,632 copy destinations
in 950,272 packets (52.3% fewer packets, 351,472 singletons). All 31,137 sampled copies
matched across 7,611,824 bytes. The recorder tests passed with both packet sizes.

| Menu | Frames | FPS | Mean CP (ms) | Mean GPU (ms) | Present median / p95 (ms) |
|---|---:|---:|---:|---:|---:|
| OFF | 959 | 59.72 | 15.001 | 11.714 | 16.679 / 17.047 |
| ON | 962 | 59.92 | 14.895 | 11.785 | 16.679 / 17.037 |

The median paired frame change was −0.001 ms, faster in four of eight pairs. The median
paired CP change was +0.189 ms, faster in three. There is no clear menu gain.

The first wide-shot attempt (`work/scratch/drawcopies-wide-1219-17734`) failed one
80-byte check before gameplay, with 152,913 sampled copies through the last summary.
The layout passed. The original verifier only reread the guest after copying, so the
log cannot distinguish a read failure, a changed source or a bad copy. Timing was skipped.

The updated verifier passed the recorder tests, including a difference in the last byte
of an 80-byte copy. In `work/scratch/drawcopies-menu2` it checked 2,244,895 destinations
and 34,836 sampled copies (7,837,768 bytes), with zero mismatches or source changes.
Menu present median / p95 was 16.678 / 17.031 ms off and 16.673 / 17.041 ms on.
Paired CP time rose by 0.405 ms at the median.

### Player's wide shot with copy batching, 2026-12-12

`work/scratch/drawcopies-wide-6542-6757` completed all eight pairs. Across startup and
play, verification reached 11,036,977 destinations in 5,799,936 packets. All 172,207
sampled copies (34,256,800 bytes) agreed, with zero source changes. This does not
explain the earlier failure.

| Setting | Frames | FPS | Mean CP (ms) | Mean GPU (ms) | Present median / p95 (ms) | Missed refreshes |
|---|---:|---:|---:|---:|---:|---:|
| OFF | 737 | 45.83 | 21.660 | 15.517 | 16.792 / 33.567 | 209/673 (31.1%) |
| ON | 746 | 46.58 | 21.307 | 15.495 | 16.780 / 33.561 | 191/682 (28.0%) |

ON won six of eight pairs. The median paired frame and CP savings were both 0.636 ms.
The gain was 0.11 FPS in ON-first pairs and 1.40 FPS in OFF-first pairs.

The game kept running with batching off. As a control, start at the final live flip
(5497) in `pace.csv` and divide the next 160 seconds into five 32-second blocks. In each
block, assign the same sixteen two-second slots to the two labels, using the first
`cpstart_us` at or after each boundary. Divide total frames by elapsed time per label.
The apparent FPS differences were −0.04, −0.74, +0.04, −0.10 and +0.99 with no switch
changes. The observed +0.75 FPS falls within that variation. Leave batching off pending
stronger evidence. The earlier draw-read optimization stays enabled.
