# Frame recording and replay

Record a few frames of a heavy scene once, then play exactly those frames through any `kyty_gpu.dll` with the game
closed. A change to the command thread can then be measured in a minute, on the same scene every time, without the
player. The idea comes from vodka's offline replays (`docs/command-processor-rework.md`, "What vodka adds").

Code: Kyty `src/graphics/guest_gpu/frameReplay.{h,cpp}` (recorder and player, patch 0034), `tools/kyty_replay.cpp`
(the process that plays), `tools/replay.sh`, `tools/replay_compare.py`, `tools/replay_info.py`.

**Recordings hold game memory. They stay in `work/recordings/` (untracked) and are never uploaded or released.**

## Use

1. The player starts `run-hybrid/play-record.cmd`, holds the scene and presses **F10**. One beep: recording starts and
   the game stands still for several seconds (longer in a match than in the menu). Two beeps: done, 8 frames are in
   `work/recordings/rec-<date>-<time>/`. An F12 capture of the same scene right before F10 gives the live times to
   compare with. Free disk needed while recording: the guest's mapped memory + 4 GiB; the menu's folder takes 4.7 GB.
2. `tools/build_kyty_replay.cmd` once (builds `work/tools/kyty_replay.exe`).
3. `bash tools/replay.sh work/scratch/<name> work/recordings/<rec> [VAR=value ...]` plays it for `SECONDS_` (30)
   seconds with the switches of `hybrid-env.cmd`. `DLL=<path>` picks another build. `CAPTURE=0` leaves the F12-style
   capture out (for timing runs; with it, `capture/` has the CP categories of `cp-frames.csv`).
4. `py -3 -I tools/replay_compare.py A=<dir>,<dir> B=<dir>,<dir>` compares two sides frame by frame and prints the
   noise next to the difference. Alternate the sides (A B A B).

For a tool that launches a program itself (Nsight): `kyty_replay.exe <kyty_gpu.dll> <rec> <file>`, started in
`run-hybrid/`, takes the switches from a file of `NAME=value` lines.

`py -3 -I tools/replay_info.py <rec>` lists what each recorded frame holds. Never play while the game runs, and close
other GPU programs.

## How it works

- **Start.** A recording starts at a frame boundary (`sceAgcSuspendPoint`): the next graphics submission resets the
  queue's registers, so no register state has to be saved. It saves every mapped guest page, the game executable's
  image (command buffers point into it), the memory mappings, the shader table and the video output ports. GPU-written
  buffers are written back to guest memory first, then every image only the GPU holds (a match lights its stadium
  with images made while loading: 245 images, 909 MiB in the first good match recording). stdout names the refused
  ones: multisampled targets, images that share memory with a newer one, and some small mipmapped textures.
- **Each frame.** Submissions are stored in order. Before the first submission after a pause, all guest pages are
  hashed and the bytes that changed are stored; the game is stopped meanwhile (about half a second a frame).
- **Playing.** Guest addresses are host addresses, so the player starts itself again as a suspended process and
  reserves the recorded ranges before Windows can use them. It maps everything where it was, writes the changed bytes
  through the same mappings the game used (Kyty's page protection sees them, as in the game), submits the same
  commands, and waits for the command thread and the GPU after each burst. After the last frame it puts back the
  changed bytes and every page the GPU or Kyty itself wrote (Kyty 0065), and starts again: every pass begins with the
  recorded memory. The first two frames of a pass upload it again (command thread 7 -> 11 ms; frames 3 to 7 within 3 %).
  `KYTY_REPLAY_REWIND=0` leaves the GPU's bytes, as before: for timing, when the recording plays right that way.
- **Who wrote a changed byte.** The recorder notes Kyty's own writes as they happen (Kyty 0065): bytes that still hold
  what Kyty wrote are its readbacks and go to guest memory only, where the GPU holds newer ones; all others are the
  game's and reach the GPU. **Recordings from before 2026-12-25 do not know it.** There a run that lies wholly in bytes
  the GPU owns counts as a readback (Kyty 0051; written as the game's, each made the player wait for the GPU, up to 5 ms
  a frame no game waited). That is wrong where the game reuses frame memory a compute program wrote: an indirect draw
  keeps a matrix as its index count, and the GPU hangs. `KYTY_REPLAY_GPU_BYTES=0` takes them all as the game's: needed
  for `rec-20261225-022540`, and to compare pictures with old recordings.
- **Like a live game that the GPU limits.** `KYTY_REPLAY_OVERLAP=1` lets the GPU run one frame behind (Kyty 0039).
  Without it each frame waits for its GPU work, so the replay adds up what a live frame overlaps: the wide shot reads
  about 1.5 ms (5-6 fps) slower with any build. Numbers with and without it do not compare.
- **Looking at it.** `KYTY_REPLAY_STEP_MS=900` keeps each frame on screen and prints which one it is.
  `RENDERDOC_PASS=<n>` (`replay.sh`) writes a RenderDoc capture of pass n to `run-hybrid/_RenderDoc`. Check the
  picture of every new recording before using its numbers.

## What it can and cannot tell

Good for: the command thread's time and its counts (draw commit, dispatches, batches, holds, binding lookups), and
checks that need the same input twice.

Not the game's frame rate:

- The game's own threads do not run, so the command thread has the caches and cores to itself. In the menu its work is
  about 15-20 % cheaper than live. Compare replay with replay, never replay with a live capture.
- **An idea against cache misses** needs `PRESSURE=128:2` (`replay.sh`): `tools/cache_pressure.cpp` runs beside the replay and
  keeps the shared cache as busy as a match does. Crowd view: 3.2 us a draw alone, 3.8-4.3 with it, 4.5 in a match. The control
  is `PRESSURE=1:2`, the same processor time without the memory (3.4).
- The player waits for the GPU after every burst. How the CPU and the GPU overlap in the game is not reproduced.
- Images the GPU drew in the last frame are not undone when the frames start again, and refused images hold what the
  guest memory held. Neither showed in the match recording; GPU time is only roughly right.
- A replay that hangs the GPU: `KYTY_INDIRECT_VALIDATE=2` names indirect draws with impossible counts and leaves them
  out; `KYTY_GPU_BREADCRUMBS=1` names the draw the GPU did not finish.
- The first frames of every pass start with an empty GPU, so with `KYTY_REPLAY_OVERLAP=1` they show the CPU's time, not
  the GPU's. For a GPU change take the last three frames of each pass; the median over all frames once read 16.1 ms
  where the settled frames took 17.3.
- The player writes the game's bytes and records commands one after the other (2-8 ms + the CP). The game does them at
  the same time, so a scene can be CPU-limited in the replay and not in the game.
- Looped frames repeat, so costs of things seen for the first time (new shaders, new buffers, uploads) show less.
- Memory mapped or unmapped while recording is not followed (`info.txt` says so when it happened).

A gain in the replay still needs one live before/after in a match before it is called proven.

