# FINDINGS.md — performance issues found on the side, with a proposed fix

Issues an agent found while working on something else: each has evidence and a proposed fix that could improve
performance, but fixing it was not the task at the time. They are kept here so they are not forgotten.

Rules (also in AGENTS.md, section "Side findings"):

- Add an entry when you find such an issue and do not fix it now. Give the evidence (run, capture, counter,
  file:line) and the proposed fix, and what it could gain.
- Newest entries go at the top of "Open". Keep each entry short; details go to `docs/port-notes.md` or a doc.
- When a fix of an entry is built and proven (same rules as any fix: tests or a verify mode, before/after
  evidence), edit its entry: change the status to **Fixed**, add the date, the commit and the evidence in one or two
  lines, and move it to "Fixed". An entry that turns out wrong or not worth doing goes to "Dropped" with the reason.

Entry format:

```
### <short title>
Status: Open | Fixed (<date>, <commit>) | Dropped (<date>)
Found: <date>, <where: run, capture, file:line>
Issue: <what costs time, with numbers>
Proposed fix: <what to change>
Expected gain: <estimate, scene>
```

## Open

### Wide views cost the command thread a third more a draw in the game than in a replay
Status: Open
Found: 2026-12-27, seven unattended matches. 0.4-0.6 s of a match are lost to late frames, 1.3 with the "Fancam" view (end of an inning, 1 match in 7).
The field right after a hit (0.3-0.6 s, 1,700-1,900 draws, 18-20 ms of command thread) comes in 5 of 6 matches
Issue: a draw's commit takes 3.1 us while pitching, 4.1-4.7 in these views, 3.1 in a replay of one. The shared cache and memory are busy with the other
threads' work, and a draw waits ~20 more times for memory, spread over ~60 places. A replay shows it with `PRESSURE=128:2` (docs/frame-replay.md): 3.8-4.3
us; two threads as busy that stay in their own caches: 3.4.
Fixed parts (2026-12-27, Kyty 0091): the texture build-ahead check settled every image set (0.55 ms a frame here), a capture record ran in play.
Not the reason: the other half of the command thread's core (`pinm1`, which half it uses switched every 2 s: 3.38 and 3.33 us), our own helpers, a cold cache at
the frame's start, a heap spread over 1.5 GB.
What the "Fancam" view is (`rec-20261227-101947`, one frame): 784 draws of the shadow map, 480 stadium, 290 low-detail figures, 186 of one object kind, 444
others; ~300 compute jobs of ~40 programs. Left out, the command thread saves at most 1.6 ms (stadium), 1.5 (figures), 0.8 (shadow map), 0.7 (objects).
Now: in two matches of 990 s (59.9 and 60.0 fps) views of up to 2,050 draws took 12-14 ms of command thread and lost 0-0.2 s; the one with 2,350 did not come.
Proposed fix: none that is large. Less memory touched for each draw; judge it with `PRESSURE`. Tried under pressure without a gain: see "Dropped".
Expected gain: up to 5 ms a frame in views over 2,300 draws.

### Video memory: the slowdown to 10-30 fps came back once with Kyty 0090
Status: Open (much rarer or shorter, not gone)
Found: 2026-12-27, 280-288 s of `work/scratch/crowd/pinm1-prof`: frames of 50-160 ms for 7 s, the card 97-98 % busy with 7,583 MiB in use, the process at
6,840 at most, right after a view of the crowd with 2,800 draws. It recovered by itself. Once in about an hour and a half of play since the change
Issue: Windows moves some of the game's memory out of the card although the process is inside its budget. Which memory is not known.
Proposed fix: `work/scratch/crowd/catch.sh` plays matches that keep the time of every pass in frames over 45 ms and Windows' memory counters. The pass that
gets slow names the memory. Two such matches (`catch1`, `rel129`, 38 minutes) did not have it.
Expected gain: no seconds at 10 fps.

### The stadium is drawn behind the "The Show Network" wipe before the first batter
Status: Open
Found: 2026-12-27, 142.3-143.1 s of `work/scratch/far/vr64-prof`: 26 frames of 25-35 ms, 20-24 ms of GPU, 1,490 draws; ~10 frames of
20-31 ms in `recw3` (160.3 s) and `mf448` (134.3 s)
Issue: a logo covers the whole screen for about a second, and the stadium behind it is drawn in full.
Proposed fix: hide it as for the other transitions (game patches `introduction_hide_*`), if the wipe says when it covers everything.
Expected gain: one second at 40 fps less at the start of a match.

### The GPU stops once for 70-220 ms in the middle of play, in one match of nine
Status: Open (`lu1` was probably a full card, see Kyty 0090; the others: cause unknown)
Found: 2026-12-26, 387.49 s of `work/scratch/far/pg1-prof` (`pace.csv`); looking back, 6 of 53 profiled matches have one or two after 240 s
Issue: a frame with ordinary work (873 draws, 15.8 ms of command thread, 16 command buffers) kept the GPU busy for 144 ms, the frames around it 7-15.
The picture came 118 ms late. Nothing of the port changed at that moment in the CPU data. Others: `lu1` 311 s (215 ms), `cut2` 283 s (142), 71-78 ms in
`cut2`, `ops1`, `place2`, `vat4`.
Proposed fix: none yet. First find which command buffer it is (its GPU time stamps, kept only for a frame over 60 ms), and whether it also happens with
the programs closed that read the card's sensors (HWiNFO, MSI Afterburner), which ran in `pg1`.
Expected gain: one long stutter less, in one match of nine.

### A few seconds of most matches wait for the graphics card: 15-20 ms of GPU a frame, 46-55 fps
Status: Open (parts fixed 2026-12-26: Kyty 0078, lighting the introduced player 2.5 -> 0.8-1.1 ms; Kyty 0081, hair strands 2.35 times faster; game
patches `portrait_hair_*`, `hair_sums_*`, the 60-80 ms frames after a cut, which were the light in hair baked in one frame;
`introduction_hide_*`, the stadium drawn behind an introduction for 2.8 s, 115 of 149 pictures late -> 0 of 170)
Left 2026-12-26 (`gh1`, `ip2`): 1-2 s of a batter close up in front of the crowd at 17-20 ms (Ohtani, 241-243 s of `gh1`), spread over many jobs, and
half a second behind the "Show Network" logo (15-21 ms in some matches), where the new view is made ready
Found: 2026-12-26, `work/scratch/far/<match>-prof`: sprotlive1 320.5-324 s (17.4 of 18.9 ms busy; the 23-34 ms given here first came from pairs of
frames whose work is counted in one of them), linematch1 351-353 s (20 ms), hs1 179 s, split2 171 s, ops1 357-359 s, 2-4 s each. The
command thread also has more compute jobs then (4.4-6.4 ms, normally 2.2)
Issue: only ops1 has a picture and pass times: a player's introduction (name on a blue wall). 17.0 ms with timers: main pass 4.0, the lighting
job 2.55, hair, skin and cloth jobs ~3.5, Kyty's own steps and small jobs between them ~2.8 in 250 pieces, the player's shadow 0.8. Whether the others
are introductions is not known. Not the card's clock (1950 MHz through a whole match).
Recorded 2026-12-26 (`rec-20261226-112302`, an introduction; `rec-20261226-112130`, the pitcher close up with grass): 8.9 and 14-15 ms of GPU a frame in a
replay. Live the same introduction takes 11.6: the remote desktop (parsecd) had 11-15 % of the card during a replay, 2-2.5 ms a frame. What set the
recorder off were the first frames after a camera cut (21-28 ms each for ~8 frames); both scenes then ran at 60 fps.
The pitcher's 15.8 ms with a timer at each draw are spread: main picture 7.1 (3D grass 1.7 in 369 draws, one draw of `ps:cf88ed5a` 1.0, 83 draws of
`ps:3e3a3b17` 1.1), compute jobs 4.7, copies and barriers 2.0 (the image uploads among them only in replays: none in a typical live frame).
Proposed fix: none for the steady scenes, no large item is left. After a cut 8-13 frames of 20-33 ms are left where a hair light bake falls into a heavy
close-up: spend fewer steps on it in frames that are already late, or bake the looks of the players on the field ahead, in quiet frames.
Expected gain: the longest drops of a match.

### Hair setup waits 10-30 ms for a head the GPU has just shaped, 1-3 times a match
Status: Open (small: two pictures of 20-25 ms each time)
Found: 2026-12-26, `work/scratch/far/rd1-prof` 159.9 and 261.5 s (`slow-faults.csv`, `more_callers`), `far/rd2` with `KYTY_GPU_WRITE_WATCH`
Issue: when a player's look is built, `cs:0xe45d120adcf49158` writes the shape of the head once (0x14754 bytes). The hair setup of the same or the
next frame reads position, normal, tangent and texture place of the corners a strand sits on (0x1e02820, from 0x16c8020 <- 0x16c5650 <-
0x16cd450) on the main thread. When the GPU is done the read costs 0.2 ms, otherwise it waits for everything queued before. The values
are needed: an old head puts the roots of the hair in the wrong place, so the read cannot be served early.
Proposed fix: let 0x16cd450 put off the first setup of a look (its flag +0xbfe) until the GPU has written the head, as the countdown for the
body grids does (game patch `body_grid_*`). What the hair looks like in the frame or two before must be checked.
Expected gain: two late pictures, 1-3 times a match.

### A scene's first lighting bake still stops the game for 330-440 ms
Status: Open
Found: 2026-12-25, 659.5 and 671.2 s of `profiles/run-20261225-020156` (`bakes.csv`, `first` = 0)
Issue: after a scene is reset the game bakes the stadium's lighting in one frame (438 ms, asked from 0x21ebdbf; 329 ms, from
0x1510570). Later bakes run step by step since game patch `background_bake_*`.
Proposed fix: find out whether the picture shows the stadium at that moment. If the old lighting is still there, let this bake
run in steps too; if it is not, make the bake itself cheaper (53 submits, each with a wait for the GPU).
Expected gain: one or two long stalls a match.

### A log line can stop the command thread for as long as the disk needs
Status: Open
Found: 2026-12-24, 78.6 s of `work/scratch/prof-mab-2-new` (menu; `work/scratch/logio.py`): one 282 ms frame, 268 of them in a
write to `stdout.log`
Issue: Kyty prints and flushes on the thread that has something to say (308 `fflush(stdout)`), often the command thread; the
write waits when the disk is busy. Once in 17 runs; never over 1 ms in the seven matches of that day.
Proposed fix: at start, put a pipe with a large buffer behind the C runtime's stdout and let a thread of our own write the
file; empty it before `EXIT` ends the process.
Expected gain: a rare long stutter less.

### ~200 textures loaded and drawn in the same frame, at each pitch
Status: Open (the page protection is gone since 2026-12-26, Kyty 0085: 2.5 -> 0.2 ms; the upload is left, 3-8 ms)
Found: 2026-12-24, 132.0, 154.1, 169.8, 178.5, 191.1 s of `profiles/run-20261224-175156` (`work/scratch/late.py`)
Issue: at each cut to the pitch the game loads 40-200 textures and draws them at once ("announced too late" in "Kyty textures
ahead"): 5-6 ms of upload and 2-3 ms of page protection (240 calls) on top of a 22 ms frame, one 32 ms frame.
Proposed fix: copy their texels into the staging buffer on another thread when they are announced, and make the images there.
Expected gain: 2-5 ms in one frame a pitch.

### Texture sets that are never kept: ~140 a frame in the wide shot
Status: Open
Found: 2026-12-24, "ImageSets 10s" line of the wide shot's replay (`work/scratch/wb/t-bump/025058-none-1`)
Issue: 82,000 of 710,000 stage preparations in 10 s resolve their textures anew, because the set's proof is refused every
time ("refused: ... memo 80410"): one of its textures has no entry in the texture lookup's memory (an image found through
a larger one, or with a changed view). ~140 a frame, at ~4.6 µs each (from the cost of resolving all sets again).
Two batters: 43,000 in 10 s. In the match: 9,000-24,000.
Proposed fix: find which condition of `TextureBindingMemo::Record` refuses them, and give that kind of answer a condition
under which it can be kept.
Expected gain: up to ~0.6 ms of command thread a frame in the wide shot, 0.1-0.2 ms in play.

### One cloth hold in eight ends early
Status: Open
Found: 2026-12-24, `KYTY_DISPATCH_HOLD_LOG`, two batters (`rec-20261222-121106`)
Issue: in about one frame of eight the hold that joins the characters' cloth ends with "scattered contents", so the two
players' cloth runs as two sets of steps (~1 ms in that frame).
Proposed fix: find the dispatch whose private copy is only partly written and let the hold keep it.
Expected gain: ~0.1 ms on average, up to 1 ms in the frames it hits.

### Simulate each hair strand once and use it for the shadow map and the picture
Status: Open (dropped 2026-12-22, reopened 2026-12-23)
Found: 2026-12-22, close-up recordings `rec-20261222-121106` and `-121127`; live shader values 2026-12-23
Issue: 46 % of the hair simulation's groups repeat an earlier job of the frame for another view. Only the camera and a
colour flag differ. The strips are turned to face the camera, so the finished vertices cannot be shared (why this was
dropped first), but the strand's own points can.
Proposed fix: the first job of a pair keeps its finished points; the second does only the part that needs the camera.
Expected gain: leaving the repeats out altogether (ceiling, wrong picture) took 23.69 -> 22.83 ms (two batters) and
20.29 -> 19.7 ms (one batter). With the camera part still to do, an estimated 0.5-0.8 ms at best.

### First-time players have nothing to compile at start
Status: Open (what is left of the "compiling shaders" step, Kyty 0043, `docs/shader-startup.md`)
Found: 2026-12-23
Issue: the step prepares what earlier runs on this PC recorded. A new player has no records, so their first match
compiles as it goes.
Proposed fix: ship a list made from recorded runs (`KYTY_PIPELINE_LIST`: hashes and states, no game code). Check first
that the list tool finds this game's shaders, which may live in asset files and not in the executable, and add the
grouped variants to the list.
Expected gain: no compile freezes in a new player's first match; frame rate unchanged.

### Cloth: the largest steps still take 131 µs where 92 is possible
Status: Open
Found: 2026-12-23, `work/scratch/cl/slot2`, `cl/final` (two batters, KYTY_INDEXED_VGPR_WINDOW)
Issue: a step of 180 groups takes 131 µs, one of 162 groups 89. Without the second, exact copy of the program it takes
92, so the likely cause is the registers that copy needs (the ones above the arrays, live through all of it).
Proposed fix: let the lanes that need the copy take turns in the shared memory: 64 lanes x 96 registers is also 32 lanes
x 192, enough for all 156. No selects, fewer registers, less code to compile. Needs a barrier before each turn.
Expected gain: ~0.25 ms a frame in the two-batter close-up (6.4 such steps a frame), nothing measured elsewhere.

### Small draws that switch the pipeline cost twice as much GPU time
Status: Open
Found: 2026-12-23, GPU-op capture of rec-20261222-121106
Issue: ~400 draws a frame (median ~75 triangles, few pixels) take ~5 µs each when the pipeline changes, ~2.5 µs when it
stays: 1-2 ms a frame. Cause not known.
Proposed fix: find the cause first (instruction cache, draining between pipelines, descriptor sets).

### Dispatch holds that end at once still pay for their private copies
Status: Open
Found: 2026-12-22, `work/scratch/hold3-play/stdout.log` ("Kyty dispatch hold 10s", "met by")
Issue: in one stretch 1,665 of 2,355 holds in 10 s (about 8 a frame with the hold on) ended because
`9a088ba48cbe3047` meets a held `4aefa94baae8de1a`, with 914 MB of snapshots in those 10 s. Not known: whether
9a088ba48cbe3047 could join (it has no batched variant, or uses an image), and what the wasted holds cost. The hold
also costs the command thread up to ~0.9 ms a frame in scenes full of players; in scenes the command thread limits
there were only 3 clean pairs (median +1.3 ms, 1 of 3 faster), too few to say.
Proposed fix: dump 9a088ba48cbe3047 (`tools/progcache.py`), capture the stretch with `play-memtrace.cmd`, replay it
with `tools/hold_sim.py`; let it join, or stop opening holds after a chain whose holds never cross work. Then A/B a
CPU-limited scene with `play-hold-ab.cmd`.
Expected gain: unknown; at most what the hold gains elsewhere (4-9 ms a frame in scenes full of players).

### RTTS device loss: one shader hangs the GPU (not dispatch overlap)
Status: Open
Found: 2026-12-22, `work/scratch/rtts-crash-074017` (overlap on) and `work/scratch/rtts-crash-075923` (overlap off)
Issue: a stability problem, listed here because the workaround for it cost ~5.5 ms of menu GPU a frame. Both losses
have ~335 waves in the same ~14.7 KB of machine code, going round what looks like a loop, within a minute of
`Batter walkup.`. GPU checkpoints were off both times, so the shader has no name. No loss in the logged sessions
after 07:59, nearly all with overlap off and an unknown share with Kyty 0028: not proof that it is gone. Suspects,
none proven: the shaders whose translation Kyty 0021 changed (`17052baf`, `f7c13e41`; the first timeout, 02:15, came
19 minutes after its commit), or a loop fed by the stale texture-heap images that 0028 fixed.
The dumps do name it (2026-12-24, `docs/kyty-switches.md`, "After a device loss"): 075923 is a **vertex** shader of
15,104 bytes, driver hash `3b56f8ac20084b8a`. So neither suspect above (both compute programs). The other device loss,
2026-12-24, is a different one (an unmapped read in `94e6d46a`, `docs/port-notes.md`, Kyty 0053).
Lead (2026-12-25): a hang with the same look (one vertex program, hundreds of waves) was an indirect draw whose record held a
matrix instead of its counts (`docs/port-notes.md`, Kyty 0065). There the frame replay was at fault, not the port, and the
program is not the same (11,264 bytes), but such a draw needs no loop in the shader.
Lead (2026-12-28): until Kyty 0097 a frame's uploads could take the bytes of a later frame (`docs/port-notes.md`). A shader whose
loops run by such bytes can hang any card. Whether this vertex program is one of those is not known.
Proposed fix: at the next loss run with `KYTY_INDIRECT_VALIDATE=2` and `KYTY_GPU_BREADCRUMBS=1`, which name the draw. Else
extend `KYTY_FIND_DRIVER_SHADER` to graphics pipelines, which gives the vertex program's name (if the driver still makes the
same code for it).
Expected gain: no frame time; removes the crash and the reason to run with slow settings.

### The game dies seconds after a frame recording (F10) in a match
Status: Open
Found: 2026-12-25, both recordings made in a match that night: Windows reset the GPU 5.8 s (`hybrid-run-callers1`) and 3.2 s
(`hybrid-run-autorec1`) after the last recorded frame, and the game was gone. Normal play is not touched: 13 minutes the same
night without a recording, no loss.
Issue: not the recorder alone: a recording in the menu (`hybrid-run-menurec2`, 30 s after it) and one made inside a replay of
the same match (`wb/t-rr/rr2`, 200 passes after it) went on without a fault. Both lost runs also had `KYTY_GUEST_CALLERS` on.
2026-12-26 (`work/scratch/s335/hang1`, no caller log): the first recording of the match did no harm for 90 s; 15-20 s after the second one the GPU
stayed at 100 % and the game printed "Kick failed to complete" and stood still. Three matches that day without a recording had no fault.
Proposed fix: `work/scratch/wb/livecrash.sh` (a match, one F10, no caller log, dump and breadcrumbs kept) names the draw.
Expected gain: no frame time; recordings that do not end the match.

### Can Kyty detect the first CPU read of a GPU-written texture and copy it back on demand?
Status: Open
Found: 2026-12-21, `hybrid-run733-motion` and `hybrid-run735-motion`, Kyty patches 0023 and 0026,
`tools/hybrid-env.cmd` and `TextureCache::WantsDownload`.
Issue: The CPU saw an all-zero scalp map (0/23 valid guide roots). Explicit readback restored 23/23 and
the player confirmed moving hair works. The 256×512 skin palette needed the same workaround. Matching
512×512@95 by size and format schedules four 2 MiB images in run 735, even if only one is read.
Proposed fix: Trace CPU reads of pages owned by GPU-written textures using the existing memory tracker.
On first read, wait for the last writer, copy back in guest layout, then reuse until the next GPU write.
Check shared pages, aliases and CPU overwrites. Measure stalls and bytes with both size overrides disabled.
Expected gain: Catch other missing tables automatically and skip unused copies (up to 6 MiB for these
four maps if only one is read). Compare face colour, moving hair, menu load and in-game frame times.

### Runner-on-base pitching: the GPU is the limit (17.8 ms a frame, 54 fps)
Status: Open
Found: 2026-12-15, player run profile `run-hybrid/profiles/run-20261215-204107`, 160-184 s (`docs/port-notes.md`,
"First player run profile")
Issue: GPU busy 17.8 ms a frame median, idle 0.5 ms, never starved; command processor 14.9 ms. Game frame 18.5 ms,
54 fps. On 2026-12-05 the same scene measured 16.3-17.1 ms (cap-20261205-191256, 59 fps), so ~1 ms of GPU work is
new or grew. The known GPU costs there (2026-12-05): `cs:0x6aff9a78` 1.4-1.9 ms (the runner doubles its dispatches),
`cs:0x17052baf` ~1.0 ms, Kyty's own work between guest ops (`segment.emulator`) 2.1 ms, the 3D grass
(`vs:fbe3d141`) 1.4 ms. New in this run: 10.6 MB a frame of texture uploads from buffer-written memory
(`TextureUploadBytesBuffer`; 6.2 MB in the 60 fps stretch before).
Proposed fix: an F12 capture of this scene with the normal launcher (GPU ops on) and `tools/capture_report.py`
section 9 against cap-20261205-163714 / -191256: which passes and shaders grew. Then go after the largest: the
upload's source (the buffer write that forces a re-upload each frame), `6aff9a78`'s small dispatches, or
`segment.emulator`.
Expected gain: ~1.2 ms of GPU a frame gives 60 fps in this scene.
Capture 2026-12-15 (player F12, `work/scratch/user-caps/cap-20261215-205959`; `work/scratch/pass_cmp.py` against
cap-20261205-191256, 24 pass-stamped frames each): GPU 16.52 -> 17.65 ms a frame. Main 1920x1080 RGBA16F+D32S8
passes 5.23 -> 5.82 ms (28-30 a frame; may be scene content, the captures are not the same moment), Kyty's own
segments (`segment.emulator`) 2.30 -> 2.89, game compute segments 3.99 -> 3.49, 2104x1184 RGBA16F pass 1.61 ->
1.77. No single shader grew (op-stamped: `6aff9a78` 2.0, `af6fd298` 1.76, `17052baf` 0.88 ms, the crowd 1.32).
Kyty's barriers 186 -> 272 a frame (`batch.mixed`; around grouped dispatches 16 -> 92), each one draining the GPU:
the likely reason compute time moved into the emulator segments. Next: why grouped dispatches need a barrier each
(`KYTY_DISPATCH_GROUP_STATS`), and the biggest single draws (`vs:7cb55c88|ps:cf88ed5a` 1.42 ms, 1 draw;
`vs:182c4863|ps:f75e82d8` 1.35 ms, 2 draws) with Nsight.
Barriers fixed 2026-12-15 (Kyty 0017, `docs/port-notes.md`, "Grouped dispatches no longer take a full barrier"):
dispatch-group layers ordered memory meetings inside one run with a full barrier; now only across a partial flush.
Menu: 59 -> 2.5 such barriers a frame, GPU busy median 11.68 -> 11.05 ms. Runner scene not re-measured yet. Left
after that (same capture, op-stamped, unchanged since 2026-12-05): `af6fd298` 16 dispatches of 16 workgroups,
~110 µs each (split waves, 52 workgroup barriers and 83 ballots in its SPIR-V; never measured unsplit:
`KYTY_WAVE64_WARPS_SKIP=af6fd29828468902`, recompiles every shader), `6aff9a78` 2.0 ms (measured faster split,
2026-12-05), and fixed draws each frame: `vs:7cb55c88|ps:cf88ed5a` 1.41 ms (indirect, 1920x1080),
`vs:182c4863|ps:f75e82d8` 1.12 ms and `vs:1a5a0739|ps:d9d039a2` 0.6 ms (2104x1184), `ps:a3f42e83` 0.69 ms
(full-screen R16F). The steady ~7 ms `ReadbackSideWait` a frame (one read a frame) is the game waiting for the
GPU: it follows the GPU time.
Re-measured 2026-12-16 (player F12 cap-20261215-234726, with 0017): 55.6 -> 58.9 fps over 18 s, frame p95 33.3 ->
17.0 ms, frames over 25 ms 80 -> 21, GPU 17.65 -> 16.77 ms a pass-stamped frame, barriers 366 -> 280 a frame. GPU
busy median 16.43 ms: still the limit, on the edge of 60 fps. `segment.emulator` (2.3 ms) is mostly grouped guest
dispatches (`dispatch.group` is not counted as a guest dispatch by the pass stamps), not Kyty overhead.
Dispatcher-loop shader fixed 2026-12-16 (`docs/port-notes.md`, "fs 0xf75e82d8 ran through the dispatcher loop"):
`KYTY_CFG_CLONE_EXITS=1` in `hybrid-env.cmd`; that pass's two draws ~0.75 ms a frame here (menu ~1.0 -> ~0.02 ms,
menu GPU busy 11.05 -> 9.08 ms). Runner scene not re-measured with it yet. Left: `6aff9a78` ~1.1 ms (47
dispatches), `af6fd298` ~1.0 ms (16 dispatches), `vs:7cb55c88|ps:cf88ed5a` ~0.76 ms, the 3D grass `fbe3d141` ~0.74
ms (740 draws), `17052baf` ~0.46 ms, `ps:a3f42e83` ~0.38 ms (op-stamped, per frame). Nsight on the menu: the
remaining heavy shaders wait mostly on memory (long scoreboard 30-74 %).
Re-measured 2026-12-16 with clone exits (player F12 cap-20261216-012354, a heavier stretch: 6aff9a78 76 dispatches
a frame instead of 69, 17052baf 22 instead of 10): 55.4 fps, GPU busy median 16.96 ms, every ~12th frame misses a
vblank (84 of 1018 over 25 ms); game 18.0 ms and CP 13.7 ms are not the limit. `draw.auto` 4.53 -> 2.88 ms (the
clone-exits gain), but compute segments 3.24 -> 4.77 ms with the heavier stretch: `6aff9a78` 2.08 ms, `17052baf`
1.82 ms (82 µs a dispatch, ~18 workgroups each, latency-bound). Both run as split waves: 6aff9a78 has 48 workgroup
barriers in its SPIR-V, 17052baf 211 plus its whole register file in a 40 KB shared array (`V_MOVRELS/D`,
indexed VGPRs: every block reloads and stores back the registers it touches). Unsplit 6aff9a78 is slower (menu
A/B skip6a: 30.5 -> 37.4 µs a dispatch). `KYTY_WAVE64_WARPS_UNIFORM_BRANCHES=1` (Kyty's, off by default) now on in
`hybrid-env.cmd`: menu verify 0 mismatches in 3.8 billion decisions, 6aff9a78 31.5 -> 28.2 µs a dispatch (menu
A/B ub-A/B-1..4); 17052baf has 100 of 110 barrier blocks proven uniform, gain not measured (gameplay only). Next:
a runner capture with it; then 17052baf's indexed registers (no flush/reload around relative moves inside a
block: a relative read selects the block's dirty registers over the shared-array load, a relative write updates
the cached registers with a select) if Nsight shows its shared-memory waits.
Heavy scene 2026-12-16 (player F12 cap-20261216-022005, 47.9 fps; `docs/port-notes.md`, "Heavy runner scenes"):
17052baf is per-character cloth, 36 dispatches a frame there (2.6 ms; 10 in the 60 fps scenes), run one at a time:
cloth -> partial flush -> c453f32c -> partial flush per character. Grouping across the flushes measured +0.63 ms
of GPU (live A/B, 36 pairs): every cloth job meets an earlier group because its buffer index comes from a
constant-buffer load, which the write-range analysis treats as unknown (whole binding). Next: a diagnostic of each
cloth dispatch's real base and count to learn whether the characters' ranges are disjoint (the gain's bound); if
they are, write/read ranges through constant-buffer loads would let the chain overlap.
Probe result 2026-12-16 (cap-20261216-034216, cap-20261216-040514; `docs/port-notes.md`, "The characters' cloth
chains cannot overlap"): disjoint, but not overlappable. A character is 12 iterations of copy -> cloth on its own
exactly sized buffers (the constant-buffer guess was wrong: ranges are already precise), and the characters'
chains are separated by each character's skinning, vertex-only indirect draws and a ReleaseMem, so the next chain
comes after draws. Grouping cannot move compute past draws; dropped as a direction (wrong: done 2026-12-22 by Kyty
0030, which holds the chains across those draws; `docs/port-notes.md`). Next: the cloth step itself
(~70 µs, 12 a character), from Nsight stall data of the runner scene (`tools/hybrid_env_json.py` writes the
launch environment).
Lane-local cloth 2026-12-21 (Kyty 0021; `docs/port-notes.md`, "The cloth step runs lane-local"): the lane-local
proof now takes relative moves, SGPR spill slots and waterfall loops that repeat on SCC, so 17052baf runs one guest
lane per invocation without its 211 barriers. Per step 70.1 -> 61.5 µs (median, player captures
cap-20261221-015221/-015321 against cap-20261216-034216), ~0.2 ms a frame at 22 steps, ~0.3 ms at 36. The heavier
capture still runs 56.3 fps (p95 33.1 ms): the cloth was not the whole drop. Left in the cloth: wait stalls of
dependent instructions and the indexed registers in shared memory (Nsight).

### Steady read faults while pitching with a runner on: ~8 ms a frame of readback waits
Status: Open
Found: 2026-12-15, `run-hybrid/profiles/run-20261215-204107`, counters-10s.csv 160-184 s and the log's last
fault-cost minute
Issue: `wait.ReadMemory` sums ~8 ms a frame over all threads (0.4 ms in the 60 fps stretch before). The fault-cost
line has 23 faults a frame at 200 µs each in the handler (4.7 ms a frame), against 12 at 40 µs in the first gameplay
minute. Unknown which threads and ranges. If the game's main thread waits there, it is tied to the GPU's pace
and will hold the frame even after the GPU work drops under 16.7 ms.
Update 2026-12-24: Kyty 0051 takes the write half of such waits (first entry above); measure again before more work here.
Proposed fix: a run in this scene with `KYTY_FAULT_MAP=1` (ranges, threads) and `KYTY_READ_FAULT_DIAG` on the
hottest page. Then the same choices as the "Gameplay spikes" entry: eager publication after the writer, or a
cheaper writer.
Expected gain: unknown until the sites are known; up to a few ms of game-thread time a frame.

### The draw-prep window's depth costs CP commit time
Status: Open
Found: 2026-12-15, menu smoke runs hybrid-run642 to run649 and wide-shot runs `work/scratch/lead-base-3235` /
`lead-lead-3907` (`KYTY_CP_GAP_STATS=1`, `docs/parallel-commit.md`, "Step 3.1: lead")
Issue: a deeper draw-prep window (`KYTY_DRAW_PREP_WINDOW`) makes every commit slower: menu commit +0.45 ms a frame
at 256 slots and +1.1 ms at 1024 (from ~7.5 ms at 32); wide shot +9 % per draw and +10 % per dispatch at 256. The
cost grows with depth, so today's 32 slots probably pay part of it too. Not profiled; candidates: slots prepared
earlier are colder in cache when the CP reads them, the slot array's stride, or the draw-prep threads competing
with the CP for its core or L3 while they run further ahead.
Proposed fix: CP sampler (`KYTY_CP_SAMPLER`) on 32 against 256 slots in the menu to find which reads grew; then
either a smaller default window (16, if the lead it loses costs nothing) or a slot layout the CP reads warm.
Tried 2026-12-25: fetching the next slots, their lists and their buffer lookups early, on and off inside one replay of the wide
shot: 16.8 ms of CP without, 17.1-17.4 with. So reading the slots (19 KB each) is not what is slow; code removed.
Expected gain: unknown until profiled; if 32 slots carry a share of the 256-slot cost, a few tenths of a ms of CP
time a frame in the wide shot.

### Gameplay spikes: game reads of GPU-written values wait for the whole GPU queue (~24 ms each)
Status: Open
Found: 2026-12-11, gameplay captures cap-20261211-161730 / -161905 (`cp-frames.csv`: frames with ~24 ms of
fault-handler time from 9-12 faults, CP idle, 2 vblanks), fault map run hybrid-run588 (`KYTY_FAULT_MAP=1`,
5 s windows, tutorial pitch, idle)
Issue: three game read sites fault on GPU-owned pages and wait until the GPU has finished the work queued before
them:
- `mlb26.exe+0x17b76c4`, `vmovss (%rax,%rcx),%xmm0` (one float through a 48-bit pointer at `+0x34/+0x38` of a
  struct, compared with a constant), page `0x13b0b81000`: 23.8-24.1 ms every time, in 10 of 16 windows.
- `+0x2230150`, `vmovups (%rcx),%ymm0` (a 64-byte copy), `0x13b7b…-0x13b7c…`: 6-15 ms each.
- `+0x186b695`, the half-float arrays known since 2026-12-03 (`0x2496…`): 1-17 ms each.
Write faults also wait for flushes: 250-380 µs per fault on average in the slow windows (68-377 µs of it "flush").
The near-constant 24 ms matches the GPU backlog (about 1.5 frames queued). On a PS5 such a read sees whatever is
in memory at that moment, without waiting.
Proposed fix: first a gameplay run with `ASTROHYBRID_GUEST_LOAD_FAULTS=1 KYTY_READ_FAULT_PUBLISHED=verify
KYTY_GPU_WRITE_WATCH=0x13b0b81000,0x13b7c10000`. It shows whether the last published bytes equal the waited ones
for these reads (the 2026-12-03 verify found differences only in 2-byte reads of the half-float arrays), and which
GPU work writes the pages and why the eager readback (`KYTY_READBACK_EAGER_WRITES`) misses them. Then either serve
these reads from published bytes, or make the eager copy publish them after their writer completes.
Expected gain: the 24 ms reads alone make one 2-vblank frame every 1-2 s in the idle pitching scene; removing the
waits removes most fault-handler spikes (p95 frame time in the captures 22-27 ms against a 16.7 ms median).
Result 1 (hybrid-run589, the verify and watch run): compute shader `0x9a088ba48cbe3047` writes `0x13b0b81000` +0x30
(`ForEachWrittenUploadRange`); the game writes `+0x1010` itself (`+0x17b737f`). Serving published bytes would be
wrong: they are stale every time (served `ac13f1b7`, waited `3d3da3a4` = 0.046).
Result 2 (hybrid-run590, `KYTY_READBACK_EAGER_IDLE_FRAMES=100000`): no change, 8 reads of ~24 ms as before, not
kept. Each read comes right after a GPU marking of the range (8 markings, 8 read faults), before the writer has run
on the GPU, so no eager copy can be ready. The wait is the writer's GPU latency: the dispatch sits behind ~1.5
frames of queued work.
Result 3 (the game's code, and hybrid-run591 with `KYTY_READ_FAULT_DIAG=0x13b0b81000`): the read is ordered. The
caller (`0x26a23d0` in the relinked exe) records a compute per element of a list (`0x1bee720`, with the struct's
GPU address), submits (`0xb699e0(2)` -> `0xb66490`), then calls the game's DrawSync (`0xb69f30(0)`, profiler name
"DrawSync": waits until a completed-frames counter reaches the submitted count; a game thread fills that counter
from the label at `*[0x3ab00b8]` after each event-queue wake, 25 ms timeout), and only then reads the colour
(`0x1ba76a0`: linear <-> sRGB conversions, stored into an object's `+0x210` with dirty flag `0x20`). The label is
MLB's per-frame end-of-pipe label `0x20a4ca490`, which `KYTY_EOP_AHEAD=1` raises once the CP has recorded the
submission (one ahead of the GPU at most), so DrawSync returns before the GPU ran the writer and the read waits
instead; without EOP-ahead DrawSync itself would wait as long. Numbers: 30 reads in 70 s of gameplay, in bursts of
4 consecutive frames every 7-15 s (frames ~53 ms apart during a burst), each waiting 23.3-24.1 ms, all of it
"gpu" (the GPU completing the writer's tick): at each fault the GPU had completed the tick before the writer's
(`gpu = waittick - 1`), so the one submission holding the writer takes ~23.7 ms of GPU time by itself, more than a
whole normal gameplay frame (median 16.7 ms). So these burst frames carry heavy extra GPU work before the colour
compute (a guess: probe or environment re-rendering whose average colour this compute produces).
When: one burst after every pitch (`ATT_SCREEN: Pitch thrown.` -> `Gameplay_ready`, 7 of 7 pitches), not at
`Batter walkup.`; the ported walk-up fix (`walkup_light`) is in the hybrid's exe (`0x18f2d15 call 0x18f2471`) and
the walk-up freezes are gone. Per-element call `0x1bee720` is ELF `0x17ee720` (ELF = runtime - 0x400000), inside
the lighting manager's code (request `0x17ed160`, runner `0x17fdf40`), so this is lighting work after each play,
not the forced bake. Why Fastball never saw it: its frames already run game, GPU replay and GPU tail in series
(`docs/frame-rate.md` there), so a mid-frame DrawSync only splits GPU time it waited for anyway. The hybrid
overlaps a frame's game code with the previous frame's GPU work (`KYTY_EOP_AHEAD`); a mid-frame DrawSync cancels
that overlap, so those 4 frames cost game time plus GPU time (~53 ms apart instead of ~17).
Result 4 (cap-20261211-165957, hybrid-run592, GPU time per pass in every frame, `tools/gpuops_ticks.py`): the
waited tick is not frame work. It holds only 15-26 dispatches, no draws, and 23.4-23.8 ms of its GPU time is the
writer itself, cs `0x9a088ba48cbe3047`, 7 dispatches per burst frame with grids of 128x128, 256x256 and 512x512
workgroups: 0.49, 1.94 and 7.72 ms, ~29.5 ns per workgroup. The shader (`progcache.py extract`, spirv-cross from
RenderDoc's `plugins/spirv`): 8x8 workgroup = one guest wave64; each lane reads a texel, masks it with a second
image, converts linear to sRGB and stores it to LDS; lane 0 then sums the 64 entries in a 64-iteration loop and
adds 5 values to the result with global atomics (the colour average for the CPU). Translated with split waves
(`KYTY_WAVE64_WARPS=1`, one guest lane per host thread, two 32-wide warps), every iteration's loop decision is a
cross-warp ballot through LDS: ~2 workgroup barriers per iteration, ~130 per workgroup, ~6 more ballots around it.
On the PS5 it is one hardware wave and the loop needs no synchronization. Kyty's own comment on
`KYTY_WAVE64_WARPS_SKIP` names this cost ("a branchy program pays a workgroup barrier for every wave-wide decision
when split").
Next: A/B with `KYTY_WAVE64_WARPS_SKIP=9a088ba48cbe3047` (two lanes per thread, native subgroup ballots) in the same
capture setup; compare µs per workgroup of this shader and the read waits. If it pays, make the choice generic in
the recompiler: keep a program unsplit when a wave-wide decision sits inside a loop (no hash list).
Result 5 (hybrid-run593, cap-20261211-170856, the skip): 29.5 -> 15.2 ns a workgroup (512x512 dispatch 7.72 ->
3.99 ms, 256x256 1.94 -> 1.00 ms), read waits 23.3-24.1 -> 12.1-12.7 ms (34 reads, 8 pitches), burst frames ~53 ->
~43 ms apart. Kept at first as `KYTY_WAVE64_WARPS_SKIP=9a088ba48cbe3047` (replaced by Result 6). The "loops with wave
decisions" rule would be wrong: `17052baf`, the shader split waves made 2.8x faster, has 110 of its 211 barriers
inside loops too; it runs 18 workgroups (GPU underfilled, split doubles its parallelism) where this one runs
16k-262k (GPU full, barriers are pure cost). A generic rule must choose per dispatch by workgroup count (two
compiled variants).

Result 6 (2026-12-11, the generic rule replaces the hash skip): a compute dispatch of at least
`KYTY_WAVE64_WARPS_WIDE_GROUPS` workgroups (default 1024, 0 = off) is marked wide in its input info (own shader
cache key); a wide dispatch of a shader whose split form has a workgroup barrier or a non-local wave branch inside
a loop (strongly connected blocks of its control flow) compiles unsplit, narrow dispatches stay split. Menu run
594: four shaders get the unsplit variant (9a088ba4, c9e1411b, e2b0a639, f7c13e41). Menu A/B (hybrid-run595 on,
596 =0): e2b0a639, 4096 workgroups a dispatch, 156.5 -> 94.1 us a dispatch. Gameplay A/B, 8 pitches each
(hybrid-run597 on, 598 =0, cap-20261211-172558 / -172755, `tools/gpuops_shaders.py`): 9a088ba4 29.70 -> 15.42 ns
a workgroup, e2b0a639 133.8 -> 83.2 us a dispatch, the game's read waits median 23.9 -> 12.4 ms; no device loss.
The capture's frame p95 was 24.5 (on) vs 22.5 ms (off), all of it one 2 s window of cs:0x6aff9a78 work (narrow,
still split, same 43 us a dispatch in both runs, 57k vs 47k dispatches): scene content, not the rule.
Still open: the remaining ~12 ms a burst frame, linear in workgroups at 15.4 ns each; suspect the 5 same-address
global atomics per workgroup (each followed by a device-scope memory barrier), ~3 ns each.
Lead checked (2026-12-15, `docs/show26-pc.md`): show26-pc's `KYTY_READBACK_COPY_QUEUE_FIX` (their source,
`bufferCache.cpp` `ReadMemoryAsyncTimed` / `StartReadbackQueueRead`) waits on the CPU for the writer's tick, then
copies on a transfer queue. Before it, their path flushed the open batch and waited for it. Our path already does
the same: side copies wait only for the producing recording (`ReadMemory`, AstroHybrid series), and Result 3 shows
the waited tick holds only the writer. Nothing to gain for us. The player also still saw big stutters between pitches
in their build. What is left for us is the writer's own GPU time (above).
Result 7 (2026-12-24, Kyty 0055, `KYTY_CONSTANT_LOOPS`): still the same in `profiles/run-20261224-061321` (29 waits of
12.0-12.5 ms, four frames of 35-42 ms after each pitch). Timed alone (`work/scratch/avg/bench.cpp`), the atomics were not
the cost: the 64-pass summing loop was, with its vote and bounds checks. Loops of a constant number of passes now branch
without a vote and are unrolled: 15.8 -> 6.6 ns a workgroup, same sums.
In play (`profiles/run-20261224-091530`, the demo game; the run before was the full game, so only the wait compares):
12.1-12.4 -> 5.1-5.7 ms a frame, burst frames 27-37 ms (35-42 in the run before). What a burst frame holds now: ~21 ms
of command thread (2,083 draws, 14.4 ms of commits: twice a normal frame), then ~5 ms of this wait and ~7 ms of the
game's own code, one after the other, because the game waits in the middle of its frame. Part of the commit time was
image sets resolved again after every new texture (Kyty 0056, `docs/port-notes.md`).
Result 8 (2026-12-25): the value is the average colour of the field's own textures, and it is the same bits every time. Game
patch `field_average_*` stops measuring once it is known, so the submit, the wait and the read are gone after the first pitch
(`docs/port-notes.md`). What stays open here are the half-float arrays (`+0x186b695`) and the 64-byte copies (`+0x2230150`).

### Compute chains with an image stay ungrouped (~1.5 ms of CP a frame in the wide shot)
Status: Open
Found: 2026-12-09, menu `KYTY_DISPATCH_PROGRAM_STATS` (hybrid-run451) and wide-shot GPU ops (cap-20261209-162021)
Issue: dispatch grouping takes only programs without images. `cs:0x05d38a223b1daa65` (6 buffers, 1 image,
~4.5 workgroups) costs 7.1 µs of CP per dispatch and runs ~168 times a frame in the wide shot (~1.2 ms);
`cs:0x6aff9a78726acbd9` (16 buffers, 4 images) 8.3 µs, `cs:0xe8ccd8103dea7343` (1 image) 4.4 µs. Grouped
programs cost 0.3-1.1 µs a dispatch.
Proposed fix: let a group hold jobs whose image and sampler words are equal (key: program + T#/S# words), with
sampled (read-only) images only; bind the images once at the flush through the normal path; a job whose
images' memory meets a pending group's written spans records that group first (as a buffer read would).
Check first (`KYTY_BINDING_VLOG`) how often consecutive jobs of these programs share their image words.
Expected gain: up to ~1.5 ms of CP a frame in the wide shot, if the jobs share their images.
Measured 2026-12-22 (replay of a match with all players in view, `work/scratch/imgstat`): they do share them (every
repeat within a run had the same T#/S# words), but the gain is small. `6aff9a78` runs ~348 times a frame at 4.3 µs
(1.5 ms), in runs of only ~2.2 between two partial flushes; `05d38a22` ~96 times at 4.2 µs (0.4 ms). So ~190 + 49
dispatches a frame could join a predecessor, ~1 ms at most before the groups' own cost. Across the flushes,
the hair now goes ahead of the draws ("Fixed", dispatch ahead), which leaves less to join.

### Substitution screen: ~88 MB of images re-uploaded every frame
Status: Open, small now: since 2026-12-26 the screen runs at 60 fps with ~6 ms of GPU to spare ("Fixed", the stadium behind this screen)
Found: 2026-12-07, hybrid-run280 (`KYTY_TEXTURE_UPLOAD_STATS=1`), `docs/port-notes.md` 2026-12-07
Issue: images in one reused 20 MB block at `0x1388420000` hand their bytes back and forth every frame: the 16.7 MB
1920x1080 image (format 71) is copied into a buffer 3 times a frame (tiler downloads) and uploaded 3 times, the
8.8 MB one (format 22) 3 times, five smaller ones 1-2 times; all "buffer-written", ~3.2 GB/s, ~1.7 ms of GPU a
frame.
Proposed fix: trace who writes the range on that screen (a player run with `KYTY_HANG_TRACE=1` and
`KYTY_HANG_TRACE_CP_WATCH=0x1388420000:0x1900000`), then keep the bytes in the image (alias the buffer view, or
skip the download/upload round trip when the buffer write came from the image itself).
Expected gain: ~1.7 ms of GPU a frame on the substitution screen.
Progress 2026-12-09 (depth part done, `KYTY_DEPTH_CLEAR_DISCARD`, on in `hybrid-env.cmd`): the menu has the same
block (hybrid-run406 trace). Compute passes write scratch buffers there every frame, and the depth targets laid
over the same memory (1920x1080 8.8 MB, 768x768, 256x512) were re-uploaded from those bytes and then cleared by
their draw's load op. They are no longer uploaded: ~575 MB/s less in the menu, GPU busy -0.2 ms median and
-0.5 ms p95 (hybrid-run408-411), verify 0 mismatches. Left: the colour targets in the block (menu: the 4.7 MB
1920x1080 render target, once a frame; substitution screen: the 16.7 MB format-71 image), not proven fully
overwritten by their first draw. Substitution screen (player capture cap-20261209-130112 vs cap-20261208-010311):
image uploads 88.9 -> 60.1 MB a frame (8 depth uploads, 28.8 MB, skipped), GPU busy median 30.95 -> 29.78 ms,
emulator GPU segments 3.71 -> 2.94 ms; the frame stays at 33 ms (two vblanks: the GPU is still over 16.7 ms).
Left there: the tiler round trip, 5 uploads (58 MB) and 3 downloads (50 MB) a frame, unchanged.
Progress 2026-12-25 (`KYTY_ALIAS_LOG=1`): both batter close-ups do it too, once a frame: a 1920x1080 RGBA16F target owns 9 of its
16.6 MB, saves them and is rebuilt whole ("rebuild-own"). In the match 3-4 GB in 10 s at 75-85 s and 205-215 s of
`profiles/run-20261224-235843`.
Traced 2026-12-25 (`work/scratch/wb/t-own2`, two-batter recording): the hair and cloth compute passes write scratch over the block, then
three full-screen targets in it (RGBA16F at `0x1388c90000`, R16F at `0x1388420000` and `0x13888a0000`) are reloaded, each for a
non-indexed 3- or 6-vertex pass without depth whose scissor covers the target. **Not worth it for close-ups:** 0.24 ms of GPU a
frame with a stamp after every operation, and skipping all three gives nothing (`wb/ceil3.sh`, four pairs: 20.32 off, 20.45 ms
on, runs 0.6 apart; the command thread is the limit there). Still open only for the substitution screen, where the GPU is
the limit and 108 MB move a frame; no recording of it exists (F10 there first, then the same ceiling test). A proper rule needs proof
that the draw covers the target: a vertex shader that reads no memory places the same vertices every time, so one occlusion query
per shader, viewport and vertex count would do, with no blending, all channels written and no pixel discard.

### Draws refused at commit as "cert unclean" (~11 a frame)
Status: Open
Found: 2026-12-08, both player captures (`event.DrawPrepFallbackCertUnclean`, median 11-12 a frame)
Issue: draws whose prepared reads became GPU-dirty (or are owned by a GPU-written image) before the commit fall back
to the serial preparation on the CP (~6 µs each of program preparation).
Proposed fix: find which reads (`KYTY_HANG_TRACE=1` unclean.csv, reasons and callers) and whether the serial path
reads the same GPU-written bytes; if they are read-only resource descriptors written by the GPU once, a later
re-preparation on a worker could replace the CP's.
Expected gain: ~0.07 ms a frame (small; only worth it together with other draw-prep work).

## Fixed

### Substitution screen: the GPU is the limit (29 ms a frame), and page faults cost up to 3.5 ms
Status: Fixed (2026-12-26, game patches `pause_page_*`, `substitution_page_*`, `bullpen_page_*`; port notes)
Found: 2026-12-08, player captures cap-20261207-134931 and cap-20261208-010311
Issue: the pause menu's "Substitutions" and "Bullpen" pages cover the screen, but the game went on drawing the stadium behind them. Its other
full-screen pages hide it.
Evidence: 55 -> 60 fps, 1,578 -> ~450 draws, command thread 14.4 -> 4.4 ms a frame (matches `sub1`, `sub6`). Faults: 45 a frame, 0.85 ms
before the patch and 11, 0.38 ms after it; the 3.5 ms of December 8 were gone already.

### Clothes against the body: ~118 radial distance maps a frame in the wide view
Status: Fixed (2026-12-25, game patch `clothes_push_limit`; port notes). GPU -0.4 ms, command thread about -0.35 ms in medium frames
Found: 2026-12-25, `work/scratch/wb/t-progstats`, `wb/t-radial` (replays, 3 rounds): for each piece of clothing the game lists triangles
(`cs:f45b40c26feb4c20`), draws them into a 256x512 map (`vs:b48c8d3d`) and moves the cloth by it (`cs:05d38a22`)
Left: characters nearer than level 10 (batter, catcher, umpire) keep them; a limit of 6 gave nothing measurable

### The stadium's lighting is baked again after every play: ~1 s at ~47 fps
Status: Fixed (2026-12-25, game patches `bake_hour_near_*`; port notes). In a match 5 bakes for 35 moves of the clock, never more than
3 minutes behind; frames over 18.5 ms 1.1 %
Found: 2026-12-25, `profiles/run-20261225-041441`, `-035736`, `-020156` (`work/scratch/wb/bakeshare.py`, `steps.py`, `pitchprof.py`): the frames
with a step draw the whole stadium once more, +734 draws, +6.7 ms of command thread. 19-26 % of all frames over 18.5 ms
Left: a step's draws are the same number for every direction, they are not culled

### Spectators have the detail of a 4K picture (game patch)
Status: Fixed (2026-12-25, game patch `crowd_detail_follows_picture`; port notes). Crowd draws 2.02 -> 1.37 ms where they take over
1.5 ms (24 of 24 neighbouring pairs of a match that switched every second), nothing in the pitching view
Found: 2026-12-25, eboot 0x214a0b0: detail distances x zoom x min(1.35, picture width / 1920), so 1080p gets 1.5 times the PS5's detail
per pixel. With a long lens the third level (~7,000 triangles a person, the fourth has ~700) reaches the whole stand
Note: dropped earlier the same day for "no gain". That match compared the GPU's whole frame time over 20 switches, mostly in views
that draw the coarse models anyway. Compare the draws a change touches, in the views where they are large.

### Characters have the detail the PS5 picks for a 4K picture
Status: Fixed (2026-12-25, game patch `character_detail_1080p`; port notes). Match: frame -0.65 ms on average, GPU -0.4 to -0.5 ms,
lower at 19 of 22 switches; 105 sets of pictures and the player show no difference
Found: 2026-12-25, eboot 0x16764c0: the detail level comes from the share of the picture and does not know the resolution

### Game threads that wait for the GPU: data the CPU really reads
Status: Fixed (2026-12-25, Kyty 0067, AnyPS5 0007, game patch `body_grid_*`; port notes). Waits on the bodies' collision grids:
7.15 -> 0 ms a frame. The frame rate hardly changes (-0.2 ms, within the noise): the waits were on job threads
Found: 2026-12-24, `slow-faults.csv` of `profiles/run-20261224-164005`: 8,567 waits, 23 s over all threads, about 17 of them on
these grids (rva 0x186b695 and 0x186b6cb)

### A new render target uploads the old bytes of its memory
Status: Fixed (2026-12-25, Kyty 0064, `KYTY_DEPTH_REUSE_DISCARD`; port notes). It was the older picture in a depth target's memory,
saved before the clear; an 8 MB save now takes 0.6 ms instead of 3.2, and none is made under a cleared target. Match
`profiles/run-20261225-004341`: the first pitch's 75.8 MiB save takes 1.45 ms, the 89 ms frame is gone
Found: 2026-12-24, 102.6 s of `profiles/run-20261224-175156` (85 ms) and 89.5 s of `run-20261224-235843` (89 ms)

### Every GPU write scans the list of known fills
Status: Fixed (2026-12-24, Kyty 0062, `cache/knownFills.h`; port notes). Menu: 89 -> 1 us of command thread a frame
(`work/scratch/fillcost.py`); `known_fills_tests`: 1.66 million random checks against the old list
Found: 2026-12-24, command-thread samples of `profiles/run-20261224-164005` (`work/scratch/cpfn.py`)
Issue: `BufferCache::ForgetKnownFills` ran for every GPU write and write fault, took a lock and compared the range with up to 64
and more remembered fills one by one: 426 us of command thread a frame in this match, 120 and 198 in the two before.

### Hidden hair costs as much as visible hair
Status: Fixed (2026-12-23, Kyty 0047, `KYTY_HIDDEN_VERTICES=1`; port notes). The player confirmed picture and speed in
several matches the same day
Found: 2026-12-22, close-up recordings `rec-20261222-121106` (two batters) and `-121127` (one batter), draw counters of
`KYTY_GPU_OP_DRAW_STATS=1`
Issue: every hair piece (~70 a frame) is drawn twice in a row with the same vertices: `vs:3e6732f6|ps:b67213ab` (depth,
alpha to coverage), then `vs:017a9ce4|ps:a0fbcda2` (shaded, EQUAL): 8.7 million vertices and 3 ms for ~20,000 pixels.
Result: the depth draw notes which triangle each sample shows, and the shaded draw draws only those: 3.0 -> 0.5 ms. Frame
22.80 -> 21.44 ms (two batters) and 19.67 -> 18.99 ms (one), wide shot unchanged.
It was dropped twice before (marks made by the depth draw's pixel shader, with the vertices leaving early or with index
lists: 0 to +0.3 ms). Those marks come before the depth test, so covered hair was marked too.

### No complete "compiling shaders" step at game start
Status: Fixed (2026-12-23, Kyty 0043, `KYTY_SHADER_STEP`, `KYTY_PIPELINE_JOURNAL_RETARGET`, `KYTY_DISPATCH_GROUP_ASYNC`;
port notes)
Found: 2026-12-23, `run-hybrid/logs/stdout.log`
Issue: of 4,121 recorded pipelines only 475 were rebuilt at start, grouped compute variants were recorded nowhere (cloth:
~0.84 s on every start, ~7 s the first time, on the command thread), and nothing waited for any of it.
Result: the game waits behind a progress screen, ~3 s on a normal start and ~40 s after an update; nothing recorded is
compiled in play. This entry first blamed changed shader code for the lost records; it was their older binding layouts.

### Dispatch grouping's hazard index and the GPU-write tick map cost ~5 % of the CP
Status: Fixed (2026-12-23, Kyty 0040 and `KYTY_DISPATCH_GROUP_INDEX=bucket`, `KYTY_GPU_WRITE_LOG=1`; port notes)
Found: 2026-12-09, CP sampler, menu (hybrid-run527)
Issue: every grouped dispatch searched and re-sorted range lists (`RangeMaxMap`, ~1.05 ms a frame in the wide shot,
`KYTY_DISPATCH_GROUP_STATS=1`), and every buffer the GPU writes made or moved a `std::map` node (`WriteTickMap`, 4-5 %
of the CP there).
Result: the 64 KiB bucket index built on December 15 but never switched on, and flat arrays for the write times. With
smaller overheads removed too, wide-shot replay: CP 15.5 -> 14.0 ms, frame 19.35 -> 18.06 ms.
Note: `KYTY_CP_REPEAT_TRACE` turns off the sequencer and with it grouping: never combine it with these measurements.

### Graphics shaders read each constant through a pointer with its own check
Status: Fixed (2026-12-23, `KYTY_TABLE_BUFFERS=0` in `tools/hybrid-env.cmd`; port notes)
Found: 2026-12-23, SPIR-V census of the hot programs (`docs/frame-analysis.md`)
Issue: with buffer tables every `S_BUFFER_LOAD` word is a 32-bit load through a 64-bit pointer behind its own range
check: 1,299 in the skin pixel shader `3e3a3b17`, 1,608 in the hair one `a0fbcda2`. NVIDIA reads uniform buffers for
almost nothing.
Result: tables for buffers off, so constant-only buffers are uniform buffers again: close-ups 24.3 -> 23.3 and 20.95 ->
19.85 ms a frame, wide shot 21.0 -> 19.9 ms with the CP at 16.8 -> 16.0 ms, menu GPU 8.3 -> 7.65 ms. What the tables
once saved on the CP (December 9-12) is no longer there.

### Hair: build every piece before the draws, in memory of its own ("dispatch ahead")
Status: Fixed (2026-12-22, Kyty patch 0035 `KYTY_DISPATCH_AHEAD`, on in `tools/hybrid-env.cmd`; port notes)
Found: 2026-12-22, F12 captures of crowds: hair ~9-10 ms of a GPU-limited frame with its draws, shadows and waits. The
game builds ~150 pieces a frame one at a time in shared scratch, with a flush around each draw.
Fix: a command buffer submitted before each recording builds the pieces side by side in private memory; draws read those.
Evidence: match recording, 5 alternating pairs on the release build: frame 27.9 -> 22.8 ms (median), 30.5 -> 25.0
(p95), GPU 22.8 -> 17.1 ms. Verify: 34,745 pieces compared, no mismatch.
It was dropped earlier the same day as slower (dugout, 23.7 -> 28-36 ms) and wrong, with the reason "the cost is the
shader, not the order". That reason was wrong: several programs fill one piece, only some of them went ahead, and the
draw read a private copy with holes. The hair then covered the screen as huge triangles, which was both the glitch the
player saw and the lost time.

### First use of a pipeline costs up to ~200 ms on the command thread, even from the driver cache
Status: Fixed (2026-12-15, Kyty patch 0016 `KYTY_PIPELINE_HOLD`, on in `tools/hybrid-env.cmd`, commit 4606e8d)
Found: 2026-12-15, `run-hybrid/profiles/run-20261215-204107`: hitch at 149.09 s (233 ms, commit +226 ms), 91 of
299 CP samples in `nvoglv64.dll` under `CreatePipelineInternal <- PipelineCache::GetGraphicsPipelineImpl <- draw
<- DrawPrep::Engine::Commit`; 31.6 s hitch (358 ms) has the same stack. Log at exit: 354 new pipelines, all
driver-cache hits, probes 346 ms in total.
Issue: the pipeline journal replay only filled the driver cache (skipped 1,533 known keys, destroyed what it built),
so each draw's first pipeline was created on the command thread from the driver cache: ~1 ms, one ~200 ms.
Fix: the replay builds and keeps the pipelines by content key; the first creation takes the held object.
Evidence: menu smoke runs (`docs/port-notes.md`, "Held pipelines"): command-thread driver probes 303 (125 ms) ->
27 (3.8 ms, compute only), 442 pipelines held in 0.2-0.4 s of background work, private memory unchanged. Player's
match 2026-12-15 22:16 (normal launcher, log at exit): 428 held pipelines taken, 18 creations found none held; the
CP's driver probes for the whole match 32 new pipelines, 4.2 ms in total (profile run before: 354, 346 ms). The
player saw a steadier 60 fps in the menu.

### Six draw-prep workers oversubscribe the 6-core CPU
Status: Fixed (2026-12-11, `KYTY_DRAW_PREP_WORKERS=3` in `tools/hybrid-env.cmd`, commit "perf: three draw-prep
workers by default")
Found: 2026-12-11, menu smoke runs (hybrid-run568 vs run570)
Issue: the Kyty threads plus the game's use ~6.4 cores of the 6-core / 12-thread CPU; six spinning draw-prep workers
share cores through SMT with the command thread, sequencer and recorder.
Evidence: menu, two alternating rounds (hybrid-run574 to run581, game frame median / p95 ms): 6 workers
16.77 / 19.64 and 16.78 / 19.29; 4 workers 16.73 / 19.61 and 16.69 / 18.81; 3 workers 16.68 / 18.57 and
16.68 / 18.80; 2 workers 16.87 / 19.52 and 17.03 / 19.97. Present p99 17.1-17.3 ms with 3, 33 ms with 6.
Gameplay frame times from separate runs vary with the scene more than with the setting (runs 582-585: p95 22.7
and 26.9 with 6, 26.1 and 20.9 with 3), so gameplay was compared per draw instead (captures cap-20261211-161730
and cap-20261211-161905, tutorial pitch, idle). With 3 workers, a draw commits in 5.22 µs (6 workers: 5.65 µs).
The command thread waits 0.28 ms longer a frame for a prepared draw (0.62 vs 0.34 ms). Net: about 0.4 ms less
command-thread time a frame.

## Dropped

### Fetch the next draws' data into the command thread's cache early
Status: Dropped (2026-12-27)
Found: 2026-12-27: in heavy views a draw waits ~20 more times for memory than in a replay. An earlier test (no gain) had a quiet cache
Result: hints one to three draws ahead for the prepared draw, its lists, the buffer memo and the image sets, crowd view with `PRESSURE=128:2`, one
round of 11 s each: 15.5-16.1 ms with any of them, 15.5 without. The memo's own switch (`KYTY_CP_BINDING_MEMO_PREFETCH`): 15.7 against 15.4 (2 rounds).
Other windows of prepared draws (a slot has 19 KB): 8, 16, 32 slots alike, 128 the same, 256 +1 ms, 1,024 +5 ms (32 is what we use).
Why dropped: the waits are spread over too many places. Code: `work/scratch/crowd/dropped-prefetch-counters.patch`.

### Leave out the morphs of small figures (game patch)
Status: Dropped (2026-12-27)
Found: 2026-12-27: the "Fancam" view at the end of an inning (`work/scratch/far/vr256-prof` 424.3-426.8 s, 45 fps) has 5,000-6,000 morph jobs a frame
Why dropped: the ceiling is nothing. Two recordings with every such job left out, two rounds each: command thread 12.05 -> 12.44 ms (wide shot) and
10.45 -> 10.09 (after a hit). Runs and batches (Kyty 0001, 0041) already made them cheap.

### One draw for several parts of a player (game patch and renderer)
Status: Dropped (2026-12-26)
Found: 2026-12-26: the slow second after a camera cut has 1,700-2,700 draws, many of them the parts of figures, one draw each.
Built: the game's loop over a figure's parts (0x17d0090) looked ahead, and one draw covered the next parts when only their index range and
first vertex differed; a marker in front of it told Kyty the ranges. Kept in `work/scratch/join/dropped/`.
Result (match `jd3`, pictures right, 59.8 fps): 5 joined parts a frame in play, 2-9 in the heaviest frames (1,650-2,000 draws), 157 at
best (one second of the introduction).
Why dropped: a figure's visible parts nearly all have their own streams, morphs, buffers or materials. An earlier count of 127 a frame (up
to 645) was wrong: the loop's mask of visible groups counts from the TOP bit of each word (`notb` before `btq`, 0x17d0122), and the first
versions read it from the bottom, so they joined parts the game hides and hid visible ones (grey infield, missing legs and arms).
Lesson: look at the pictures before believing a count, and check a rewritten game function against the original with its feature off.

### A filter in front of the list of GPU writes ("who wrote this last")
Status: Dropped (2026-12-26)
Found: 2026-12-26: each hair job asks twice for every input (`WriteTickLog::MaxTick`), 0.40 ms a frame in `rec-20261225-192834`
Why dropped: 0.055 ms in a match, since small players' hair runs fewer jobs now. A filter would save about half of that and make every
write dearer.

### One or two processor cores the game's own threads keep off, for our helper threads
Status: Dropped (2026-12-25)
Found: 2026-12-25: a heavy frame of 1,741 draws costs the command thread 3.9 µs a draw in a replay and 4.9 in a match, and it waits 0.9 ms
instead of 0.1 for prepared draws (`work/scratch/smt/livegap.py`). The game's threads do not run in a replay.
Result: switched from outside in a running match (`smt/placeab.py`, process default CPU sets; helpers on every core but the command
thread's). First match, two cores: -2.8 ms in heavy frames. Second match, three times the frames, random order: +0.3 +-0.4 ms.
Why dropped: the first was chance. What stays of the difference is shared cache and memory, not cores.

### Stray stores of the game wait for the end of a render pass
Status: Dropped (2026-12-25)
Found: 2026-12-25: after a hit ~37 small stores a frame hit pages the GPU owns (Kyty 0051 carries them out), and each ended the pass
Result: built (`work/scratch/smt/late-stores.patch`): the copy waits for the pass's end or the next point that orders it (list start, passed
wait). 90 % of them no longer ended a pass. Two matches: no change of the command thread or GPU time beyond chance (+-0.6 to 0.9 ms).
Why dropped: these frames wait for the command thread, not for the GPU, and nothing measurable was gained for ~110 lines.

### Kyty's memory in 64 KB pages (own allocator for kyty_gpu.dll)
Status: Dropped (2026-12-25)
Found: 2026-12-25, samples of the command thread in a match (`work/scratch/smt/loads.py`, `lines.py`): loads are 22 % of the instructions near
them, but 63 % of the samples stop right behind one, spread over ~100 source lines (buffer memo, image records, tables).
Result: `MEM_64K_PAGES` needs no privilege, and a chain of reads over 32 MB gets faster (8.5 -> 4.7 ns, `pg.cpp`). With all of the
DLL's `operator new` memory (527 MB) in such pages the command thread is as fast as before: wide shot 13.21 -> 13.11 ms, batter 7.15 ->
7.39 (3 alternating rounds, `work/scratch/smt/heapab`; code kept in `work/scratch/smt/pageheap/`).
Why dropped: no gain. So the reads wait for the level 2 and 3 caches, not for page tables: only fewer or denser reads help.
Again 2026-12-27 with the shared cache busy as in a match (`PRESSURE=128:2`, crowd view, 3 rounds): 15.4-16.1 ms against 15.6-15.9. No gain either.

### Textures finer than a 1080p picture needs
Status: Dropped (2026-12-25)
Found: 2026-12-25, while looking for work the game sizes for 4K (character detail was one: see "Fixed").
Result: none of the game's 65-73 samplers has a mip bias, so textures already follow the size of the picture. A test build
that moved every mipmapped sampler one step coarser, or capped anisotropy at 4 (only 4 samplers ask for 8), gained nothing:
GPU 20.81 -> 20.72 / 21.25 ms (batter close-up), 10.65 -> 10.64 / 10.66 ms (after a hit), 3 alternating rounds
(`work/scratch/wb/t-sampler`).
Why dropped: there is nothing to win. The switch was removed again.

### Merge the 740 grass draws of the pitching view (game patch)
Status: Dropped (2026-12-25)
Found: 2026-12-25, demo match with a log of who sends each draw (`work/scratch/hybrid-run-callers1`): 71 % of all indexed draws in
the pitching view are the game's 3D grass, one draw per tile, at most 900 (0x219dc10 -> 0x219de40 -> 0x21a45c0). Older notes
called this program (`vs:fbe3d141`) the crowd.
Result: with none of them sent (`KYTY_SKIP_DRAWS`, `rec-20261225-014905`, 3 alternating rounds) the command thread needs 5.0
instead of 6.9 ms and 2.1 ms less in draws. `KYTY_LEAVE_OUT` drops a draw late and had said 0.6 ms of draw commits.
Why dropped: that view already runs at 60 fps with ~5 ms to spare, the slow seconds are elsewhere, and merging would save only
a part of it. Each tile has its own matrix and constants, so it would also need another vertex shader.

### Raise the game's own size limit for small meshes (game patch)
Status: Dropped (2026-12-25)
Found: 2026-12-25, the game skips scene meshes smaller on screen than 0.0005 (about half a pixel; 0x21d6fc1 sets it, 0x21d7f7b
tests it), and the view after a hit (`rec-20261225-022540`) has 250 draws a frame that leave nothing and 311 that leave next to
nothing. Never sending them (`KYTY_SKIP_DRAWS`) saves 1.3 ms of 13.8 for the empty ones, 3.3 ms for both; 0.3 and 0.8 ms of 6.9
in the pitching view; 0.7 ms of 13.7 in the batter close-up for either.
Result: matched mesh by mesh (`work/scratch/prc/stadium.py`). The stadium is one model of 679 pieces, 450 of them drawn, 160 of
those empty. The empty ones are not small: median size 0.78, the visible ones 0.51. They are long rings of seats and structure
that go around the camera or stand behind others.
Why dropped: no limit separates the two. The small draws are mostly parts of players.

### Leave out draws that show little: small player parts, shadows of the people in the bullpen (game patch)
Status: Dropped (2026-12-25)
Found: 2026-12-25, `rec-20261225-022540`: of 1,694 indexed draws a frame about 470 go to the shadow map, ~147 of them for the
low-detail figures (bullpen, one outfielder); 311 draws of the picture cover 64 samples or fewer.
Result: finished pictures (1280x720) with and without them (`work/scratch/wb/shpics.sh`); two full pictures differ in 56 pixels
by at most 5 levels. Without the empty draws: 136 pixels, at most 5, so nothing. Without the figures' shadows: 388 pixels by
more than 8 (they get brighter). Without the small draws too: 3,028 pixels by more than 8; runners lose faces and arms.
Why dropped: only the empty draws can go unseen, 1.3 ms at most in that view. A closer off-screen test in the game would catch
109 of the ~250 (~0.5 ms, by share), the rest needs a test for what is hidden, which shows objects late when the view moves.
The shadow draws of one figure cannot be joined either: each part counts its vertices from its own start and has its own constants.

### Skip a draw's texture checks while no image changed anywhere
Status: Dropped (2026-12-24)
Found: 2026-12-24, 2,000-draw frames: each draw compares ~20 textures' change counters (~0.56 ms a frame in the match)
Proposed fix: one global change count; a texture set used again while it stands still needs no check at all.
Result: counted before building. Uses of a set since whose last use no image had changed: 0.1-0.4 %. Without a change of
the kind that matters for finding the image (created, freed, written by the CPU): 4.5 % in the wide shot, 13-14 % in the
close-ups, 1.7 % in the menu.
Why dropped: something changes between nearly any two uses. A gain needs fewer or cheaper checks per texture, not a
global answer.

### Mark a texture as used once a frame instead of once a submission
Status: Dropped (2026-12-24)
Found: 2026-12-24, "touches" in the "ImageSets 10s" line: the clock behind "used last" moves ~47 times a frame
Result: built as a switch. Marks 411,921 -> 382,118 and 224,670 -> 193,211 per 10 s; frames 17.44 -> 17.21 ms (wide shot)
and 17.92 -> 18.00 ms (two batters), four alternating rounds; menu 55.6 against 55.4 fps.
Why dropped: inside the spread. The submission tick moves as often and asks for most of the marks anyway. Code removed.

### Other ways to keep our threads off the command thread's core
Status: Dropped (2026-12-24)
Result: `KYTY_CPU_RESERVE` off, `cp` and `cp+recorder` under equal load from other programs: 22.0-23.0 ms, no order. With
the PC otherwise idle the command thread needs 12.6 ms with its own core and 14.3 without (one run each), so `cp` stays.

### Device-wide image flags and the driver's bounds checks
Status: Dropped (2026-12-23)
Found: 2026-12-23, `image.cpp` (`ImageCreateFlags`, `ImageUsageFlags`), `vulkanWindow.cpp`
Issue: every colour image is created mutable without a format list and with storage usage, depth with feedback-loop
usage, and `robustBufferAccess2`/`robustImageAccess2` are on for every shader. General advice says such flags can turn
off compression or add work at barriers; the main target is 1920x1080 RGBA16F with 4 samples.
Result: each left out in turn (a test switch, since removed), 2 alternating rounds, medians. Two batters 21.45 ms: not
mutable 21.43, no storage usage 22.55 (slower), no feedback usage 21.39, no robustness 21.42. Wide shot 16.8 ms:
17.1, 17.3, 17.0, 17.0.
Why dropped: nothing to gain on the RTX 3060 Ti. It agrees with the limits measured before: colour, depth and video
memory are not what the GPU waits for, so the depth format (D32S8, which NVIDIA calls not optimal) was not tried.

### Relax the float rules every translated shader declares
Status: Dropped (2026-12-23)
Found: 2026-12-23, SPIR-V of the skin shader `ps:3e3a3b17`
Issue: every module declares `SignedZeroInfNanPreserve 32` and `DenormPreserve 16`, which forbid the driver some
simplifications.
Result: left out of every module on the way to the driver (a test switch, since removed), 3 alternating rounds, medians.
Two batters 21.46 ms; 21.46 without the first; 21.24 without both. One batter 18.98; 18.96; 18.79. Wide shot 17.15;
17.12; 16.97 (inside its spread).
Why dropped: at most 0.2 ms, and the picture needs the rules. Without the first an eye turned black (seen by the player
in two runs) and a sleeve changed; without both, hair strands stretch across the screen in every frame. With the rules
on, 158 pictures over a minute showed no stretched strand.

### Hair (and cloth) on the GPU's asynchronous compute queue
Status: Dropped (2026-12-23)
Issue: compute and draws run one after another on one queue; the game submits nothing to the compute queues.
Proposed fix: submit the hair prologue (dispatch ahead) to the compute-only queue family, with semaphores.
Result: built as a probe and measured, overlapped replays: 26.44/26.64/26.93 ms without, 27.16/27.13/27.92 ms with it,
results equal. Both sides wait on memory, and each frame's first piece waits ~18 ms for skinning on the graphics queue.
Cloth on that queue lost the device both times (cause unknown). Reverted.

### Vertex programs ask before every load and output whether their lane runs
Status: Dropped (2026-12-24)
Found: 2026-12-23, SPIR-V of the 150 vertex programs in the recordings' cache: each builds a mask of its wave's first n
lanes and tests the lane's own bit of it around every load and output. Every lane that runs is in that mask, so the
answer is always yes.
Result: folded in the translator (only the per-lane question, the mask stays for programs that loop over lanes). The crowd
program went from 14,812 to 11,724 SPIR-V words and from 112 to 42 branch instructions, pictures as the installed build.
Frame medians of 3 alternating rounds: one batter 18.23 -> 18.13 ms, two batters 20.67 -> 20.55 (inside its spread), wide
shot 17.04 -> 17.04. Stamped: the one-batter crowd 2.95 -> 2.84 ms; the two-batter crowd and the hair passes unchanged.
Kyty's own `KYTY_FOLD_LANE_MASKS=1` alone: 18.31 -> 18.30 ms.
Why dropped: at most 0.1 ms in one scene. The driver already handles the test almost for free, so fewer branches in SPIR-V
do not predict GPU time. Code removed.

### Crowd as mesh programs, like the hair strips
Status: Dropped (2026-12-23)
Found: 2026-12-23, `vs:7cb55c88` and its shadow draw: ~6,000 people from 193 mesh parts, 5.3-5.7 M triangles a frame,
of which only ~30 % face the camera and touch a sample. That looked like the hair case (Kyty 0050).
Result: built for indexed, instanced draws (index lists cut into groups of 32 vertices / ~30 triangles, the draw's own
vertex program inside a mesh program) and measured on one batter. Picture equal to the installed build's; frame 18.30 ->
18.58 ms, the draws 2.87 -> 3.19 ms (stamped).
Why dropped: the crowd waits for its vertex program, not for the fixed path around it. Built up step by step (stamped,
vertex pipeline / mesh): nearly empty programs 1.18 / 0.35 ms, with the vertex program 1.88 / 1.81, the whole draw 2.87 /
3.19. The program runs ~6 M times, and inside a mesh program it costs more than the fixed path it saves; normals, colours
and texture coordinates alone are ~0.77 ms. The best form imaginable gains ~0.2 ms. Code removed.

### Crowd draws: skip the texture loops, or draw their depth first
Status: Dropped (2026-12-22)
Found: 2026-12-22, close-up recordings `rec-20261222-121106` and `-121127`: `vs:7cb55c88|ps:cf88ed5a`, 2.6 / 3.2 ms a
frame. Nsight's hottest lines are two loops that handle one texture key at a time, which NVIDIA does not need.
Why dropped: an experiment without both loops (no safety proof, so the ceiling) took the big draw from 2.87 to 2.75 ms
and the frame from 27.1 to 26.8 and 31.7 to 31.5 ms (4 alternating pairs each, `work/scratch/wfp-a`, `wfp-b`). A depth
pass first: the draw has 5.5 M triangles, ~1 ms to draw once more (0.2 ms per million, from its shadow draws), to save
about as much hidden shading. The cost is the content: more triangles than shaded pixels (4.4 M left after clipping,
4.2 M pixel shader runs).

### Table-mode buffer reads: entry reloads and missing read-only declaration
Status: Dropped (2026-12-16)
Found: 2026-12-16, SPIR-V of fs 0xf75e82d8 (`tools/spvtool.cpp`, `work/scratch/prog-f75e82d8100e2987`)
Issue: with `KYTY_TABLE_BUFFERS`, every buffer access reloads its table entry (address low/high, bytes; 821 entry
loads for 294 data loads in that shader), and the physical-pointer blocks lose the NonWritable that
`KYTY_READONLY_BUFFERS` gave descriptor buffers.
Proposed fix: load the entries once at function entry; a NonWritable block for programs that write no buffer.
Result: built and measured, menu A/B alternating (preload-off/on-1..4, table-A/B-1..4): GPU busy 11.35/11.34 ->
11.07/11.25 ms with the preload alone, 9.11/9.18 -> 9.14/9.13 ms with both. The NVIDIA compiler already merges the
repeated loads; SPIR-V 20.6k -> 13.6k instructions changed nothing on the GPU. Reverted.

### Sequencer and recorder threads spin most of their time (~1.5 cores)
Status: Dropped (2026-12-10)
Found: 2026-12-10, wide-shot capture cap-20261210-130914 (`thread-samples*.csv`, release DLL)
Issue: CpSequencer uses 19.1 and the CP recorder 17.3 of 20 CPU-seconds, ~57 % and ~65 % of their samples in
`Sequencer::WaitSlow` and `Ring::WaitPublished`.
Proposed fix: spin briefly, then block (shorter spin limits).
Why dropped: menu A/B, alternating runs (hybrid-run530/532 defaults, 531/533 with `KYTY_CP_SEQ_SPIN_US=10
KYTY_CP_RECORDER_SPIN_US=5 KYTY_DRAW_PREP_SPIN_US=2 KYTY_DRAW_PREP_COLD_SPIN_US=1`), last 40 s: process CPU
6.27 / 6.52 vs 6.19 / 6.28 cores (no real saving: parked threads wake often), game frame p95 18.4 / 18.6 vs
20.0 / 19.7 ms, double-vblank frames 8 / 12 vs 67 / 45. Spinning is what keeps the hand-offs fast; the threads go
away only with the command-processor rework's recorders (`docs/command-processor-rework.md`).
Again 2026-12-27 with a full processor (wide replay beside 5 / 7 busy threads, `work/scratch/vram/loadrep.sh`): command thread 14.4 / 15.0 ms,
with 5 us spins 14.8 / 14.9.
