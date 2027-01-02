# Port notes — boot progress and open problems

Newest first. Evidence lives in `work/scratch/runN/` (not tracked); each entry says which run.

## 2026-12-31 – With DLSS or FSR the last ballpark stood behind a menu page, and a created club's cap had marks (Kyty 0104, 0105)

Same PC as in the entry below (Radeon RX 9070 XT, 2560x1440), 0.1.2 with FSR 4.1.2 at its native size.

**The ballpark: what was wrong.** A page of the menus that draws no 3D scene was right before a game. After one it showed the last ballpark
behind its menu, and was right again as soon as the upscaler was off.

**Why.** `UpscalerComposite` puts the last upscaled scene in place of the scene image whenever a draw reads that image. Such a page clears the
same image and reads it, so it got the last frame of the game instead of what it had just cleared. By the code this goes for DLSS as well.

**The change (Kyty 0104).** The upscaled picture stands in only as long as nothing has been written into the scene image since (`ContentSerial`).

**The cap: what was wrong.** Close-ups showed dark marks on the brim. In the uniform that the game had drawn and saved
(`download0/ARENAUNIFORMS/HOME/GENERATEDUNIFORM.BIN`) the last 699,136 of the 1,399,040 bytes of the cap's normal map were zero, the brim among
them. That the marks come from there is inferred; they are gone since those bytes arrive.

**Why.** With `KYTY_AUTO_IMAGE_READBACK=1` the CPU got nothing at all of an image that another one had been written over in part.

**The change (Kyty 0105).** It gets what the image still owns. The log says "recorded in part" for it.

**Tests.** `texture_cache_auto_readback_of_the_rest` is new: it fails on the old code and passes on the new one. 15 other image and buffer
tests end the same with both. In the game, with a library that GitHub built from 0.1.2 and these two patches: the page has its own
background right after a game, the brims are clean in close-ups of two clubs, no crash in the seven logged sessions since, 55 to 60 fps. Not run with DLSS.

## 2026-12-30 – A created club's logo was missing in play, and old text stood behind a menu page (AnyPS5 0012)

Both were found on a Radeon RX 9070 XT (Ryzen 5 9600X, Windows 11, FastballX 0.1.0 with a newer Kyty library) and a local server on that PC, because the club
and the page belong to a mode this build does not offer. The causes are not special to it: the game saves every uniform it draws itself
this way, and every page shares the one 3D scene.

**The logo: what was wrong.** The club's logo was right in the menus and missing on the scoreboard, in the lineups, the score bug and the
pause menu. Before a game the program draws the logo in six sizes, packs them with its own compute programs and saves them from the CPU
as `download0/ARENAUNIFORMS/<HOME, AWAY>/LOGO*.TEX`. All twelve files held no picture.

**Why, in two steps.**

- Kyty keeps pictures that the GPU has written on the GPU, so the memory the game saved was empty. Listing the sizes in
  `KYTY_READBACK_SIZES` filled three of the twelve: that copy reaches the game's memory once the GPU is done, and `KYTY_EOP_AHEAD` tells the
  game before that. `KYTY_AUTO_IMAGE_READBACK=1` (Kyty 0027) watches the memory instead, and the first read waits for the picture. With it
  the generated uniform was complete (140 of 141 pieces of 256 KB not empty), the logos still not.
- The logos are written to their file straight from the watched memory. Windows does not raise a fault for a `WriteFile` from protected
  memory, it refuses it, so only the 448 bytes of the header arrived. AnyPS5 prepares such a read (`GuestArenaPrepareHostRead`), but only
  its own graphics driver listens there, not Kyty.

**The change.** `KYTY_AUTO_IMAGE_READBACK=1` in `tools/hybrid-env.cmd`, and AnyPS5 0012: before guest memory is written to a file, a byte of
each page that is still protected is read, which raises the fault the watch waits for.

**The text: what was wrong.** The legal text of the game's start stood behind a page of the menus that draws no 3D scene.

**Why.** It was still in the 3D scene (2560x1440, RGBA16F, 4 samples), which the page puts under its menu. The game does clear the scene,
through its CMASK metadata alone, and Kyty carries that out for a multisampled picture only with `KYTY_CMASK_MSAA=1`. Found with a Vulkan
layer that wrote down every draw of a frame with its pictures. `KYTY_CLEAR_TRACE=1` then named the clear:
`CMASK cleared meta=0x148e380000+0x9000 data=0x1487300000+0x7080000 2560x1440`.

**The change.** `KYTY_CMASK_MSAA=1` in `tools/hybrid-env.cmd`.

**Tests.** A file written from memory that is protected until it is read has 448 bytes with the old library and 65,984 with the new one
(a test program under Wine). In the game: all twelve logo files have their picture, and the logo shows in all four places; the text is gone.
Averages of the logged minutes with a match on the same PC, not the same scenes: 58.3, 56.2 and 57.1 fps with the readback alone, 58.2, 55.1,
59.6, 60.0 and 60.0 with both. Not run on NVIDIA or Intel, and not measured in alternating rounds.

## 2026-12-30 – The players' own motion for DLSS, FSR and frame generation (Kyty 0103)

**What was missing.** The upscalers and generators got the camera's motion only, so a moving player left ghosts, seen in frame generation close
up. How it works now, what counts as moving and how a piece is found again: [upscalers.md](upscalers.md#the-players-own-motion).

**Found on the way** (a census of the scene's draws over four frames, `work/scratch/mv-census-*`, `mv-eq-*`):

- The draws whose vertices the GPU made are the players and nothing else but the roof's flags: 60-130 a frame. Each player has buffers of
  their own, at another address each frame, and the order of the draws changes: pairing by order would swap players.
- Every body binds 31,811 vertices, also far away with 5,000 indices. Sized by that, 14 players overflowed the buffer and the batters
  close up were the ones dropped. The range comes from the list of indices, read once per list.
- Object constants are 128 bytes: view-projection times world, then the world matrix. The first half changes with the camera, the second only
  when the object moves.

**Proof.** The upscaler's mask compares the depth the motion leads to with last frame's. Two batters (rec 20261222-121106): without the players'
motion a walking leg, both arms and the bat are lit, with it only the ground their edges uncovered (`mv7-mask-20261222-121106.png`).
FSR at the full size against the same frames without an upscaler: where the two differ (7-12 % of the batter's box) the error falls from
8.4-11.4 to 7.0-7.9 of 255 (`mv5-fsr1`, `mv5-fsr0`, `mv5-ref`).

**What it costs.** Heaviest recording, 322 moving pieces: command thread +0.14 ms of 11.7 (2 x 2 replays), GPU +0.08 ms in the upscaler's passes and
nothing in the players' draws (op timers, 8 captures each). In a match with DLSS Quality and no frame limit, switched every 2 s in random order
(`mv-live2`, 60 switches): +0.07 ms a frame of 11.3, GPU no difference. About 40 MiB of video memory. Nothing with DLSS, FSR and frame generation off.

**With frame generation.** DLSS: 2.00 pictures for each frame of the game through a match, none failed (`mv-fg2`). FSR's froze the game, see the
next entry; not from this change (`fz4-off`: the same with `KYTY_UPSCALER_PLAYERS=0` from the start).

**Trap.** A replay with a DLL from `work/kyty-gpu` ran without any upscaler, and "cost" nothing, because `nvngx_dlss.dll` was not beside it. Look for
"Upscaler: made for" in the log before believing such a number.

## 2026-12-30 – FSR frame generation freezes the picture on NVIDIA: off there (Kyty 0103, open)

**What happens** (RTX 3060 Ti, driver 610.88, Windows' GPU scheduling on). With FSR frame generation the picture stops for good, the sound goes
on. Stacks of 11 frozen matches (`work/scratch/fz*`, `fp*`, `fq2`, by `cdb` from outside): AMD's presenter thread is inside the driver's
present, in `NtDxgkSubmitPresentToHwQueue`, and holds a lock of the driver. The present thread waits for it in AMD's library without a time
limit, and the command thread sooner or later needs that lock (an image, a view, its destruction).

| Tried | Frozen |
|---|---|
| Frames as they become ready, immediate present mode: FSR or DLSS as the upscaler, limit 60 or none, `KYTY_UPSCALER_PLAYERS=0`, without GPU timing, `ASTROHYBRID_FSRFG_ASYNC=0`, AMD's three queues from the compute family | 8 of 8, most within a minute |
| The same with AMD's swapchain in mailbox | 3 of 3 |
| Frames on the vblanks' even beat, mailbox or FIFO | 1 of 5, after two minutes |

So the even beat makes it rare and nothing tried removes it. It is built in (`videoOut.cpp`, `PresenterMode` in `fsr.cpp`), and FSR frame
generation cannot be chosen on NVIDIA cards; the menu says why. `KYTY_FSRFG_NVIDIA=1` allows it, to go on looking. Not tried: Windows' GPU
scheduling off (the call it hangs in belongs to it), Radeon and Intel cards, another driver.

**Why the first test missed it.** `bl1` ran for three minutes, but `blend_live.py` was copying the window 80 times a second. That, most likely, keeps
Windows from showing the game's pictures directly. Test a presentation path without anything that looks at the window.

**Also.** With AMD's queues in another family than the game's (Intel), the interpolation runs on the game queue when it is switched on in the menu
too; before, only with `ASTROHYBRID_FSRFG=1`. Not tried on such a card.

## 2026-12-30 – DLSS, FSR and frame generation (Kyty 0102, game patches `dof_*`, `crowd_detail_*`)

What it is and how it goes through a frame: [upscalers.md](upscalers.md). What went wrong on the way, each found in a match on the RTX
3060 Ti (evidence in `work/scratch/up-*`, `fl*`, `bl*`, `dlssg1`):

| Seen | Cause | Now |
|---|---|---|
| Stutter when the mode changed: 9 s at 23 fps | The upscalers' memory came on top of a full card | The old size goes first, the caches leave room; every switch stays above 70 fps |
| 0.75 s hitch at the first DLSS | NVIDIA's library loads that long | It loads on a thread of its own; 51 ms |
| Blur in blocks, stairs around players, soft faces | The game blurred the small scene before the upscale, with steps of the wrong width | The upscale comes first; focus map and blur at full size |
| Stairs on the far chalk lines at Ultra performance | Not found. The field's layers did not move with the jitter and now do, which changed nothing here | Open; clean from Quality on |
| Spectators with less detail | Our own crowd patch went by the scene's width | By the finished picture's: factor 0.675 at 1280x720 as at 1920x1080, read from the game's memory |
| FSR noisy and shaking, at native size too | The mask took everything for moved (a ratio compared with a distance) | 1.71 -> 0.16 of 255 from frame to frame in a still view; DLSS 0.11-0.16 |
| DLSS frame generation showed both shots at a camera cut | The reset in its constants was not enough | Off for that one frame |
| Old pictures over and over at 3x | The MFG Unlocker refuses more than 2x on RTX 30 in Vulkan games, every generated frame failed | 2x is the most there; a generator that keeps failing is switched off |

**What it gives.** One match, five rounds of 14 s in changing order, no frame limit (`up-cmp1`): off 94 fps, DLSS Quality 94, FSR 3.1 Quality
104; GPU 9.7, 9.3 and 8.4 ms a frame. DLSS costs this card nearly what the smaller scene saves. With the limit at 60 (`up-cmp60`) all three hold
59.8-59.9 with one or two frames of 37-66 ms a minute in each, off included; not traced. DLSS frame generation with the MFG Unlocker 1.8.2: 599
frames of the game, 1,192 shown.

**Not tried:** Radeon cards and with them FSR 4, RTX 40 and 50, more than 2x.

## 2026-12-29 – RTX 50 graphics cards: the game stopped at the title screen (Kyty 0101)

**What was wrong.** On a player's RTX 5090 (Ryzen 7 9800X3D, Windows 11, FastballX 0.1.1) no start got past the title screen. With driver
591.86 a pipeline there never finished building. With 621.47 the device was lost, a write to address 0. With
`KYTY_DEVICE_FAULT_DIAGNOSTICS=1` the same driver names the cause instead, and the pipeline fails (`shaders.cpp`, `createComputePipelines`):

    error   : Entry function 'main_35' uses too much constant data (0x13d00 bytes, 0x10000 max)
    NVVM compilation failed: 3

**Why.** Where the registers do not go to workgroup memory (`KYTY_INDEXED_VGPRS`), a relative move has a case for each register it can reach
(`KYTY_MOVREL_WRITE_SWITCH`, `KYTY_MOVREL_READ_CASES`). The driver most likely keeps the jump tables of the cases as constant data, and a
program may have 64 KB of it. The log does not name the program. Three have read cases (`KYTY_MOVREL_READ_CASES_LOG=1`): cs
`b90542dcd1436f20`, `f7c13e41bbf5bd08` and `a0fbcda2387f356d`. The size is the same with `KYTY_INDEXED_VGPR_WINDOW=0`. `b90542dcd1436f20`
is the likely one: it has LDS operations, so it never gets the register file, and it runs first at the title.

**The change.** On RTX 50 both switches are off unless their variable asks for them (`=1`), as on AMD since Kyty 0095: a compare and a select
for each register. Every other card gets the same shaders as before. The log names the form ("Kyty relative moves on RTX 50").

**Tests.** The same PC with 0.1.1 and both variables at 0, which gives the same shaders: past the title and through eight minutes with a game
at Yankee Stadium, no driver error. The next start without them stopped at the title again. Six of its eight one-minute averages were
above 55 fps; the lowest, 38 fps, fell in the first minutes, with an empty shader cache. The patch itself has only been compiled, and has not run on an RTX 50
card. That the module without cases is the one that both switches off give is what `CheckMoveRelHostCases` checks (Kyty 0095).

## 2026-12-29 – Speed profile retrained after Kyty 0089-0100; what 0099 and 0100 do on an NVIDIA card

`tools/train_kyty_pgo.sh`: the six recordings in `work/recordings/`, then an unattended match (20 pitches). Three builds on the RTX 3060 Ti,
three replays each in changing order (`work/scratch/pgo1229`), command thread a frame:

| scene | 0098, old profile | 0100, old profile | 0100, new profile | spread of the runs |
|---|---:|---:|---:|---|
| `20261227-101947` | 9.81 ms | 9.92 ms | 9.80 ms | 0.05-0.19 ms |
| pitcher close up (`20261226-112130`) | 7.35 ms | 7.30 ms | 7.26 ms | 0.02-0.10 ms |

With the old profile 0099 and 0100 looked 0.11-0.14 ms slower in the first scene (seen in an earlier pair of runs too) and not in the
second. With the new one neither scene is slower than before them. The differences are about as large as the spread: no more than that can
be said, and a gain from the retraining itself is not proven.

**0099 and 0100 on NVIDIA** (`work/scratch/prs`). The SPIR-V of the 290 shaders of two match scenes is the same byte for byte; in the program
cache only the numbers of the opcodes behind the new one moved. `--pipelines-ahead-only`, `--movrel-only` and the pipeline tests pass. The
whole test program ends as before, at `CpCommitDccGuest` after 98 checks. A replay with empty caches and `KYTY_PIPELINE_AHEAD=1` ran without
errors. The arrays of 0099 cannot run here: they need a wave of 64 to be one subgroup, and NVIDIA's are 32.

## 2026-12-29 – AMD graphics cards: new pipelines are built ahead, side by side (Kyty 0100)

**What was wrong.** A first launch with empty caches on a Radeon RX 9070 XT (Ryzen 5 9600X) stood still for a minute in all, 40 s of it at
new pipelines: the command thread built the ones it came to one after another. It did so without optimization
(`KYTY_PIPELINE_FAST_FIRST`), and two threads in the background built them again with it. That is made for a driver whose unoptimized
builds are quick. AMD's are not: the 314 of that launch took 40.1 s, their optimized builds 49.5 s.

**The change (`KYTY_PIPELINE_AHEAD`, on for AMD).** Each pipeline is built once, optimized, and as early as possible.

- **One builder with half of the processor's threads** (3 to 8, `KYTY_PIPELINE_AHEAD_THREADS`), off the command thread's core. It takes the
  place of fast-first, and `KYTY_PIPELINE_SKIP` builds with it.
- **Draw preparation asks for what it sees coming** in its window of 32 commands (`KYTY_PIPELINE_PREFETCH`), now for the pipelines of
  dispatches as well (`PipelineCache::PrefetchComputePipeline`).
- **The command thread never waits in the builder's queue.** What no thread has begun it builds itself (`PipelineCompileQueue::Steal`). It
  waits only for a build under way, also for one of the start step (`KYTY_SHADER_STEP`), which it used to begin a second time.

| First launch, empty caches | before | with 0100 |
|---|---:|---:|
| Pipelines built (before: 314 at the command thread, 211 for skipped draws) | 525 | 533 |
| Command thread standing at them | 40.1 s | 23.4 s |
| of it graphics / compute | 27.6 / 12.6 s | 12.0 / 11.4 s |
| Draws left out until their pipeline was there | 28,090 | 5,204 |
| Frames over 100 ms, together | 60.3 s | 34.3 s |
| at the title / the uniform selection / loading the game | 13.4 / 17.9 / 22.8 s | 5.8 / 9.7 / 14.3 s |

The second run also had Kyty 0096. The title is its doing: about 8 s of the first run's 13.4 were the translator. In play both runs held
60 fps (median 16.68 ms), and a normal start has nothing to build (2 ms of waiting in 20 minutes).

**What is left.** The longest wait is the cloth program (cs `17052baf522a6f1b`), 4.4 s in AMD's compiler: it is wanted as soon as it is
seen. Only a list made ahead helps there (`docs/shader-startup.md`). A window of 128 commands instead of 32 would see more coming, but it
costs the command thread time in every frame (`docs/parallel-commit.md`).

**Found on the way.** Without fast-first, `KYTY_PIPELINE_SKIP` and `KYTY_PIPELINE_PREFETCH` each built the pipeline of a skippable draw. And
the prefetch at a draw asks for the pixel program with texture statistics, also when the draw takes the plain one. Neither happens with
`KYTY_PIPELINE_AHEAD`. Without it everything is as before.

**Tests.** New in `shader_recompiler_compute_tests`: `--pipelines-ahead-only` (300 programs that three threads ask for in any order while a
fourth takes them, and 96 dispatches through the command processor: every pipeline is built once, every dispatch stores its own number).
`PipelineCompileQueueTests` and `PipelineFastFirstTests` cover the taking back and the switch. The 138 other GPU checks end as before on
Mesa's CPU driver, with the switch on and off. No NVIDIA card has been tried: `KYTY_PIPELINE_AHEAD=1` turns it on there, in place of
fast-first.

## 2026-12-29 – AMD graphics cards: the uniforms take a fifth of the time (Kyty 0099)

**What was wrong.** A cloth step (cs `17052baf522a6f1b`, 18 groups), which moves the uniforms, took 0.6 ms on a Radeon RX 9070 XT, against
68 µs on the RTX 3060 Ti. At the uniform selection that is ten steps a frame, 6 of the 13 ms of GPU work.

**Why.** Its 162 `V_MOVRELS` and 21 `V_MOVRELD` are a compare and a select for each register they can reach (Kyty 0095), because the
register file that NVIDIA cards get (Kyty 0042) does not fit AMD's 32 KB of workgroup memory.

**The change (`KYTY_MOVREL_ARRAYS`, on for AMD).** AMD's compiler turns an array of 16 values in a function, read or written at a uniform
index, into its own `v_movrels` and `v_movreld`: the instructions the console runs. A larger array goes to memory, and so do arrays of 16
when more than four of them live on. So a relative move fills one array for each block of 16 registers it can reach, moves by the index in
each, and takes the block that the index names.

- **The program is there twice**, as in the window form of Kyty 0042 (`BuildWindowRerun`). In the first copy a move reaches only the array
  it belongs to. A wave with an index beyond it writes no memory and runs the second copy with all its lanes, where moves reach every
  register with selects.
- **Where an array ends** the program does not say. `RegisterArrayEnds` takes it from the registers the moves start from (here v0, v24, v48
  and v72). A wrong guess costs speed, not correctness.
- **The index goes through `OpGroupNonUniformBroadcastFirst`** (new IR opcode `RelativeIndex`). LLVM could otherwise see that it is one of a
  few constants, make a choice of pointers of it, and leave the array in memory.
- **For which programs.** Compute programs whose wave is a host subgroup and that make no relative move after a memory write:
  `17052baf522a6f1b` and `f7c13e41bbf5bd08`. `b90542dcd1436f20` moves registers after LDS operations and keeps its selects, as three pixel
  programs do.

| RX 9070 XT, F12 at the uniform selection, a player on the screen | 0095 | 0099 |
|---|---:|---:|
| A cloth step (median of 120 and 240) | 616 µs | 122 µs |
| cs `f7c13e41bbf5bd08`, four dispatches a frame together | 0.89 ms | 0.66 ms |
| GPU work of a frame | 13.3 ms | 7.2 ms |

The card ran at the same clock: two programs that did not change took 200 and 201 µs (cs `72b7c147cb9e3c99`) and 42 µs both times (cs
`e2b0a639ae0b6a49`). While batting or pitching a step took 116 µs and a frame 10.8 ms.

**What it costs.** AMD's offline compiler (RGA 2.14, gfx1201) needs 11.8 s for the cloth program, as before, and 6.3 s instead of 2.1 for the
other one. On that PC, with empty caches, the command thread waited 4.1 s for the seven compute programs of the title, this one among them.

**Tests.** About an hour of play in seven sessions on that PC with this patch in the library: 60 fps, and the uniforms look right. The 622
shaders recorded there: on AMD only these two programs change, and what an NVIDIA card gets is the same byte for byte. 24 made-up programs
that move registers by random indices, inside and beyond their arrays, give the same results as the cases on Mesa's CPU driver. New in
`shader_recompiler_compute_tests`: `CheckMoveRelArrays` (`--movrel-codegen-only`, needs no graphics card). The program's 138 other GPU checks
end as before on that driver. No NVIDIA card has been tried, nor another AMD one: for an RX 7900 (gfx1100) the offline compiler makes the
same indexed moves, RX 6000 cards have not been looked at.

**The hang in the entry of Kyty 0097** came with this patch in the library. Nothing points to it: the loops of its two programs run by values
that no relative move touches. In the 42 minutes of play since then, with Kyty 0097 as well, there was none. If an AMD card hangs,
`KYTY_MOVREL_ARRAYS=0` rules this patch out.

**Found on the way, not changed.** The second copy of Kyty 0042's window form starts with only the noted lanes on. A program that sets EXEC
to -1 turns the others on again, and they write what they read from the wrong registers: 8 of 12 made-up programs gave other results on
Mesa's CPU driver, none when EXEC came back from a saved copy. The cloth program saves it, so the game does not meet this.

## 2026-12-29 – Menus ran too fast above 60 fps: a held direction repeated by frames (game patches `menu_repeat_*`)

**What was wrong.** With the frame-rate limit above 60, holding a direction ran through a menu up to four times too fast. The game repeats a
held d-pad or stick direction by counting frames in its pad update (0x18a0120): 20 frames until the first repeat, then one every 2.
Fastball had the same on the Switch (its commit `8bb7285`) and holds the countdowns back in its controller code.

**The change.** Here the game's own code is patched: a frame takes a step of the countdowns only when 1/60 s has gone by for it, by the frame
timer's measured step. Only while the limit is above 60 or off (the byte of `frame_unlock_*`); at 60 and below the code counts as shipped.
What each instruction does is in `patches/01.018.000.toml`.

| Held direction | first repeat | then |
|---|---:|---:|
| as shipped, 60 fps | 367 ms | 20 a second |
| as shipped, 120 / 240 fps | 183 / 92 ms | 40 / 80 a second |
| patched, 60 to 400 fps | 367-383 ms | 20 a second |
| patched, frames of 60 to 240 fps mixed | 373 ms | 20 a second |

**Tests.** The table is the game's own code, run outside the game with a made-up pad record (`work/scratch/menu-repeat/test_menu_repeat.py`). With the
limit at 60 or below it repeats at the same frames as shipped. Not yet tried in the game. With the limit above 60 and fewer than 60
fps, a repeat is slower than at 60, as shipped.

## 2026-12-28 – The game overwrote a frame's data before it was copied (Kyty 0097, 0098)

**What was wrong.** With `KYTY_EOP_AHEAD` (Kyty 0001, 2026-12-05) the game hears of a frame's end as soon as the command thread has
gone through the frame, and fills the frame's memory anew. Not all of it was copied by then: the command thread leaves uploads to the
upload DMA's worker, small constant buffers to the recorder thread (`KYTY_STREAM_COPY_DEFER`) and texture bytes to host workers. A copy
that was still waiting took the bytes of a later frame. The code is the same for every graphics card.

**Seen as.** Twenty minutes on a Radeon RX 9070 XT, the fix off and on every 15 s (`KYTY_EOP_AHEAD_COPIES`, live), counted by Kyty 0098:

| | off | on |
|---|---:|---:|
| Copies still to be made when the game heard of the frame's end | 55 | 0 |
| Of them overwritten before they were made | 12 | 0 |
| In play: frame time, median / p95 / p99 | 16.68 / 17.06 / 17.27 ms | 16.68 / 17.06 / 17.32 ms |
| In play: frames over 20 ms | 85 of 31,101 | 76 of 31,460 |
| In play: command thread, a frame | 5.48 ms | 5.54 ms |

The 12 came in two moments, 2 and 10 uploads. Nine of the 10 are pages of the double-buffered frame heaps (`0x2_0af6_8000` to
`0x2_0afe_8000`, `0x13_8641_8000` to `0x13_8642_c000`; see `docs/command-processor-rework.md`), which the game had begun to fill for
the frame after next. That was seconds after a ball was put in play.

At such a moment the card of that PC had hung the same day: "Kick event queue did not respond for 210 ms", then a lost device, for
which `VK_EXT_device_fault` gave no address. The hair program cs `af6fd29828468902` had just run for the first time in that session. It
takes the bounds of its loops straight from a constant buffer, so one wrong word is up to four billion rounds. That this was the cause
is likely, not proven.

**Why it was missed.** The code said that every queued copy goes first. `StreamCopyDefer::NoteGuestWrite` does that only for copies
that overlap the label it is called for (for all of them only with `KYTY_UPLOAD_DMA_WRITE_DRAIN=labels`; the preset is 1).

**The fix (0097).** Before it writes the label and raises the interrupt, the command thread waits until the copies of the frame's data
are made (`CommandScheduler::WaitHostCopies`): for the recorder to replay the frame's commands, then for what the frame's batches need
of the upload DMA and the host workers (`SubmitDependency`). It waits neither for the driver nor for a present that holds the queue
until the screen is ready. In twelve minutes with the fix on, first launch included, that took 11 to 35 ms in 3,600 frames; the
longest wait was 11.8 ms. `KYTY_EOP_AHEAD_COPIES=0` (live) leaves it out, for comparisons.

**The count (0098, diagnostics).** `KYTY_STREAM_DEFER_CHECK=1` counts apart what is copied after the game heard of the frame's end, also
the upload DMA's host copies. It keeps the command thread's bytes in ordinary memory now: reading them back from the stream ring, in the
card's memory, cost 14 µs a copy and made a match run at 25 to 60 ms a frame. Most changes it finds are the game's own way: it
updates some small buffers in place every frame, while the frame before is still drawn (2026-12-21, Kyty 0025).

**Tests.** New in `shader_recompiler_compute_tests`: `CheckEopAheadHostCopies` (`--eop-ahead-only`). It plays the game's part and
overwrites a constant as soon as it sees the frame's label, while the recorder is held for 20 ms. Without the fix 4 to 7 of 8 frames
store the next frame's constant, with it none (Mesa's CPU driver). With `KYTY_STREAM_DEFER_CHECK=1` the count has to match. The label of
one more frame has to come while the queue is taken, as by a present. The upload DMA's copies are not in it: that driver has no
transfer queue. The program's 138 other GPU checks end as before there. No NVIDIA card has been tried.

## 2026-12-28 – Large shaders are translated in a fraction of the time (Kyty 0096)

**What was slow.** Kyty translates every shader on the processor: all of them at the start after an update that changes the translator
("Compiling shaders"), and each new one in play, where the game stands still for it. A few large programs took seconds each.

**Why.** Two steps whose work grows much faster than the program:

- **The control flow graph** (`ShaderCFG.cpp`). The blocks that dominate a block were found by intersecting whole sets until nothing
  changed. Sorted sets were searched from front to back. And behind every loop header that got a block of its own, all analyses
  started over.
- **`ExecSelectElimination.cpp`.** One map held the verdicts for all pairs of an instruction and a condition, a million in a large
  program, and each pass filled it anew.

**The change.** Dominators come from the algorithm of Cooper, Harvey and Kennedy, sorted sets are searched by halves, and all loop
headers get their block at once, with one analysis behind the last. Each condition has a small table of its own, and what one pass
found to be observed stays so in the next: a later pass assumes less, so it can only find more of it. The shaders that come out are the
same.

| | before | after |
|---|---:|---:|
| cs `b90542dcd1436f20`, as an NVIDIA card gets it | 3.1 s | 0.3 s |
| cs `f7c13e41bbf5bd08`, as an NVIDIA card gets it | 2.8 s | 0.3 s |
| the 622 shaders recorded on a PC with an RX 9070 XT, as an NVIDIA card gets them | 49.2 s | 15.9 s |
| the same 622, as that card gets them | 55.5 s | 33.9 s |
| in the game there: "Compiling shaders" after an update (Ryzen 5 9600X, 11 threads) | 12.0 s | 2.5 s |
| in the game there, empty caches: the two standstills at the title | 5.2 + 7.8 s | 2.5 + 2.9 s |

The first four lines are one thread on another PC, with nothing but this patch between the two; the sums are medians of three
alternating rounds. The two in the game are one start each, with libraries that GitHub built and that also differ in other patches for
AMD cards. What is left of the standstills at the title is AMD's own compiler.

**Checks.** The modules are the same byte for byte: 757 as an NVIDIA card gets them (135 of them grouped variants) and 920 as an
AMD card gets them, with and without Kyty 0095. 200,000 random graphs gave the same analyses and the same structure as before. New in
`shaderCfgTests.cpp`: `TestControlFlowAnalyses` holds dominators, post-dominators and loop bodies of 600 programs with random jumps against
their definitions. Two sessions on the RX 9070 XT, 21 minutes, without an error in the logs. No NVIDIA card has been tried
in play.

## 2026-12-28 – Text entry: the game waited for ever for a keyboard nobody showed (AnyPS5 0011)

**What was wrong.** Editing a name in the player editor hid the menu and left the game waiting: no key or button did anything, at
60 fps, until the window was closed. The last screen in the log was `Keyboard->Keyboard`.

**Why.** The game opens the console's keyboard with `sceImeDialogInit` and asks `sceImeDialogGetStatus` until it has ended. AnyPS5
has the whole keyboard, but its GPU driver draws it and its window feeds it. In the hybrid both are Kyty's: of all shipped libraries
only `libSceIme` and its backend contain `ImePublishInput`, `ImePublishPad` and `ImeReadKeyboardView`, and nothing calls them.

**The fix.** With `APS5_GPU_ENGINE=kyty` the dialog opens a text box of its own, in the look of the settings menu.

- **Characters.** The game sends a filter with each request (guest `0x140c0`) that writes X for what a field does not take. The box
  asks it beforehand: name fields take letters, accents, space and `' , - .`, no digits, which have no picture on the jersey.
- **Focus.** SDL drops a pad's input while another window has the focus, so the game must get the focus back when the box closes;
  otherwise the controller is dead until a click.
- **GDI+ stays started.** MinGW's `StringFormat::GenericTypographic` keeps an object that does not outlive `GdiplusShutdown`: with a
  shutdown after each box the second one crashed. Idle it costs 0.8 MB and no processor time.

**Tests.** `tests/CharacterRule.cpp` (AnyPS5's tests), and a program that plays the game's part against the built library: confirm,
cancel, abort, length, characters, paste, another program in front, minimized, focus back.

## 2026-12-28 – AMD graphics cards: minutes of standing still at the first uniforms (Kyty 0095)

**What was wrong.** On a Radeon RX 9070 XT (Ryzen 5 9600X, Windows 11, Adrenalin 26.12.1) the picture stood still for about three minutes the first time
the uniforms were chosen: AMD's shader compiler was at work on the cloth program (cs `17052baf522a6f1b`), which takes about 7 s on NVIDIA. At the next
start "Compiling shaders" waited its 60 s without progress and gave up on it.

**Why.** On NVIDIA the registers this program indexes sit in workgroup memory (Kyty 0042). That takes 40 KB and AMD gives a workgroup 32, so there every
relative move still has a case for each register it can reach (`KYTY_MOVREL_WRITE_SWITCH`, `KYTY_MOVREL_READ_CASES`): 29,415 blocks, most of them empty.

**The change.** On AMD both switches are off unless their variable asks for them (`=1`): a relative move is a compare and a select for each register again,
3,585 blocks. Every other card gets the same shaders as before. The log names the form AMD gets ("Kyty relative moves on AMD").

| | Cases | Selects |
|---|---:|---:|
| RX 9070 XT: all compute pipelines of the start, nearly all of it this program | 177 s | 22 s |
| RX 9070 XT: a cloth step on the GPU (18 groups, median of 11,000 each) | 603 µs | 488 µs |
| RX 9070 XT: a dispatch of cs `f7c13e41bbf5bd08` (median of 24 and 48) | 171 µs | 158 µs |
| AMD's offline compiler (RGA 2.14, gfx1201), `17052baf522a6f1b` | 314 s, 5.0 GB | 11.5 s, 0.5 GB |
| the same compiler, `f7c13e41bbf5bd08` | 23.3 s | 2.1 s |
| the same compiler, `b90542dcd1436f20` | 19.3 s | 3.0 s |

The cloth steps were timed in one run: a Vulkan layer held the pipeline in both forms and changed between them every 250 ms.

**Tests.** A match with the library that GitHub built from this patch: 59 to 60 fps. The uniforms looked right in play. The 622 shaders recorded on
that PC, through the recompiler both ways: 611 are the same byte for byte, the other 11 (six programs) are valid SPIR-V. Twelve made-up programs that
move registers by random indices, inside and beyond the registers, give the same results both ways on Mesa's CPU driver. New in
`shader_recompiler_compute_tests`: `CheckMoveRelHostCases` (`--movrel-codegen-only`, needs no graphics card). No NVIDIA card has been tried.

**Still open on AMD.** The step itself: 0.25 ms at the card's full clock, against 68 µs on the RTX 3060 Ti with the registers in workgroup memory.

## 2026-12-27 – The players' download: what its first real installs showed

The release zip was unpacked to a folder with accents and spaces, installed (11.5 s, `mlb26.exe` identical to the development one),
given a converted Switch save and played by the scripted pad: first-run setup, batting practice in Chase Field at 60 fps with an empty
shader cache, main menu, the Switch save's Road to the Show at its date. Closing the window ends the game with code 0.

- **Stripped libraries.** `strip` made two of AnyPS5's 416 libraries unloadable (`libSceHttp2`, `libSceLibreSsl`; error 193, seen as exit
  code 0xC0000135 at a random point of the log, which lags behind). `nid_patcher` appends `.nidimp` behind their debug sections; without
  those the addresses have a hole. `tools/make_release.py` asks Windows' loader about every file and keeps such a one whole.
- **Intel processors.** The game has 23 `insertq` (SSE4A), which Intel processors do not have. The setup now relinks with `--to-intel` unless
  the processor is an AMD Zen: 92 places converted, the rest being reciprocal estimates that differ between the makers. That form
  was played on the AMD development PC; an Intel PC has not been tested.
- **Patches in git.** `core.autocrlf` had changed the CR LF lines inside Kyty patches 0001 and 0058 when they were committed: a fresh
  clone got two source files with other line endings. `.gitattributes` keeps patches as they are; both queues, taken from git, now give
  exactly the checkouts.

## 2026-12-27 – Xbox button icons while a pad with Xbox labels plays (Kyty 0093)

**Where the buttons are.** Text holds codes (`^b0^`), each a cell of one 1024x1024 BC7 sheet, `symbols` in `PS5/UI/ART/FONTS/FONTS.TEX`. The play HUD, the
training modes and the menus draw one 128x128 texture per button (`button_x`, `button_l1`, ...), the same bytes in every pack. `controller_ps4dualshock` and
13 stills beside the control settings show a DualSense. 28 textures, 76 copies. The game holds no Xbox art and no switch for it. The tutorial films are left alone.

**The change.** After an upload from guest memory the texture cache copies blocks of `xbox-buttons.pack` over a texture it knows by checksum. The dump and guest memory
stay as they are. When the choice changes (settings menu, launcher, another pad), the known textures are uploaded again. `tools/button_icons/make_pack.py` draws the icons after
Fastball's prompts and writes the pack; nothing of the game is in it.

**Cost.** Of 3,510 textures of a known size in the UI packs, 79 are read whole; for the others 256 bytes decide. Before that check a whole texture was read each time: about 0.15 ms of the
command thread in a match recording. With it, the pack on against off in the same DLL (6 pairs of 35 s, frame replay): -0.003 ms of 7.2 ms, pairs between -0.22 and +0.19 ms.

**Seen in play:** the pitch list with either set, changed in the settings menu during a match.

## 2026-12-27 – The wide view of the crowd: why a draw costs more in a match (Kyty 0091)

**The question.** The same view costs the command thread 21 ms in a match and 13-15 in a replay, a draw 4.5 us instead of 3.2.

**The answer.** Mostly the shared cache. A small program that reads and writes memory beside the replay (`PRESSURE=128:2`,
`tools/cache_pressure.cpp`) brings a draw to 3.8-4.3 us; the same two threads inside their own caches to 3.4. The waits are spread over
~60 places. Nothing tried against them gained anything, now that it can be judged (FINDINGS.md, "Dropped").

**Two costs only a match had**, found by comparing the time per function:

- The check before a texture is built ahead (Kyty 0060) wrote the "last used" stamps that resting textures leave out (Kyty 0076),
  for all ~8,000 image sets each time. They matter only when another texture at that place looks unused. 0.55 ms -> 0.01 ms a frame
  in the heavy views. The same for textures the game has freed.
- The F12 capture's record of who marked a page (a map of up to a million ranges) was also written in normal play, and took 0.5 ms a frame here in
  profiled matches. Now only with `KYTY_CAPTURE_MARKS=1`.

| Unattended match | `catch1` (before) | `lines1` | `rel129` (release build) |
|---|---|---|---|
| length, fps | 1,300 s, 59.9 | 990 s, 60.0 | 990 s, 59.9 |
| frame time: median, 95th, 99th percentile | 16.7, 16.91, 17.18 | 16.71, 17.00, 17.12 | 16.69, 16.90, 17.14 |
| frames over 33 ms, longest | 8, 56 ms | 4, 162 ms | 2, 36 ms |
| command thread's work at 1,100-1,300 draws | 7.48 ms | 7.51 | 7.49 |

The views differ, so the frame times only show that nothing got worse. The view of 2,350 draws did not come in the last two.

## 2026-12-27 – AMD graphics cards: the game died within two minutes of its start (Kyty 0094)

**What was wrong.** On a Radeon RX 9070 XT (Ryzen 5 9600X, Windows 11, Adrenalin 26.11.2 and 26.12.1) release 0.1.0 crashed in 9 of 9 runs,
40 to 120 s after the start: `0xc0000005` on Thread_Gpu inside `amdvlk64.dll`, in `vkCreateGraphicsPipelines`.

**Why.** The pixel shader of a pass that only writes depth samples a multisampled image. Kyty's emitter had no case for that and wrote an ordinary
`OpImageSampleImplicitLod`, which SPIR-V does not allow (spirv-val: "Sampling operation is invalid for multisample image"). NVIDIA's driver takes
it all the same, AMD's shader compiler crashes. The Khronos validation layer reported nothing. A small Vulkan layer that saves the pipeline being
built when the game dies gave the shader away.

**The change.** A sample of a multisampled image is an `OpImageFetch` of sample 0 at the texel under the coordinate, clamped to the image. Gathers and
depth comparisons of such an image, which SPIR-V does not allow either, stay as they were. The first start after it compiles every shader again.

| RX 9070 XT | Runs | Crashed |
|---|---|---|
| Release 0.1.0 | 9 | 9 |
| The same rewrite, done to the SPIR-V by a Vulkan layer | 17 | 0 |
| `kyty_gpu.dll` with 0094 | 1 (12 minutes, 42 pitches, 59.5 fps) | 0 |

**Tests.** Seven forms of `image_sample` on a 4-sample image through the recompiler: spirv-val refuses all seven without the change and accepts all
seven with it. On ordinary images the SPIR-V is the same, byte for byte. New in `shader_recompiler_compute_tests`: `CheckMultisampledSample`
(`--lod-stats-codegen-only`, needs no graphics card). That test program as a whole has not been run with it yet, and no NVIDIA card has been tried.

## 2026-12-27 – A full video memory brought the game down to 10-30 fps: priorities, less waste (Kyty 0090)

**Correction, same day: it is not gone.** `pinm1` had it once, 7 s of 50-160 ms frames (FINDINGS.md). It is rarer; the cause is still open.

**What happened.** The unattended match `rec4` ran at 60 fps for 285 s and then at 10-30 until it ended. The card was 99 % busy but drew 65 W
instead of 110-150: it waited for memory. The game had 6,929 MiB of video memory, still inside the driver's budget (~7,190), but with the other
programs' ~900 the card was full. `lu1` (December 26) had four such seconds. Other matches used as much without harm: what Windows takes away
when the card is full is chance. (The log's "video memory: X of Y" compares with the caches' own target, 448 MiB below the driver's budget.)

**Why.** The first point fits `rec4`; the other two were found on the way:

- All memory had the same priority, so Windows could page out a render target or a buffer that every draw needs, and it pages whole blocks.
- Video memory was only a preference for GPU buffers. Past the driver's budget, new ones went to system memory without a message, and the
  code that makes room never ran. Seen in replays, not in a match.
- The allocator's 256 MiB blocks held 700-900 MiB of unused space: a block goes back only when it is empty.

**The change.** Buffers and render targets have blocks of their own with the highest priority. A buffer must get video memory: unused textures are
freed first, then it goes past the budget. The blocks are 64 MiB. Switches: `KYTY_VRAM_PRIORITY`, `KYTY_VRAM_BUFFERS_LOCAL`, `KYTY_VMA_BLOCK_MB`.

| Replay `rec-20261226-112130`, 3,900 MiB more held by the process (`KYTY_VRAM_BALLAST_MB`) | ms a frame |
|---|---|
| before | 350 to 4,780 for 15 s, then 39 |
| buffers in video memory only | 410 to 4,770, then 39 |
| and priorities | 22 from the start |
| (nothing held, before and after) | 19.1, 19.2 |

The held memory is never used, so this is the kind case: something can go. The priorities do the work here.

| Unattended match, 320 s | 256 MiB blocks (`vr256`) | 64 MiB (`vr64`) |
|---|---|---|
| video memory, most | 6,846 MiB | 6,602 |
| unused space in blocks, mean | 726 MiB | 597 |
| frame time: median, 95th, 99th percentile | 16.70, 16.80, 19.00 | 16.69, 16.81, 17.15 |

The views of two matches differ (`vr256` had the wide view of the crowd), so the frame times only show that nothing got worse.

**The priorities alone are not enough.** Two more matches had them with the old 256 MiB blocks (the run folder's copy of the switches was old).
`recw` used up to 7,071 MiB and stayed at 59.9 fps. `recw2` ran at 95 ms a frame for 3.5 s and at 40 for 1.3 s with 6,956 MiB (the card: 7,700 of
8,192), then recovered by itself.

**With the priorities and 64 MiB blocks** (`vr64`, `mf448`, `recw3`; 20 minutes of play) it has not happened. `recw3`, 554 s: 59.9 fps, 99th percentile
17.15 ms, 1 of 33,168 frames over 33 ms, and Windows never moved memory of the game out (365 MiB in system memory throughout, 245 of a replay's
is normal). In `mf448` another program held 459 MiB: the driver lowers the budget by as much and the caches follow. It was rare before (3 of
~28 matches), so 20 minutes are no proof.

**Tried, not taken:** 768 MiB below the driver's budget instead of 448 (`mf768`): 270 MiB further from it, but textures freed and needed
again go from 44 to 114 MiB every 10 s.

**If it comes back:** `work/scratch/vram/vramwatch2.py` writes Windows' own counters twice a second: how much of the process is in system memory,
and who else uses the card. The log's "video memory" line now has the highest use since the last one. Why Windows moves memory out while
the process is ~200 MiB inside its budget is not known.

## 2026-12-27 – Frame rates above 60, and an in-game settings menu (Kyty 0089, game patches `frame_unlock_*`)

**What held the game at 60.** Not the picture's output: the main loop itself. Once a frame its frame timer (0x7566e0) sleeps until as many 1/60 s
have passed as a global asks for (0x31b0060, always 1), then sets the time step from the mean of the last 15 measured frames. Fastball unlocked
the same function on the Switch (its `docs/frame-rate.md`): with a count of 0 the timer does not sleep and the step is still the measured time,
so the game keeps its speed at any rate.

**The change.** The main loop's call of the timer (0xe109) goes through a stub that hands it a count of 0 while a byte says so and the game measures
its step (flag 0x31bef95). Without that flag the game counts whole 1/60 s, as it does while loading: there it stays at 60. One
trap: with a count of 0 the time to wait for is slightly negative, and this version compares it as an unsigned number, which would wait for
ever. The two branches are signed now. The byte is Kyty's (`KYTY_GUEST_UNLOCK_FLAG`): 1 while the frame-rate limit is above 60 or off. At 60 and below
the code runs as before.

| `unl1`, unattended match, no limit | |
|---|---|
| title and menu | 331-413 fps |
| match | 82-106 fps; all 12,864 frames: median 10.6 ms, 95th percentile 14.1, 99th 17.1 |
| the game's time against real time, every 10 s | 0.995-1.005 |

**The menu.** F1, or both sticks pressed on the pad (L3 + R3; Steam opens its on-screen keyboard with View and Menu), over the running game (`presentation/settingsMenu.h`). Display: frame-rate
limit (30 to 240, the display's rate, none), performance overlay, fullscreen. Sound: the game's volume in Windows' mixer. Controller: vibration,
trigger effects. Everything applies at once and is kept in `run-hybrid/settings.ini`. While it is open the game gets no keys, buttons or mouse. The look
follows the in-game settings of [vodka](https://github.com/skuza-oss/vodka); the code is our own (vodka is GPL). Closed, it costs one atomic load a frame.

## 2026-12-26 – The stadium is not drawn behind "Substitutions" and "Bullpen" (game patches `pause_page_*`, `substitution_page_*`, `bullpen_page_*`)

**Where.** "Substitutions" was the only menu page in a match under 60 fps (FINDINGS.md had it since December 8 with 29 ms of GPU). Its page covers
the whole screen, but ~1,100 of its 1,578 draws were the stadium behind it. The other full-screen pages (batting order, player stats, quick manage,
player card) hide it: their scripts send the menu's command "hide" when they open and "draw" when they close. "Substitutions" and "Bullpen"
(which also shows the opponent's bullpen) do neither.

**The change.** Both pages now call the same two commands. A byte remembers who hid the stadium, for three cases a plain hide and show gets wrong
(each seen in a test match):

- Confirming a substitution goes straight back to play and the page is closed only at the next pause. So the end of the pause shows the stadium too.
- "Bullpen" leaves the game's pause state right after it opens, so for it the end of the next state (substitution) does that.
- A player card opened on top of these pages sends "draw" when it closes. That is ignored while one of the two pages hides the stadium.

The pages of a mound visit keep the stadium (they open outside the pause state).

| medians, unattended matches | before (`sub1`) | after (`sub6`) |
|---|---|---|
| Substitutions: fps | 55.1 | 60.0 |
| draws a frame | 1,578 | ~450 |
| GPU busy a frame | 21-24 ms | 10.7 ms |
| command thread a frame | 14.4 ms | 4.4 ms |
| Bullpen: draws, command thread | 1,344, 12.1 ms | 335, 3.5 ms |
| Opponent's bullpen: draws | 1,208 | 191 |

`sub1` also timed the passes of one frame a second. Tried in `sub6`, with the byte logged from outside and a picture of each step: open and
cancel, player card on both pages, a confirmed substitution, warming up a reliever and the pitching change (the stadium is there while the new pitcher
walks in), a mound visit from the bullpen page and its own bullpen page, quick manage, the opponent's bullpen. The stadium was back
each time. The mound visit's "Defensive Substitution" was not opened. Pictures every ~45 ms (`sub5`) show no flash when the pages open or close.

**A trap.** The table of menu commands holds C++ member function pointers: an odd address there means "virtual function" and the game jumps to
nothing. A stub used as such an entry needs an even address.

## 2026-12-26 – Speed profile retrained after the day's changes (Kyty 0076-0088)

`tools/train_kyty_pgo.sh`: the recordings, then an unattended match (20 pitches). Old and new profile on the same code, three alternating replays each:

| command thread a frame | old profile | new profile | difference | spread of the runs |
|---|---|---|---|---|
| wide shot (`20261223-025058`) | 12.22 ms | 12.00 ms | -0.23 ms | 0.12-0.18 ms |
| `20261225-141122` | 6.82 ms | 6.72 ms | -0.11 ms | 0.11-0.30 ms |
| pitcher close up (`20261226-112130`) | 7.38 ms | 7.16 ms | -0.22 ms | 0.05-0.12 ms |

Small, in the same direction in all three; only the first and last are clear of the spread. In a match (`pg1`: 59.9 fps, 99th percentile 17.15 ms,
pictures right) the gain cannot be told from the difference between matches: with 1,250-1,500 draws the median is 7.54 ms, in three earlier ones 7.48-8.07.

**What is still late.** In `in1`, `ip1` and `ip2` 105 of ~74,000 pictures took over 20 ms: ~40 in the first second after a ball is hit (the
field view, 1,650-2,000 draws, 20-24 ms of command thread for the first 0.2-0.3 s, then 17-18), ~35 in half-second stretches with ~20 ms of GPU (a new
view behind the "Show Network" logo, or a new view while hair light is baked, ~3.9 ms a frame), the rest single ones. `pg1` had more hits and more of
them, of the same kinds, and one GPU stall of its own (FINDINGS.md, "The GPU stops once for 70-220 ms").

## 2026-12-26 – The stadium is not drawn behind a player's introduction (game patch `introduction_hide_*`)

**Where.** In nine profiled matches of the day an ordinary second needs 8-9 ms of GPU and 7-8 ms of command thread a frame. What was left of
slow stretches were 1-3 s a match with 16-24 ms of GPU. The longest (`rd2`, 364.8 s) was a player's introduction: name and number on a wall in
the team's colours, 115 of its 149 pictures late.

**Why.** The introduction is a transition like the team logo (kind 1, "TransPlayer"), but covers the screen for 2.8 s, not 0.5, and has a scene
of its own. The stadium was drawn behind it all that time, from the camera it had before; the new view starts when the transition opens.

**The change** (game patch): the graphics manager hides the stadium while a transition of this kind covers the screen, and shows it in the tick
the cover ends. The byte that says whether the stadium is drawn gets the value 2 for that, so only this patch's own hiding is undone.

| the 2.8 s of the introduction | before (`rd2`) | after (`ip2`, 485.7 s) |
|---|---|---|
| late pictures (over 18.5 ms) | 115 of 149 | 0 of 170 |
| draws a frame | 1,253 | 137 |
| GPU a frame | 17.4 ms | 6.6 ms |

One introduction on each side, of different players. The matches with the patch: 60.0 and 59.9 fps, 99th percentile 17.13 and 17.14 ms (`ip1`,
`ip2`). Pictures of the introduction and of the batter after it look right; the stadium is drawn again 18 frames before the cover is gone. No
picture was taken in the first 0.17 s of the cover: that it is closed then is the game's own word (its state 2, which the lineup patch
trusts too).

**Tools.** `slow-faults.csv` names the whole call path of waits from 3 ms on (Kyty 0088). That showed that one of the last long reads, the
hair setup's, is needed as it is (FINDINGS.md, "Hair setup waits"). `work/scratch/join/covers.py` lists every covering transition with its cost.

## 2026-12-26 – The stadium is not drawn behind the "Starting lineup" transition (game patch `fullscreen_graphic_*`)

**Which late frames are seen.** A command-thread frame over 16.7 ms is often not a late picture: the frames queued before the display
absorb it (the 23 ms frame at every pitch, for example, reaches the screen on time). `work/scratch/join/presents.py` lists the pictures that
came late (over 20 ms: `st3`, `st4`, `cut12`, 148 in all). 112 of them belong to frames with 1,400-3,200 draws, mostly in the first second of a
new view. The draws cost what they always do, ~4 us each (5-8 in the first few frames).

**Where.** 46 of the 148 were one thing, which 42 of 48 profiled matches have, once or twice each: 400-1,300 draws, then 2,500-2,700 for
half a second (16-26 frames of 22-37 ms on average, single ones to 106), then 200-350. On screen: the team logo that leads to "Starting lineup". A recording
(new trigger `KYTY_FRAME_RECORD_DRAWS`, Kyty 0087) shows it covering the whole picture from the first of these frames to the last.

**Why.** The game hides the world behind a full-screen graphic, but only once the graphic is fully in. Until then it waits for the transition to
open again, and the transition covers the screen for 0.5 s. The world was drawn from the new camera all that time.

**The change** (game patch): the world is also hidden while such a graphic waits behind a transition that covers the screen. Found with
`work/scratch/join/watchmem.py`, which logs values of the running game from outside; addresses and states are in the patch's comment.

| | before (`lf1`) | after (`fs2`) |
|---|---|---|
| draws a frame in that half second | 2,490-2,560 | 50-280 |
| such a frame | 22-23 ms, longest 32 | 16.7 ms |
| pictures later than 18.5 ms, whole match | 0.97 % (`st3`, `st4`: 0.55, 0.57 %) | 0.17 % |
| longest picture | 42 ms | 30 ms |
| fps, 99th percentile | 59.8, 18.26 ms | 60.0, 17.13 ms |

Pictures from the game into the graphic and back look the same. The whole-match rows also depend on the views of a match. Not seen yet: a
lineup skipped by the player during the logo (a second stub shows the world again then), and the other graphics of this kind (standings, top
prospects) in RTTS and Franchise. If the stadium ever stays black after such a screen, look here first.

## 2026-12-26 – Stores next to the lighting data no longer wait 12 ms for the GPU (Kyty 0086)

**Where.** After a camera cut the game bakes light for a second, and in many of those frames the command thread was idle for 13-22 ms: a game
thread sat in the page-fault handler. It writes a few bytes into a block that the GPU's lighting jobs also write (`mlb26.exe+0x1e05fec`,
0x13dadbd4a0), or into a page under a large old image (`+0x1e003ee`, `+0x1d5e4c2`). `KYTY_WRITE_FAULT_UNOWNED` was built for such stores but refused
these: a copy of the bytes to guest memory was on its way, or an image lay over the page.

**The change** (`KYTY_WRITE_FAULT_SHARED`, a sum):
1. A copy on its way leaves the store's bytes out (`CutEagerCopies`), all or nothing, under the copies' own locks.
2. A store on a page with an image is served; an image that has those very bytes loses them to the buffer first.
4. The first two alone gained nothing: the wait moved to the next stores of the same functions. A page's stores were served only until they
   had cost as much as its last wait, and that said 0.3 ms before a wait of 12. The command thread now asks whether the GPU has finished the
   page's writer. If not, the next wait is long whatever the last one was, and the store is served, up to 4 ms a burst.

**Measured** (unattended matches `st3`, `st4`; off and on taking turns every 2 s, about 16,400 frames each; `work/scratch/join/latewait.py`):

| | off | on |
|---|---|---|
| waits of 5 ms or more at a store | 50 | 4 |
| frames over 18.5 ms with such a wait | 27 | 2 |
| all waits of the three stores above | 655 ms | 9 ms |
| fps, 99th percentile of the whole match | | 59.9, 17.22; 59.9, 17.16 ms |

The number of all late frames says nothing here (`st3` 150 to 126, `st4` 114 to 159): in `st4` two views with 2,600-3,200 draws a frame fell
into "on" turns, and their time is draw commits. Pictures of both matches looked right. Tests: `--shared-stores-only`, `store_budget_tests`.

**Left.** Reads: `memcpy` of 0x13acd66858 waits 10-20 ms a few times a match, right after the GPU wrote it.

## 2026-12-26 – New textures are not write-protected any more: the game says when they change (Kyty 0085, AnyPS5 0010, game patch `texture_lock_advise_*`)

**Where.** 0.2-0.3 s after a camera cut the finer versions of 100-200 textures arrive and are drawn at once: one frame of 25-43 ms.
A third of what Kyty does for a new texture was `VirtualProtect` (14-20 us each): its pages are write-protected so that Kyty notices
when the game changes them. The freed memory then faults when something else is written there.

**The change.** The game already says when a texture is complete (`madvise(T#, MADV_WILLNEED)`, game patch `texture_ready_advise_*`) and
when its memory is freed (`MADV_FREE`). Between the two it does not change: that is now taken as a promise, and the pages stay writable.
The free makes the image stale, as a write did before.

**Is it true?** `KYTY_TEXTURE_PROMISE=verify` keeps the protection and reports each write to a promised texture. First match (`prom1`): 17 of about
15,800, all during loading, from one place (the smallest levels of a few textures are cleared after loading). The game changes textures only
through its lock function, 0x1832360, so that now takes the announcement back first (`madvise(T#, 32, MADV_NORMAL)`; AnyPS5 0010 passes it on).
Second match (`prom3`): about 15,000 promises, 50 taken back, none broken. Checked in exhibition matches only: after a new mode shows a wrong
or old texture, run it with `verify` first and look for "BROKEN" in the log; the line names the code that wrote.

**Measured** (unattended matches, from 125 s on; `work/scratch/s335/texframes.py`):

| | before (`cut10`, `cut11`, `prom3`) | after (`cut12`) |
|---|---|---|
| page protection in a frame with many new textures | 2.3-2.8 ms | 0.18 ms |
| such a frame | 23.2-27.8 ms | 20.7 ms |
| frames over 33 ms | 7, 8, 5 | 0 |
| longest frame | 47, 49, 39 ms | 28 ms |
| 99.9 % of frames within | 26.3, 28.6, 27.4 ms | 21.0 ms |
| fps, 99th percentile | 59.9, 17.15; 59.8, 18.70; 59.8, 18.03 ms | 60.0, 17.14 ms |

Only the first two rows are this change alone. Matches differ in their views, so part of the rest is luck, and part Kyty 0084 (`cut11` and
`prom3` had it too).

## 2026-12-26 – The first frame after a camera cut no longer uploads 54 MB nobody reads (Kyty 0084)

**Where.** The first frame of some views took 60 ms, 22 of them in one place: 10 of its 41 command-thread samples copied memory for a
grouped dispatch of `cs:0xc7075ac1`, whose buffers are 4-85 KB. A group binds one window per buffer, from its first job's bytes to its last
job's, up to 64 MB, and the buffer cache uploaded everything in it that the game had written. Two characters' buffers were 44 MB apart. It
happened in every match looked at (`cut1`, `cut2`, `cut7` to `cut10`: 35-54 MB each time).

**The change.** A window of 1 MB or more with at least half a megabyte between its jobs uploads only the jobs' own ranges
(`BufferCache::ObtainWindow`). What lies between keeps its dirty pages, so whoever does read it uploads it then. The groups stay as they were.
`KYTY_DISPATCH_GROUP_GAPS=1` (live) brings the old way back.

**Measured** (unattended matches, the same cut to the same view):

| | before (`cut10`, 160.24 s) | after (`cut11`, 148.06 s) |
|---|---|---|
| the frame | 59.7 ms | 40.0 ms |
| its uploads for dispatches, above a normal frame | 22.1 ms | 2.6 ms |
| uploads over 20 MB during play, of this kind | 1 | 0 |

Replays of two recordings are as fast as before (43.3 / 43.1 and 43.9 / 44.1 frames a second), with 140-200 such windows a frame. `cut11` as a
whole: 59.8 fps, median 16.69, 99th percentile 18.70 ms (`cut10` 59.9 and 17.15). The difference is one 0.8 s view (149.8-150.6 s) where
the graphics card had 20-57 ms of work a frame.

## 2026-12-26 – The light in hair is baked over several frames: 60-76 ms frames after a camera cut are gone (game patches `portrait_hair_*`, `field_hair_*`, `hair_sums_*`)

**What the slow frames after a cut were.** When a player appears with a look they were not loaded with (a helmet instead of a cap), in a
portrait of the score display or in the lineup graphic, the game bakes how much light reaches each hair: head and hair drawn from 24 or 51
directions, twice each, in one frame. In a match (`far/cut2`) that was 11 of the 13 frames over 18 ms of GPU: 33-76 ms each.

**The change.** The game's own bake can go in steps, but never does. Now it does two directions a frame (three for a portrait), and whoever
asked waits with the light they had; a portrait appears when its bake is done, 7 to 16 frames later. The comments in
`patches/01.018.000.toml` have every site.

**The trap: black chins.** The first versions looked right except for the chin of every beard in the portraits. The bake has two running
sums. The body's has memory of its own. The hair's (16 bytes a point) is taken from the frame's temporary memory by every call and cleared, so a
bake in steps kept only the two or three directions of its last frame, and hair that gets its light from the others was black. Wrong guesses
before that: the number of directions at load, dispatches run ahead of their time. What found it was the program itself: its SPIR-V says what a
record is, and `KYTY_BUFFER_WATCH=p072ec9f730fb8168` (new, Kyty 0083) on a recording of a half-finished bake says where the records are, which
is where every character's strands are expanded a moment later. The hair's sums now sit behind the body's (20 MB more), cleared when a bake begins.
A look that would not fit (none of 73 seen does) is baked in one go, as before.

**Hair points once a bake** (`hair_points_*`, `hair_strands_*`). Every call also worked out again where the hair is (`cs:0x5e59599a`), though the
head is in one rest pose: its 15 matrices are the same bits in all frames of a recorded bake. The points now stay behind the sums, and only the first
call fills them. GPU time of it in the calls after the first (`cut9` -> `cut10`): 2,700 -> 0, 2,070 -> 0, 1,330 -> 0 us, by look.

**Measured** (unattended matches, from 125 s on, GPU work of nearly every frame):

| | before (`cut1`, `cut2`) | in steps (`cut9`) | and points once (`cut10`) |
|---|---|---|---|
| heaviest frame with a bake | 79.5, 75.8 ms GPU | 32.7 ms GPU | 30.8 ms GPU (first frame of a view, 301 MB of uploads) |
| frames with over 30 ms of GPU | 12, 12 | 4 | 1 |
| frames that took over 33 ms | 13, 12 | 6 | 7 |
| fps, 99th percentile | 59.9, 17.14 ms | 59.8, 18.75 ms | 59.9, 17.15 ms |

The 99th percentile of `cut9` is a 12 s long shot of the whole stadium (Fancam, 58-59 fps, limited by the command thread, the GPU idle half
of the time) that the other matches did not show. Portraits of the same players look the same before and after.

**Left of a cut.** More frames that are a little late instead of one that is very late: 20-27 ms of GPU for a few frames where a bake falls into a
close-up that is heavy by itself (`cut10`, 162 s). And the first frames of a new view: 200-300 MB of textures uploaded, the command thread and the
GPU both busy. Those are the frames over 33 ms now.

## 2026-12-26 – Preparing hair strands for a close-up: 2.35 times faster (Kyty 0081)

**Where.** Each time hair is lit or drawn close up, `cs:0x5e59599adf827f41` prepares its strands, 2.7 to 6.3 ms a frame on the RTX 3060 Ti in
frames after a camera cut. It ran as a split wave: two halves of 32 lanes that meet at a workgroup barrier wherever one could see the other.

**The change.** The lane-local proof (`LaneLocal.cpp`) refused it for three things it could not follow, and now can:
- the address of a buffer access is exactly the registers its `idxen` and `offen` bits ask for, not always two;
- a saved EXEC that is only narrowed afterwards (`S_AND_B64`, `S_ANDN2_B64`) still covers what it covered;
- the compiler's structured loops keep "where to go next" in a VGPR set from constants and test it with `V_CMPX`. The proof follows the
  constants, so it knows that a mask saved in one part of the loop lies within EXEC in the next.

**Exact.** `lane_local_tests`: 65 cases, 8 of them new, five of those wrong variants that must be refused. Of the 74 cached 64-lane programs this
one's verdict changed and no other (55 are lane-local now).

**Measured.** Matches before and after, the same looks (`far/cut4`, `far/cut5` against `far/force1`): the heaviest hair 5,546 -> 2,360 µs, and the
same factor for every other look. The programs that are still refused take 0.03 to 0.35 ms a frame, too little to go on.

## 2026-12-26 – Lighting a player shown close up: 2.5 -> 1.1 ms of GPU (Kyty 0078)

**Where the time went.** When a player is introduced, one compute job (`cs:0x3883335bdf871ce5`) lights ten probes around them: 10
workgroups of 384 threads, each thread walking a list of ~1,300 lights. A GPU runs a whole workgroup on one of its processors, so on the
RTX 3060 Ti 10 of 38 worked for 2.5 ms and 28 waited, and the barriers around the job kept everything else out. It was never the shader's
code: a simpler version of it was no faster (2,705 against 2,698 us).

**The change** (`KYTY_WORKGROUP_SPLIT`, `spirvWorkgroupSplit.h`). A direct dispatch of up to 64 large workgroups runs a version of its program
with smaller ones, made from its SPIR-V in the background. Two ways, both only with a proof from the program itself:
- cut: a program without shared memory, barriers and atomics gets one workgroup for each subgroup. Same results, bit for bit;
- loop: a program with one long loop that adds something up over a list also shares each thread's loop among 4 threads, which add their
  parts together at the end. Only this one program so far.

**Measured.** Alone on the GPU, with the game's real light list (`work/scratch/s335/bench.cpp`): 2,698 us as it was, 2,003 cut only, 853 with 4
threads a loop, 812-900 with 8 to 32. In a match (`far/split1`, GPU time of one frame a second, switched every 2 s), same introduction: 2,541 and
2,791 us off, 1,080 on (one frame), the other passes equal, the frame 13.3-13.5 -> 12.0 ms. In a whole match with it on (`far/clocks1`): 828-830 us
in all four samples, against 2,542-2,776 in the match before the change (`far/ops1`, eight samples). A smaller program (`72b7c147`, cut) went from 1,732 to
1,443 us over the same frames of a replay. The substitution screen, which runs the job twice, was not measured.

With ~100 workgroups the GPU is full and a cut costs time (6.55 -> 7.46 ms alone), hence the limit of 64.

**Same picture.** `spirv_workgroup_split_tests` runs both versions in a small SPIR-V interpreter: the real program with the real lights gives the
same 384 texels within 1.5e-6, the cut programs the same bits; 20 kinds of programs that must stay whole do. Introductions looked right with it on.

**Which scenes gain.** Introductions with many other things on the card: `far/ops1` 357-359 s ran at 18.0-18.1 ms a frame with 15.2 ms of GPU (17 with
timers) and 1.5 ms idle, 2.55 of it this job. Light introductions ran at 60 before too, and the matches as a whole show no difference: 59.8 and
59.9 fps, 99th percentile 17.2 ms, 0.4-0.6 % of the frames over 18.5 ms. A heavy one was not seen again since the change.

**A trap when comparing GPU time.** In a quiet scene the GPU's busy time a frame jumps between 8.3 and 11.0 ms with nothing changed
(`far/split2`, 529-531 s). It is not the card's clock, which stayed at 1950 MHz through a whole match (`far/clocks1`, ten samples a second). Most likely
it is the remote desktop: Windows' own counters gave `parsecd` 11-15 % of the card during a replay (`work/scratch/s335/gpuprocs.ps1`), 2-2.5 ms a
frame, and it counts as ours when it falls between our command buffers' start and end. Compare single passes with others of the same frame.

## 2026-12-26 – Compute jobs: two cheaper lookups, one protection change instead of two (Kyty 0077)

**Where a compute job's time goes.** In a match (`far/linematch1`, a build with line tables) jobs are 4.4 of 16.7 ms of command thread in the
heaviest frames. A frame has ~430-460 jobs that are grouped (1.6 µs each), ~90 that go ahead, ~65 on the normal path and 800-1,000 that
are batched at almost no cost. Like a draw, it is flat. 0.17 ms of it is the profile's own bookkeeping (`GpuTouched::RecordMark` during a
capture), not a cost of playing. Hair weighs less than in `rec-20261225-192834`, which is older than the game patches for small players.

**The change.**
- Memory a shader writes and the game has just written changed page protection twice: read-only for the copy, then no access.
  `KYTY_WRITTEN_UPLOAD_SINGLE_PROTECT` does it once. It was built on 2026-12-03, left off "for play testing" and forgotten; now it is on and
  live.
- "Does this job write into a piece that is filled ahead" scanned every such range; they are sorted now and searched.
- The memory index of the grouped jobs asks a 2 KB filter before its table, and skips lists that cannot hold a later group.

**Measured.** Replays in turns, old and new build, both with a speed profile trained on their code, four each: after a hit 12.57 -> 12.29 ms,
`rec-20261223-025058` 12.19 -> 12.06. The protection change alone (three each): -0.14 and -0.21 ms. The two lookups alone, before
training: -0.11 and +0.09, so nothing proven for them.

In a match (`far/sprotlive1`, switched every 2 s): 8 protection changes a frame fewer (p 0.008) but only 0.02 ms of them, and no difference
in the command thread (+0.05 ms, chance +-0.25). 59.7 fps, 95th / 99th percentile 17.0 / 18.8 ms; the slow frames are mostly one heavy scene
that waits for the graphics card (FINDINGS.md), and were not more with the switch on.

**Exact:** `KYTY_DISPATCH_GROUP_INDEX=verify`: 0 mismatches in 4.9 million queries (after a hit). `dispatch_ahead_tests` compares the sorted
ranges with the plain scan in 200,000 random steps; `memory_tracker_tests` covers the single protection change.

**What this says.** Small costs of a job are used up: what is left is spread over every step. More needs fewer jobs, not cheaper ones.

## 2026-12-26 – A draw no longer checks textures that never change (Kyty 0076)

**Where a draw's time goes.** Submitting the draws is ~6.0 of 13.3 ms of command thread after a hit (`rec-20261225-192834`: 1,742 draws, 3.4 µs
each; `dc/prof-*`, a build with line tables). It is flat: no source line has more than 3 %. Three kinds of repeated work stood out: checks of
switches that are always off (~0.6 ms), bookkeeping per texture (~0.8 ms, 1.1-1.3 in play) and searches (~0.5 ms).

**The change.**
- Textures that rest (`KYTY_IMAGE_SET_REST`, `pipeline/imageSet.h`). A draw has ~12 textures, and each was compared, marked, unmarked and
  stamped, though nearly none ever changes. A texture without a change for 30 frames now rests; a draw visits only the others while one
  count says that nothing at rest changed. What was left out is written when someone reads it.
- The commit workers' ~120 checks and the ordering trace's watch window are not compiled into a normal build; seven settings read by
  every draw are a plain load.
- Whether an address is depth metadata is answered without a lock and a map. The uniform buffer lists are walked, not searched, and a
  draw's vertex buffer list is not cleared first.

**Measured.** Replays, old and new build in turns, four each: after a hit 13.30 -> 12.56 ms, `rec-20261223-025058` 13.00 -> 12.21 ms. That is
the change AND a new speed profile (PGO, trained on these recordings among others). With the old profile there was no gain (+0.10 and
0.00 ms), because changed functions lose theirs: a comparison before training judges such a change wrongly. Resting textures alone,
switched off and on: -0.22 ms with the old profile, -0.39 with the new one (which was trained with them on). How much of the rest is the
code and how much the new training was not taken apart.

In a match (`far/texrest1`, switched every 2 s): -0.30 ms, chance +-0.32, p 0.35, so not proven there; it had almost no heavy frames. 59.8 fps,
95th / 99th percentile 16.9 / 17.2 ms. In play ~90 % of the uses leave their resting textures out while the switch is on (99 % in a replay); after a cut
about a third, since images come and go.

**Exact:** `KYTY_IMAGE_SET_REST=verify`: 0 mismatches in 74 million checks of three recordings (two of them with a made-up new image in every
frame) and in 83 million of the match.

## 2026-12-25 – Shaders no longer evict each other's recorded traces: command thread -0.6 ms in play (Kyty 0075)

**What was slow.** In play the command thread waited for a draw-prep helper that was still preparing the next draw: 0.6 ms a frame, 1.1-1.4 in
heavy ones (`headwait.deep`), against 0.13 in a replay. The helpers were not pushed off their cores (3-5 % of that time). About 100 draws a
frame took over 20 µs to prepare, 42 on average, more than half of it working out the pixel shader's resources ("PrepLong",
`far/preplong`).

**The cause.** That step replays a trace recorded per shader plan and thread. The traces were kept in 4,096 places found by a hash of the
plan's address, one plan each. Two plans of one scene that met in a place threw each other's traces out at every draw, so both were walked
the slow way: 40-90 µs instead of 4-15. 5 % of the refreshes, but 2.3 of 4.3 s in 10 s of play (~3.9 ms of helper time a frame,
`far/srtlive`; "taken from another plan" is nearly the only reason). A replay loops a few frames with ~190 plans and shows 0.05 %: a
difference between playing and replaying.

**The change.** A plan has a number (`trace_identity`); the traces are kept under it, one place for each. `KYTY_SRT_TRACE_TABLE=0` is the old
table. ~190 plans take 2.5 MB a thread.

**Measured.** One match, switched every second in random order (`far/srttab1`, 12,073 frames): `headwait.deep` 0.544 -> 0.048 ms, command
thread -0.60 ms (chance +-0.17, p 0.001). It had almost no frames over 13 ms, so the gain there is not measured. Replay after a hit
(`rec-20261225-192834`): 13.72 -> 13.38 ms, one round each. The match: 59.9 fps, 95th / 99th percentile 16.9 / 17.1 ms. `KYTY_SRT_TRACE=verify`, one
replay: no difference.

`tools/switch_check.py` sorted scenes into light and heavy by ~50 frames, about one switch period, so a setting's own effect moved its frames
to a lighter class and hid (-0.13 ms, p 0.39 in this match). It now uses `--window` seconds and also gives all frames together. The hair
shadow result stays as it was: not proven.

## 2026-12-25 – Asking whether a page can be read no longer walks its whole memory region (Kyty 0074)

**What was wrong.** Helpers read shader headers and tables in memory Kyty does not manage (the game's image) and asked `VirtualQuery` first,
every time. It measures the whole run of equal pages under the process's memory lock, the trap AnyPS5 patch 0004 removed from its own
library on 2026-12-04. In play 8.1 µs each, ~90 a frame, ~300 in the busiest 10 s; 0.6 µs in a replay, where that memory is mapped in small pieces.

**The change.** The page's own entry is asked (`QueryWorkingSetEx`); only a page that is not in memory still asks the old way.
`KYTY_UNOWNED_READ_CHECK=0` is the old way.

**Measured.** 0.79 µs each: ~0.7 ms less helper time a frame, ~2-3 in the busiest 10 s. The command thread waits 0.04 ms less for its helpers (p 0.004); its whole time does
not change measurably (`far/unown1`). Kept because it is right and frees a core's time, not for frames.

## 2026-12-25 – Small characters: hair casts no shadow of its own (game patch `hair_shadow_limit`)

**What was slow.** The seconds after a hit (`rec-20261225-192834`: 22 players of ~105 pixels): the command thread needs 20-24 ms a frame. Hair is
2.4 ms of it in a replay, and 46 % of the hair jobs are a repeat for the shadow map (`0x1e04890` calls `0x1dfc250` again). The game has a
switch for hair shadows but no detail level that stops them.

**The change.** From detail level 6 on (below ~137 pixels at 1080p) the shadow pass leaves the hair out. The head keeps its shadow.

**Measured.** Counted in a match (`far/hair3`, recorded GPU operations, `smt/hair3rep.py`): hair draws in the shadow map 48 -> 6.5 a frame in views
with many players (4 and 2 samples only), 13 -> 8.8 on average. At ~6 µs a job and ~140 repeated jobs that is ~0.9 ms of command thread
in such a view: an estimate. The frame time itself does not show it: two matches together give -1.1 ms (chance +-0.6) in the middle
group of frames and nothing in the heaviest. (The commit's "-1.6 ms" came from an error estimate that was too small; see
`tools/switch_check.py`.) No hair shadow for anyone, only a test, is certain: jobs -0.9 ms, command thread -1.1 ms (p 0.02) in heavy
frames, but GPU +1.0 ms in medium ones, not explained. Pictures: `far/hairpic1`, 65 sets, no difference seen, also enlarged. The match
with the frame recorder on: 59.7 fps, 95th / 99th percentile 16.9 / 19.1 ms.

## 2026-12-25 – Compute programs share groups again after a clash (Kyty 0073)

**What was wrong.** Jobs of several characters run in the same GPU steps while a dispatch hold is open. A program whose job ended a hold
was then taken out of it for the rest of the session (`Program::early`). One clash is enough, so the longer a match ran the fewer
programs shared steps. A replay of a few seconds never showed it: a difference between playing and replaying.

**The change.** The program is out for 250 ms (`KYTY_DISPATCH_HOLD_RETRY_MS`), twice as long each time it clashes right after coming back,
at most 64 times as long (`DispatchHold::KeptOut`, unit test `TestKeptOut`).

**Measured.** The seconds after a hit in a replay (`rec-20261225-192834`), against every program out: GPU 12.83 / 13.0 ms, command thread
13.53 / 13.59 ms. The right behaviour, but a small gain; it is not what makes live scenes slower than their replays. A whole
unattended match with it (`far/hs1`): 59.6 fps, 95th / 99th percentile 16.9 / 19.6 ms, no error.

## 2026-12-25 – Small characters: clothes are not pushed out of the body any more (game patch `clothes_push_limit`)

**What was slow.** The second after the ball is hit: the camera shows ~13 people of 50-60 pixels, a frame takes ~22 ms, and compute jobs cost
the command thread ~8 ms instead of ~3 while pitching. A good part is clothes: the game draws the body around each piece into a map of
distances and moves the cloth out of it, 3-4 times a character.

**The change.** The game itself stops this at detail level 14 (0x31e2914), fading over the two levels before. The limit is now 10: twice the
size on screen, where the push is below a pixel.

**Measured** (`far/rad1`, `rad2`: one match that switched the limit every 0.4 s; checked again with `tools/switch_check.py`): GPU -0.4 ms in light
and medium frames (p < 0.04), compute jobs -0.1 to -0.2 ms (certain), command thread -0.35 ms in frames of 10-13 ms (p 0.07). In heavier
frames nothing is certain: the -1.1 to -1.7 ms first written here is inside chance (+-0.9). A limit of 6, or none at all, gives no more. The picture: 90 sets of three 0.1 s apart
(`smt/radshots.py`); with and without differ less than two pictures without. A match with it (`far/push1`): 59.5 fps, 95th / 99th
percentile 16.9 / 19.9 ms with the frame recorder on; the seconds after a hit 20.3-20.6 ms a frame instead of 21.3-22.5.

## 2026-12-25 – Compiler profile of real play, counted in the compiler's own code (Kyty 0072)

**What is slow now.** The command thread's time in a heavy frame is spread over ~7,000 instruction addresses, no line above 3 %. Loads are 22 %
of the instructions, but 63 % of the samples stop right behind one (`work/scratch/smt/loads.py`; per source line `lines.py`): it waits
for the level 2 and 3 caches. Larger memory pages do not help (FINDINGS "Dropped"), nor do hot/cold splitting or a higher
link-time level (13.67 / 13.36 / 13.27 ms, inside the noise of the first).

**The change.** The profile was from 2026-12-23 (~30 patches old), trained on replays and the menu. `tools/train_kyty_pgo.sh` now plays the
five recordings and one unattended match, and `KYTY_PGO_IR` counts in the compiler's intermediate code (after its first
inlining, `-fprofile-generate`) instead of in the source's blocks.

**Measured** (alternating replays, command thread a frame, `work/scratch/smt/pgo1`, final build `fin`):

| | Old profile | New, source counts | New, compiler counts | Final build, old / new |
|---|---:|---:|---:|---:|
| Wide shot | 14.04 ms | 13.84 | **13.21** | 13.98 / 13.13 |
| Batter with crowd | 7.93 ms | 7.45 | **7.26** | 7.70 / 7.56 |

## 2026-12-25 – The stadium's lighting is baked every 3 game minutes, not after every play (game patches `bake_hour_near_*`)

**What was slow.** Of 34 recorded frames over 14 ms of command thread in a match (`work/scratch/far/rest1`), 17 drew the stadium and its people once
more into small textures, up to 640 draws: the lighting bake after every play, ~1 s at ~47 fps.

**The cause.** After a play the game's clock moves 17.5 s (up to 2 minutes at a new batter or half-inning), and the game bakes unless a lighting
buffer was baked for exactly that hour.

**The change.** A buffer baked for an hour less than 0.05 away counts: 3 minutes, 0.75 degrees of sun. The sun and its shadows use the baked
hour too, so they stay together. A new scene (no finished bake yet) compares exactly, as before.

**Measured** (`far/bake1`, 412 s of play, `bakes.csv` with the hours and the clock): the clock moved 35 times, 5 bakes, each when the
distance passed 3 minutes. 59.7 fps on average, 95th / 99th percentile 17.0 / 18.7 ms, 1.1 % of frames over 18.5 ms and 0.4 % over 22.
Matches of the day before it, played the same way: 2.3-6.8 % and 0.8-2.7 %.

## 2026-12-25 – Half the slow frames came from sharing: the command thread had the core Windows gives to everybody else (Kyty 0071)

**What was slow.** In `profiles/run-20261225-150039` a draw costs the command thread 3.8 µs when the other half of its core is quiet and
5.3 µs when that half is half busy. In the slow frames that is ~4.4 of 18 ms, more than any kind of draw or dispatch (fit over
595 recorded command lists, `work/scratch/smt/fit.py`).

**The cause.** `KYTY_CPU_RESERVE=cp` keeps the game's own threads off that core, not other programs or Windows itself. And the core was
chosen by Windows' ranking, the best first (class 4 of 0-4). Windows puts light work on the best core too: with the game closed,
logical processor 2 had 3,958 thread switches and 3,740 interrupts a second, 4, 5, 8 and 9 had 300-540. We reserved the busiest core.

**The change.** The lowest ranked core among the fast kind (never core 0). On this PC core 8-9 instead of 2-3. The ranking is about the
last few MHz of boost; all cores run the command thread equally fast (2026-12-23 entry below).

**Measured** in one match, the core switched every 2 s (`work/scratch/far/core1`, `smt/cab.py`; Parsec running):

| | core 2-3 | core 8-9 |
|---|---:|---:|
| other half busy | 35 % | 16 % |
| command thread, ms a frame (95 pairs inside one shot, lower in 81) | 11.27 | 10.45 |
| the same, views with 12-16 ms of work | 13.37 | 12.22 |
| frames over 18.5 ms / over 22 ms | 6.0 / 1.9 % | 2.8 / 0.7 % |
| 95th / 99th percentile frame, ms | 19.0 / 24.2 | 17.8 / 20.8 |

**The measuring was part of the load.** `hybrid_smoke.sh` and `auto_match.py` started `tasklist`, `powershell`, `grep` and `python` every second
of a match. They now start next to nothing once play is on; matches measured before are a little worse than the port.

## 2026-12-25 – Plays got slower with every runner: the dirt they kick up was uploaded before the GPU wrote it (Kyty 0070, AnyPS5 0009, game patch `prop_instances_advise_*`)

**What was slow.** In the player's match (`profiles/run-20261225-150039`) the command thread is the limit in most slow frames left. Two
moments with the same 1,300 draws: 9.8 ms and 18.4 ms of command thread. Of the difference, 3.6 ms was one thing, compute programs copying
CPU-written memory into their own output buffers, with ~250 page protections a frame (30 normally).

**What it is.** `cs:aa749a84`, the game's `PropVATCompute`: dirt and grass kicked up by running players. Each clump is a prop with 2,071 pieces;
every frame the GPU writes the matrices of the visible ones into a new 132 KiB block of the game's heap. After a play up to 50 of them
run at once. That is why the drops come during and after plays, and why they were hardly in any recording (8 at most).

**Why it cost us.** The heap hands out blocks the CPU had before, so their pages count as CPU-written and each program uploaded 132 KiB first.
Our own discard (Kyty 0058) made it worse: when the CPU writes one freed block, all freed pages within 1 MiB go back to the CPU, these
blocks too. On the PS5 none of this exists, memory is shared.

**The fix.** The game says at the allocation that the block is empty and only the GPU uses it next: `madvise(MADV_FREE)`, then
`madvise(MADV_DONTNEED)`. Kyty gives the pages to the GPU as they are and leaves them out of that release (`BufferCache::HandToGpu`,
`KYTY_GPU_BLOCKS`, live). Most blocks then stay the GPU's from frame to frame and cost nothing.

**Evidence** (`work/scratch/far/vat2`, `vat4`). Checks only, one match: 53,415 uploads had exactly the bytes of the hand-over, 0 differed, so
the game never writes there. On and off in turns of 2 s, a 10 minute match: in all 37 pairs of turns with at least 0.45 ms of these
uploads they fell, from 0.5-2.6 ms of command thread a frame to 0.04-0.6 (heaviest play 2.58 -> 0.30). 68 % of the blocks were
the GPU's already.

**Matches without a player.** Both ran with `tools/auto_match.sh` (new): AnyPS5 takes presses from a file (`APS5_PAD_INPUT_FILE`), and the script
goes from the title screen into an exhibition match in two minutes and plays it.

## 2026-12-25 – Close-ups dropped to ~43 fps in play, but never in the replay: hair went back to the slow way (Kyty 0069)

**What the player saw.** A close-up in play loses 10-20 fps; the same picture made with the replay camera does not.

**The cause.** "Dispatch ahead" (Kyty 0035) builds hair before the draws. It judged itself by how many pieces only draws needed: with
more than half of 256 needed elsewhere too, it left the program alone for 16,384 dispatches and then proved it again. A frame copies
back about the same few pieces however much hair it shows, so views with little hair failed: the pitching view, 30 dispatches a frame.
That rest then lasted many seconds and went on into the next close-up, 160 dispatches a frame, all built in place with 29 interruptions
of the drawing. In the replay the camera stays in one kind of view and the program is never left alone.
In the match `profiles/run-20261225-143910` it was off for 25 s. Its close-up (163-165 s) ran at 23.4 ms a frame with hair 5.6 of the
GPU's 23 ms, and at 17.3 ms from the frame in which the program was trusted again. 20 of the 32 logs with gameplay since
December 24 have it.

**The change.** What was proved stays proved and is not left alone for copies. A scene that cannot use it (inputs written too late) is
left alone for 60 frames, not 16,384 dispatches.

| GPU busy, ms a frame (replay, 3 alternating rounds, `work/scratch/far/h3`) | ahead | in place |
|---|---:|---:|
| Two batters close up (`rec-20261222-121106`) | 19.1 | 28.8 |
| Pitching view (`rec-20261225-014905`) | 8.9 | 11.6 |

So leaving it alone never paid, not even in the view that caused it. Checked: `dispatch_ahead_tests` (new case: a quiet view, then a
busy one); verify mode on three recordings, 55,000 results compared, no difference (`far/h4`). Exhibition match
`profiles/run-20261225-150039`, 490 s of play: never left alone, 59.4 fps on average, 2.4 % of the frames over 18.5 ms (other matches,
other scenes: 7-18 %), 99th percentile 21.6 ms.

## 2026-12-25 – Spectators have the detail of a 1080p picture (game patch `crowd_detail_follows_picture`)

**The cause.** The crowd's five detail levels go by distance x zoom x min(1.35, width / 1920) (0x214a0b0). At 4K the pixels double each
way and the distances grow by 1.35, so at 1080p spectators have 1.5 times the PS5's detail per pixel. From the third to the fourth
level the triangles drop ten times (~7,000 to ~700 a person). With the long lens of a batter close-up (zoom 8.6) the third level reaches
to 464 feet: 13.2 million triangles, 4 of 16.5 ms of GPU time, for people 150 pixels high (`rec-20261225-141122`).

**The change.** min(1.35, 1.35 x width / 3840): unchanged at 4K, 0.675 at 1080p. The same 28 bytes, no new code.

**Measured.** With every spectator one level down (the ceiling) that draw takes 1.06 instead of 4.30 ms. In the match above the setting
switched every second (`run-hybrid/play-crowd-ab.cmd`); the crowd's own draws, stamped once a second (`work/scratch/far/crowdpass.py`): 2.02 -> 1.37 ms
where they take over 1.5 ms, lower in 24 of 24 neighbouring pairs; pitching view 1.00 -> 1.00. Pictures of three shots with the crowd in
focus look the same. The whole frame's GPU time is no measure here: hair or a loaded texture changes it by more within a second.

## 2026-12-25 – Xbox controllers work: the pad in use plays (Kyty 0068, AnyPS5 0008)

**The cause.** The player's XInput pad did nothing at all. Windows had two: an idle virtual one (slot 0, one packet ever, sticks
resting off centre) and the player's (slot 1), both on the virtual gamepad bus. Kyty made the first pad it saw player 1 for good, and
only player 1 reaches the game. The mapping itself was always there (A = Cross, B = Circle, X = Square, Y = Triangle).

**The change.** `ASTROHYBRID_PAD_PREFER=auto`: the pad last connected or used plays, now also on a stick or trigger moved half its
way. View clicks the touchpad on pads without one (`KYTY_PAD_VIEW_TOUCHPAD=1`). The host module passes the game's rumble on (it never
did, for any pad). The light bar and trigger effects are still not passed on. The game shows PlayStation button symbols.

**Checked.** `controller_settings_tests [pad-in-use]`, `host_input_tests [view-touchpad]`. In the game (`work/scratch/xpad/run-auto`)
with three pads, the player's and a virtual one of `tools/xpad_test.py` in use at the same time: what the game read
(`APS5_PAD_RECORD`) holds all 16 buttons, both sticks and both triggers, and the menu's rumble reached the virtual pad. Not checked:
a match, a pad over Bluetooth.

## 2026-12-25 – Characters have the detail of a 1080p picture, not of a 4K one (game patch `character_detail_1080p`)

**The cause.** The game picks a character's detail level from its size on screen: level = -4 x log2(share of the picture) + offset
(0x16764c0, called by 0x1e28350; offset 0x31bef98, -14 on the PS5). The resolution is not in it. We render 1080p, so a character has
the parts, triangles, morphs and cloth work of a picture with twice the pixels each way.

**The change.** Offset -10: halving the size is 4 levels, so this is the PS5's detail per pixel at 4K. One number in the data, nothing
to compute. The game itself uses -9.5 on other platforms (0x1e1c7e0).

| Offset, menu (`work/scratch/lod-sweep-051214`) | draws | command thread | GPU |
|---:|---:|---:|---:|
| -18 | 1,298 | 18.7 ms | 8.1 ms |
| -14 (PS5) | 1,204 | 16.3 | 7.4 |
| **-10** | 1,121 | 15.2 | 6.9 |
| -6 | 1,002 | 12.0 | 6.0 |

**In a match** (`lodab-match`, switched every 4 s; half a second before against after 22 switches): GPU -0.4 to -0.5 ms, lower at 19;
frame -0.65 ms on average, lower at 16. At moments without a switch: nothing. The draws change within a few frames of the write.

**The picture.** 105 sets of a match, shipped / this / shipped 0.1 s apart (`work/scratch/lodshots.py`; window 1280x720): no difference
found in the pitching view, the portrait, close-ups, fielders and a wide shot, and the player saw none while it switched. It is still
less than what the PS5 draws: not compared in a full-screen 1080p window.

With the coarsest models everywhere (+20) the menu has 960 draws, so -6 is close to all there is to gain.

**The hair follows it too** (found afterwards). 0x1dfc250 takes the same level: hair level = (level + 3) / 2.5 - 3.5, points per curve
piece = 1.414^(6 - hair level) between 3 and 20 (0x16d8b80), share of the strands kept = 1.574^(3.25 - hair level) between 0.1 and 1.
Four levels are 1.6 hair levels: by the formula the 6-7 points of `rec-20261222-121106` become 3-4.

**A second match** (`detail-match2`: PS5, shipped, shipped with a coarser crowd in turn; 4 s each): GPU -0.6 ms at 13
switches (-1.15 .. -0.15), -0.7 ms in 90 s of held views, where the frame goes from 18.4 to 17.8 ms. The hair is no bigger gain than
that. The crowd gives nothing (FINDINGS, "Dropped").

**Nothing else is sized for 4K:** the game sees 1920x1080 everywhere (0x31bef9c), its blur (0x167c800) uses its 1080p setting,
no texture sampler has a mip bias, and the 4K render targets left cost 0.2-0.35 ms a frame.

**Trap.** `Live:` lines and `pace.csv`/`cp-frames.csv` count from moments 3.1-3.6 s apart. Joined by time, on and off change places
in a test with 4 s slots: join them by CP flip number (`work/scratch/livebase.py`).

Tools: `tools/game_value_ab.py` switches a number of the running game with a live A/B; `tools/play-lod-ab.cmd` uses it for this one.

## 2026-12-25 – Jobs read the bodies' collision grids without waiting (Kyty 0067, AnyPS5 0007, game patch `body_grid_*`)

**What waited.** Clothes collide with a grid of distances around each body: up to 80x80x64 half floats, 825 KB a figure, built
by compute shaders every frame and read by up to 13 cloth jobs. On the PS5 there is no fence: a job reads the last grid the GPU
finished. Here the grid lives in the GPU's own memory (it is far above the 256 KB limit for shared buffers), so a read waited
for the newest one. In half of the slow seconds of `profiles/run-20261225-020156` a job waited ~7 ms of a frame.

**What it does now.** The game says at the allocation that reads need no synchronisation (`madvise(..., MADV_NOSYNC)`). Kyty
copies each finished grid at the end of a submission (152 KB on average) and puts it into the game's memory; reads of it no longer
fault. A read gets the last finished grid, as on the console, usually 1.7-3 ms after its submission.

**After a resize.** The player saw sleeves jump in a close-up of the first match. When a grid's size changes, the game leaves the
cloth out for two frames and then trusts the grid. In the next match 7 of 76 resizes needed longer (median 22.9 ms, longest 85),
so the cloth could read a grid of the old size. The GPU now writes the size behind the grid and the game's countdown waits for
it. The player has seen no glitch since; that late grids caused the first one is likely, not proven.

| Check | Result |
|---|---|
| Copies against what the real game read (`rec-20261222-121106`) | 405,280 of 405,280 bytes, 3,704 of 3,704 writes the same |
| Waits on grids, match before / after | 7.15 / 0 ms a frame |
| Frame time on - off, live, every 3 s (`work/scratch/gridab-match`, 113 comparisons) | mean -0.2 ms (-0.5 to +0.1), median -0.4 |
| The same, slow stretches only (17 ms a frame and more, 76) | mean -0.2 ms (-0.6 to +0.2), median -0.5 |
| Command thread / GPU on - off, whole match, means | -0.6 / 0.0 ms |
| Whole matches with AnyDesk on, before / after | 57.5 / 57.3 fps |

The comparisons are each 3 s slot against the mean of its two neighbours (`work/scratch/abfair.py`); neighbours share slots, so the
true ranges are wider than these.

**So the frame rate hardly changes:** the waits were on job threads, and the slow seconds are limited by the command thread or the
GPU. No regression; a gain of up to half a millisecond is possible, not proven.

**`tools/live_ab.py report --min-ms` was biased** and is corrected: it took the pairs whose *off* half was slow, so chance alone
made *on* look faster (-1.0 ms for this match; -0.8 with pairs taken by the mean of both halves). The dispatch hold's result below
also used such slots, but there 15 of 15 pairs were faster by about 4 ms.

Player A/B: `tools/play-grid-ab.cmd`.

## 2026-12-25 – Which draws could the game leave out? (measured, no patch; Kyty 0066)

Command thread of settled frames without a group of draws, `KYTY_SKIP_DRAWS`, medians of 3 alternating rounds (close-up: 2):

| View (recording) | all draws | without empty | without empty and small | without the grass |
|---|---:|---:|---:|---:|
| after a hit (`-022540`) | 13.80 ms | -1.34 | -3.30 | |
| pitching (`-014905`) | 6.92 ms | -0.33 | -0.76 | -1.92 |
| batter close-up (`rec-20261222-121106`) | 13.67 ms | -0.69 | -0.72 | |

Empty: no sample passes. Small: 64 samples or fewer. Only the empty ones leave the picture as it is; without the small ones
runners lose faces and arms. No rule of the game tells the empty ones apart: see FINDINGS, "Dropped", for the size limit and
the shadow draws.

**The view after a hit, 1,694 indexed draws:** about 470 into the shadow map, 480 of the stadium (one model of 679 pieces,
one program), 490 of players in the picture. The people in the bullpen are ~11 draws each, and as many again for their shadow.

**The game's scene data** (runtime addresses, `work/scratch/prc/stadium.py`): scene at `[0x3fe2510]`, its table at +0x138: 64 bytes
a mesh (box, centre, radius, mesh at +0x30). Mesh: model +0x88, first piece +0xa8 and count +0xac, size on screen +0xf0. Model:
geometry +0x138. Geometry: pieces +0x60, their table +0x68 (16 bytes each, second word a record: index count and first index at the
16-bit offset in +0x2c), first drawable +0x1c8 (index buffer at +8: count +8, address +0x10).

## 2026-12-25 – A recording that hung the GPU at every replay (Kyty 0065)

`rec-20261225-022540` (wide view after a hit) hung the GPU a second into each replay. Breadcrumbs: an indexed indirect draw of
`vs:9fc2976c`. Its record comes from the game's frame memory: the CPU writes {156 indices, 0 instances, 0, 0, 0}, a compute
program adds the instance count, the draw follows. The GPU's copy held {`bee5cd52`, 40, ...}: a matrix another compute program
had left in that block, with the count added on top, so 3.2 billion indices.

Two mistakes of the player, none of the port:

1. **It guessed who wrote a changed byte.** Bytes the GPU owns that changed counted as Kyty's readback and never reached the
   GPU. Here the game had reused the block. The recorder now notes Kyty's own writes (`TryWriteBacking` is the only way they
   take), so new recordings say it exactly.
2. **What the GPU wrote stayed when the frames started again.** The game wrote the values the block held before, so the
   recording had no change to replay, and from the second pass on the block held the end of the pass before. Every pass now
   begins with the recorded memory.

**Checked** (`wb/rewind.sh`, `wb/newfmt.sh`): impossible draws in 6 s 32 -> 0; 97 passes with every draw in, no hang; a
recording in the new format plays with default switches; the two older recordings play as before, their settled frames within
3 %. None of the ten optimisations made a difference when switched off (`wb/sane.sh`): the live game's path is not involved.

## 2026-12-25 – The first match profile without AnyDesk: what really limits the slow seconds

`profiles/run-20261225-020156`: 13 minutes, AnyDesk disconnected from 1:00 to 12:50 (`other-programs.csv`,
`work/scratch/anydesk_split.py`). The same pitching view (1,245 draws), command thread per frame:

| | with AnyDesk (`run-20261225-004341`) | without | replay, game closed |
|---|---:|---:|---:|
| draws, ms (µs each) | 8.0 (6.4) | 5.3 (4.2) | 4.7 (3.8) |
| dispatches, ms | 3.0 | 2.3 | 1.65 |
| busy in all, ms | 13.3 | 11.4 | 8.6 |

So most of the gap between a match and a replay in draws is AnyDesk; the game's own threads cost ~0.6 ms there. Command-thread
times of matches profiled over AnyDesk are too high by about half.

Slow seconds (< 56 fps) between 60 and 770 s, by what holds them (`work/scratch/slowclean.py`):

| limited by | seconds | time lost |
|---|---:|---:|
| GPU (mean 16-25 ms a frame, 950-1,620 draws) | 33 | 7.1 s |
| command thread (mostly 1,300-2,090 draws) | 27 | 5.1 s |
| single long frames | 19 | 3.1 s |

`pace.csv` books the GPU time of two frames on one picture and none on the next: use means of `gpu_busy_us`, not medians.

## 2026-12-25 – A 334 ms freeze: the stadium's lighting baked in one frame (game patch `background_bake_*`)

**Seen:** `profiles/run-20261225-004341`, 78.57 s: one game frame of 334 ms, 53 submits each with a wait for the GPU, 25,672 draws.
The same at a half-inning change ("Lineup intro.", 291.4 s of `run-20261224-182939`, 341 ms).

**Cause:** the lighting bake of the walk-up freeze (`walkup_light_*`), asked for from another place. Every request that has to
start a bake wrote "all steps in one frame" into its flags, forced or not, and a request that found a bake running made it
finish in one frame. Only the batter-up request had been patched.

**Built:** three patches (`patches/01.018.000.toml`, sites 7-8): without force a bake runs one step a frame, as after every play.
Forced requests and a scene's first bake still run at once. The stub also notes who asked;
`tools/bake_watch.py`, started by `profile-run.cmd` only, writes every bake to `bakes.csv` of the profile.

**Checked:** the game loads, reaches the menu and plays a match (`hybrid-run-bake1`). All three unforced requests there were a
scene's first bake, so the game ran them at once as before.
A burst of forced bakes (0x21aa62f, ~10 s, one or more a frame) comes before the match starts (252-262 s) and the pictures keep coming at 60 fps (median 16.7, p95 18.1 ms).

**In a match** (`profiles/run-20261225-020156`, 13 minutes, `bakes.csv`): the case came up at 276.4 s (asked from 0x14fe1fd) and
506.2 s (0x14f2d1a). Both bakes ran one step at a time over 0.9-1.3 s; worst picture 24 ms, and 64 ms at the second, which is a
cut. Before: 334 and 341 ms in one frame.

**Left:** a scene's first bake still runs at once, as the game wants it: 438 ms at 659.5 s (0x21ebdbf) and 329 ms at 671.2 s
(0x1510570).

## 2026-12-25 – An 89 ms frame at the first pitch: an old picture saved before it was cleared (Kyty 0064)

**Seen:** `profiles/run-20261224-235843`, 89.52 s: one 89 ms frame of the command thread, four game threads blocked for 60 ms of
it. 35,514 pages (139 MB) were protected in it, 29 ms went into one copy
(`work/scratch/symstack.py`, `strs.py`: a depth target's lookup -> `FreeImage` -> `MaterializeOwnedBytes` ->
`PrepareImageBytes`). 85 ms at 102.6 s of `run-20261224-175156` was the same.

**Cause:** the game uses one block of memory (from `0x1388420000`) in turn for baked colour pictures and shadow maps. When a depth
target took the block, the port first saved the older picture from its image into a buffer, "those bytes exist nowhere else", and
before that uploaded what the CPU had last written there. The draw then cleared all of it. A console copies nothing.

**Built:** (1) `KYTY_DEPTH_REUSE_DISCARD`: the lookup for a draw that expects to clear its depth leaves the older pictures alone.
When the target is acquired and the clear covers it, it simply takes their bytes over; otherwise the copies are made there, as
before. Any other lookup in between makes them first. (2) When a picture does have to be saved and its texels fill its memory (no
padding, one level), the CPU's bytes under it are not uploaded first: the save replaces every one of them.
`KYTY_ALIAS_LOG=1` names every save.

**Checked:** finished pictures with the switch off and on are the same bit for bit (two recordings, `wb/alias3.sh`); 0
mismatches of the "clear begins a new pass" check, now also made for these. Menu loading: an 8 MB save takes 0.6 ms instead of
3.2. In a batter close-up 1,950 copies a second (256 KB each) are gone; its frame time stays the same within noise (18.2 and
18.4 ms, five pairs), the command thread's 11.3 -> 11.0 ms.

**Match** (`profiles/run-20261225-004341`, exhibition, compared with `run-20261224-235843`): the same case came up again (a
75.8 MiB D16 4096x12288 shadow map replaced by an 8192x8192 one at the first pitch), its save now takes 1.45 ms, and 150-1,300 MB
of older pictures every 10 s are no longer copied. With the grass patch below: pictures over 33 ms 24.2 -> 17.2 a minute,
over 25 ms 71.6 -> 55.6, 57.8 -> 57.7 fps (90-186 s). The picture is the same with the switch off and on in a demo match
(`hybrid-run-light1`, 33 pictures).

## 2026-12-25 – Four stalled frames after every pitch: the game measured its grass again (game patch)

**Seen:** `profiles/run-20261224-235843`: ~0.7 s after each cut to the pitch, 3-4 frames in a row take 33-38 ms (90.4, 97.4,
108.2, 120.2, 127.4, 141.4, 174.1, 182.9, 203.6, 219.7 s; 33 of the 65 pictures over 33 ms). The command thread works 18-19 ms in
them and the GPU 14: together the length of the frame. The two do not overlap there.

**Cause:** the game's main thread submits, waits until the GPU has finished everything (DrawSync) and reads a value the GPU
just computed (`mlb26.exe+0x17b76c4`, 5 ms more), then builds the rest of its frame. Known since 2026-12-11 (FINDINGS, "Gameplay
spikes", results 1-7) as "a colour average after each pitch"; only its GPU time had been worked on. The code (0x22a21f0) shows
what it is: the average colour of the **field's textures** (grass01, grass02, dirt, ...: 9-12 elements, up to 4096x4096 pixels), for
the lighting, measured again in each of the four steps of the lighting bake after every pitch. The textures come from files and
are set once.

**The result never changes:** all elements hold the same bits in two recordings of one match
(`work/scratch/fieldavg.py`), and the first measurement while the stadium loads gives the same bits as the recording of a match
in it two days earlier (0.31148 0.11434 0.04238 0.99896; `work/scratch/grass/live.py` reads them in the running game).

**Built:** game patch `field_average_*` (seven sites, `patches/01.018.000.toml`): an element that gave the same bits three times
in a row is not measured again; with none to measure there is no submit and no wait. Everything the game does with the values
still runs. Per match that leaves the two measurements while loading and one frame after the first pitch.

**Checked** in the menu, whose stadium goes through the loading ones: two waits as before, the counts go 0 -> 1, the values are
those of the recording. A copy of the program that skips from the start (`grass/skiptest.sh`): no wait, no wrong value, the
menu runs.

**Match** (`profiles/run-20261225-004341`): the field was measured three times (51.2 and 52.0 s while loading, 78.9 s with a
lighting bake) and never after a later pitch; the four stalled frames are gone. The player: the field's colours look right.

## 2026-12-24 – A frame of 17 ms was shown for 33: late pictures no longer wait for a 60 Hz clock (Kyty 0063)

**Seen:** `profiles/run-20261224-182939`, 90-328 s (`work/scratch/gaphist.py`): the times between two pictures were 16.7 ms
(12,913), 33.3 (603), 50 (23) and hardly anything else, although the frames themselves took 17-24 ms where it is heavy. The
603 were finished 23 ms apart (median) and missed their turn by 3.7 ms.

**Cause:** Kyty showed pictures only at the steps of a fixed 60 Hz clock of its own. It belongs to no display: the picture
goes out without waiting for the monitor anyway. A picture that misses a step by 1 ms waited 15.7 more. The game does not
know that clock (it imports no vblank function or event); it starts its next frame when a picture has been shown (waits on
the flip event, 11.8 ms a frame), so it lost that time too.

**Built:** `KYTY_PRESENT_WHEN_READY`: a finished picture is shown at once, but never sooner than 1/60 s after the one before,
as a console does on a display with a variable refresh rate. The finished picture wakes the presenting thread (before, a
frame cap polled every 0.5 ms). A game that asks for every 2nd refresh still gets it.

**What it gives:** the last three matches' recorded times, shown by the new rule (`work/scratch/vrrsim.py`; a lower bound,
the game would also have started its next frames earlier):

| match | over 33 ms, clock | at once | change from frame to frame, clock | at once |
|---|---:|---:|---:|---:|
| 18:29 (0061) | 569 | 83 | 1.68 ms | 0.52 |
| 17:51 (0060) | 138 | 45 | 1.19 ms | 0.63 |
| 16:40 (0059) | 783 | 169 | 2.35 ms | 1.11 |

**Checked** in the menu with 4 ms more command-thread work a frame (`KYTY_LIVE_TEST_CP_SPIN_US=4000`), alternating, 40 s each:

| | clock | at once |
|---|---:|---:|
| fps | 57.5, 50.1, 51.9 | 58.0, 55.5, 51.4 |
| pictures shown for over 33 ms | 93, 375, 299 | 0, 0, 0 |
| 99th percentile, ms | 33.5, 33.7, 33.7 | 21.9, 23.2, 23.6 |
| from the game's submission to the screen, ms | 31.0, 25.9, 24.7 | 21.9, 17.8, 16.5 |

Without the extra work the menu runs at 60 fps either way. No cost elsewhere: replays with the window off the screen take
17.38 and 17.42 ms (wide shot, six rounds), 18.24 and 18.23 ms (two batters, three rounds).

**Note for reading old profiles:** a "33 ms gap" before this entry can be a 17 ms frame. A steady 20 ms scene now shows 20 ms
per picture, so more pictures are over 18 ms and far fewer over 25. What is over 33 ms from here on is a real stall.

**In a match** (`profiles/run-20261224-235843`, 60-221 s, against the 0061 match, both with AnyDesk compressing): pictures over
33 ms 143 -> 24 a minute, over 25 ms 161 -> 72, change from frame to frame 1.68 -> 0.59 ms, 57.0 -> 57.8 fps.

## 2026-12-24 – Textures were evicted with 1.3 GB of video memory free; known fills are searched (Kyty 0062)

**Seen:** `profiles/run-20261224-182939`: single frames of 37-54 ms at cuts (220, 279, 291, 303 s; `work/scratch/late.py`) drew
65-153 textures again that the image collector had freed, 100-260 MiB per 10 s. The caches planned with the driver's budget minus
an eighth, and the collector starts at 93 % of that: 5.8 GB, where the driver allows 7.1.

**Built:** `KYTY_VRAM_RESERVE_MB=448`: a sixteenth stays in reserve, and a sixteenth above that for bursts, as before. The mark is
now 6.2 GB. `KnownFills` (`cache/knownFills.h`): the GPU fills nothing has overwritten are sorted by address, and a small bitmap
answers most questions without the lock.

**Checked** on the installed DLL: `known_fills_tests`; the three recordings with `KYTY_TEST_DISCARD=40` (no stop), and without it
one frame of each against its reference: no pixel differs. Menu with 768 MiB more in use (`KYTY_DISPATCH_AHEAD_MB=1024`), old
reserve and new: 55.7 and 56.2 fps, textures not built ahead for want of room 542 -> 291, usage up to 6,211 MiB without a stall.
Known fills in the menu: 89 -> 1 µs of command thread a frame.

**No slower** (alternating with the 0061 DLL): wide shot 17.44 ms (17.56; six rounds, AnyDesk idle), two batters 22.22 (22.41; three
rounds, AnyDesk compressing).

**In a match** (`profiles/run-20261224-235843`): textures evicted and drawn again at most 19 and 4.4 MiB in 10 s (57-182 and
38-261 MiB in the match before), usage up to 6,241 of 6,253 MiB, and no long stall from the collectors.

## 2026-12-24 – AnyDesk takes a fifth of the command thread's speed; profiles now record other programs

**Seen:** `profiles/run-20261224-182939`: for 0.2-2.5 s at a time every part of the command thread's work took 1.2-1.5 times as
long, with the same draws (283-291 s: 4.4 µs a draw, then 5.6; `work/scratch/slowseconds.py`). In replays too, 3-19 % of the
frames.

**Cause:** the other half of the command thread's core was busy then (`work/scratch/lpbusy.cpp`, `lpjoin.py`: correlation 0.68
at one time offset, 0.00 at the others; busy 0.40 in normal frames, 0.79-0.85 in slow ones). `KYTY_CPU_RESERVE` keeps the game's
own threads off that core, not other programs. **AnyDesk compresses the picture on the CPU: 2.5 processors while it moves**
(`whoelse.cpp`). Two batters, same build, the replay's window on the screen or outside it, where AnyDesk has nothing to send;
later on the screen again, with AnyDesk idle:

| | AnyDesk compressing | outside the screen | AnyDesk idle |
|---|---:|---:|---:|
| frame, ms | 22.35, 22.57 | 17.72, 18.26 | 18.88, 19.35 |
| command thread, ms | 16.8, 16.5 | 12.6, 12.4 | 12.6, 12.6 |

So the matches and replays of that evening are ~4 ms a frame slower than the port is. Parsec compresses on the graphics card and
is installed on this PC too.

**Holding that half does not pay** (`holdlp.cpp`): a high-priority thread asleep in MWAITX there keeps everybody out and the slow
stretches vanish (10 % of the frames -> 1 %), but the median frame costs 10 % more (15.5 -> 17.3 ms). The processor keeps the
core split in two for a thread asleep in user mode: stores run as slowly as beside a busy thread (`smtcost.cpp`: 0.29 ms alone,
0.47 beside MWAITX or a busy loop). Only a processor Windows itself put to sleep gives its half back.

**Built:** `tools/thread_sampler.cpp` writes `other-programs.csv` (twice a second: processors used by the game and by others, the
two halves of the command thread's core, the busiest programs) and `thread-samples-waits.csv` (what the game's own threads
waited for); section 9 of `tools/run_report.py` sums the first up and warns when a run cannot be compared.

## 2026-12-24 – The long stalls at cuts were video memory: collectors and growing buffers (Kyty 0061)

**Seen:** `profiles/run-20261224-175156`, the match with 0060. Its worst stalls (872 and 398 ms at 137 s, 145 at 84 s, 120 at
138 s, 85 at 102 s; `work/scratch/around.py`, `alloc.py`):

1. **The buffer collector waited for the GPU** (226 + 51 + 5 ms of samples there): it compared all usage with the budget, also
   the ~300-650 MiB that are free inside the allocator's blocks. With images filling their 90 % that was over, so it took
   buffers unused for two frames, and copied those the GPU had written back first. Now both collectors count that space as
   free, until the driver's own budget is close; then the image collector frees a bounded step a frame.
2. **Above the budget the image collector freed everything down to its mark at once**, 580 MB of textures the next cuts needed.
   Same cause, same fix. A texture that could not be built ahead for want of room is now tried again once there is some.
3. **Growing buffers** (~440 ms of driver allocation in the 872 ms): when the GPU touches memory just past a buffer, Kyty makes
   a new one of exactly the needed size and copies the old one over. In steps of 50-300 KiB, that made 124 buffers of 16-84 MiB
   in one frame of loading, 4.6 GiB, all alive until the GPU was done with the frame; above 64 MiB each is a driver allocation
   of its own. A buffer that grows now takes room for more (`KYTY_BUFFER_GROWTH`).

**Checked:** `vram_budget_tests` (new cases); start to menu, one build with the switch off and on:

| one loading frame | off | on |
|---|---:|---:|
| buffers of 16 MiB and more | 124, 4,646 MiB | 52, 2,382 MiB |
| driver allocation, ms | 85 | 35 |

A full card in the menu (`KYTY_VRAM_BUDGET_MB=5300`), 0060 against this: textures built again after being evicted 1,033 -> 5,
waits for the GPU 123 -> 62 ms. The three recordings with `KYTY_TEST_DISCARD=40`: no stop, pictures as before.

**No slower** (alternating with the 0060 DLL): wide shot 18.76 ms (18.89), two batters 22.40 (22.30), menu 57.1 and 58.4 fps (57.8
and 58.0; the PC was slower that evening for every build).

**In play** (`profiles/run-20261224-182939`, exhibition, AnyDesk; play without loading, `work/scratch/playcmp.py`): the buffer
collector never ran, the driver's allocations took 112 ms in the whole match (573 with 0060), and the 872 ms stall is gone.
Presented frames over 50 ms: 6.1 a minute (0060: 9.4), over 100 ms: 0.8 (1.8). 57.0 fps (57.6 in 0060's shorter match).

## 2026-12-24 – Camera cuts: textures are built when the game has loaded them (Kyty 0060, AnyPS5 0006, game patch `texture_ready_advise_*`)

**Seen:** `profiles/run-20261224-164005`, an exhibition match (331 s, 190 hitches). At a camera cut one frame created
600-1,550 images and uploaded 350-918 MB: 50-370 ms. The PS5's GPU samples a texture where the game loaded it, so there a
cut costs nothing. The port did three things of its own at a cut (`work/scratch/imgflow.py`, `cuts2.py`, `cuts3.py`: of the
command thread's time in the 57 cut frames of 33 ms and more, 30 % were textures and 4 % the shader check):

1. **It learned of a texture only when a draw sampled it**, long after the game had loaded it. Every loader of the game ends
   in 0x797870 ("this detail level is the current one"), when the texels are in memory and the descriptor is complete. The
   game patch calls `madvise(T#, 32, MADV_WILLNEED)` there, and the command thread builds the image when it has nothing else
   to do (`cache/textureAhead.h`).
2. **It threw textures away that the next cut needed:** Kyty's preset frees images unused for 600 frames, and above 75 % of
   the video memory budget (4.8 GB; the menu alone uses that) those unused for 30. Now nothing goes for its age, the
   collector starts at 90 %, and memory free inside the allocator's blocks counts as free. In return the images of textures
   whose memory the game has freed are freed at once (the free was already announced, Kyty 0058).
3. **It checked a new shader variant on the command thread:** `KYTY_HIDDEN_VERTICES` makes a variant of a pixel program the
   first time a scene needs it, and `spirv-val` alone takes 45-55 ms for a large one: three single stutters in that match
   (160, 233 and 265 s). Variants (also `KYTY_STRIP_MESH`'s) are now made on another thread; the draw runs as usual until then.

**Checked:** start and menu:

| start to 60 s of menu | before | now |
|---|---:|---:|
| images a draw had to create | 2,958 | about 730 |
| images built ahead |  | 9,239, 2.2 GB, 330 ms of the command thread's idle time |
| images evicted in the menu | 1,209 | 0 |

Of those a draw still creates, ~400 are made by the GPU itself while loading (the players' composited uniforms: 102 images of
2048x1024) and ~240 are drawn right after they were loaded. The three recordings with `KYTY_TEST_DISCARD=40`: no stop; their
pictures: no pixel differs from the references outside the Afterburner overlay. `vram_budget_tests`: passed.

**No slower** (alternating with the 0059 DLL, 4 rounds each, over a remote session, which slows both): wide shot 18.97 ms
(before 19.10), two batters 22.26 (22.54); menu 59.6 fps, p95 19.0 ms (59.9, 18.3).

**In play** (`profiles/run-20261224-175156`, exhibition, AnyDesk; play without loading, `work/scratch/playcmp.py`):

| presented frames, a minute | 0059 | 0060 |
|---|---:|---:|
| fps | 54.8 | 57.6 |
| over 25 ms | 283 | 89 |
| over 33 ms | 122 | 39 |
| over 50 ms | 9.8 | 9.4 |

The long ones stayed: they were memory, and partly this change's own doing. See Kyty 0061.

A game patch whose stub ends inside an old instruction makes the relinker stop with "Cannot decode instruction"; the old
`mlb26.exe` stays. Fill a stub to the end of the function it replaces.

## 2026-12-24 – The waits left after 0058: copies of freed bytes, shared pages, the frame's memory (Kyty 0059, game patches `batch_pages_*`, `frame_memory_advise_*`)

**Seen:** `profiles/run-20261224-120650`, the match with 0058: 11,911 waits, 41 s over all threads. Three causes, all of
them memory whose contents had ended (`work/scratch/leftover.py`, `beside.py`, `mainarena.py`):

1. **An early copy was already under way** (`KYTY_READBACK_EAGER_WRITES`): 4,126 waits of batch jobs, 10.4 s. The free
   dropped the GPU's bytes, but not those a copy had taken over, and the page waited for the end of that copy's recording.
   Now a free also takes its bytes out of the copies under way, on the thread that frees. A copy with nothing left ends at
   once; only its staging slot stays taken until the GPU is done with it. Pages that are copied early only because the CPU
   wrote to them are forgotten when their memory is freed; pages something reads stay.
2. **Two batches on one 4 KiB page**: 1,568 waits, 5.3 s. The game asks for 4-byte alignment. Game patch `batch_pages_*`:
   the three buffers of an instance batch get whole pages; every other buffer is allocated as before.
3. **The main thread, 15-20 ms at a time**, in a scene the GPU is busy with: 2,126 waits, 15.2 s, all in two areas of 30 MiB
   exactly 30 MiB apart. They are the game's linear memory for a frame's short-lived data, used in turn; the GPU writes
   pieces of 1,072 bytes into them, and two frames later the CPU writes over them. Game patch `frame_memory_advise_*`: where
   the game empties an area (0x7576e0) it now calls `madvise(start, used, MADV_FREE)` first.

**Checked:** the three recordings with `KYTY_TEST_DISCARD=40`, which now also makes random GPU pages read-hot and stops or
shortens the copies under way from another thread: up to 430 stopped and 440 shortened a second, no stop. Menu with `KYTY_DISCARD=2` (nothing dropped, reads of freed bytes counted): 0 reads. Pictures of the three
recordings: no pixel differs from the references outside the Afterburner overlay (top left).

**No slower:** menu (last 40 s, `work/scratch/menufps.py`) and two recordings, alternating with the 0058 DLL:

| | before | now |
|---|---:|---:|
| menu: fps / p95 / p99, ms | 58.1-59.5 / 18.9-19.9 / 22.0-22.9 | 59.9 / 18.3 / 19.9 |
| wide shot, 3 rounds: settled frame, ms | 17.70 | 17.50 |
| two batters, 6 rounds: settled frame / median p95, ms | 18.71 / 21.1 | 18.50 / 21.3 |

The recordings hold no frees, so they show that the change costs nothing, not what it gains.

"Kyty discard" now also prints freed blocks of whole pages (2,500 a second in the menu: the batches) and the early copies
stopped and shortened; `slow-faults.csv` says for waits on a copy under way too whose bytes the page held.

**In play** (`profiles/run-20261224-164005`, an exhibition match over AnyDesk, 331 s; no stop): 55.9 fps, median 16.7 ms, p95
23.1, p99 33.8; 190 hitches (34 a minute; 57 with 0058, 98 with 0057).

| waits | 0057 | 0058 | 0059 |
|---|---:|---:|---:|
| of 0.5 ms or more, all threads | 38,623, 99 s | 11,911, 41 s | 8,567, 23 s |
| batches (B + C) |  | 6,045, 16.8 s | about 160, 0.3 s |
| the frame's memory (`0x20b0.../0x20ce...`) |  | 2,125, 15.2 s | 141, 0.4 s |
| at least one thread waits, ms per frame of 24-60 ms | 8.24 | 3.20 | 1.17 |

What is left is family A (jobs read half-float arrays the GPU wrote): about 17 of the 23 s.

**Not faster in the middle:** frames of 900-1,199 draws took 18.5 ms (16.7 with 0058), with 7.7 ms of command thread for the
draws instead of 4.2. The 0058 match spent that band in one calm view (4 ms, the same for minutes); the 0057 match needed
6.0. The patches are not the cause as far as it can be measured: the discards cost 6 us a frame (`work/scratch/cpfn.py`),
and the menu, the same scene in both builds, needs 7.2-7.3 ms where 0058 needed 7.6. AnyDesk was capturing the screen.

## 2026-12-24 – Freed memory is no longer waited for (Kyty 0058, AnyPS5 0005, game patch `heap_free_advise_*`)

**Seen:** `profiles/run-20261224-111904`, a match with 0057 (386 s; 53.5 fps, median 16.8 ms, p95 26.0, p99 42.5; 627
hitches, 15.0 s lost). `slow-faults.csv` has 38,623 waits of 0.5 ms or more. How long at least one thread waited, per
frame, by the game code that touched the memory (`work/scratch/sfwall.py`):

| ms a frame | frames < 17.5 ms | 17.5-24 ms | 24-60 ms |
|---|---:|---:|---:|
| all of them | 0.85 | 3.62 | 8.29 |
| B: jobs fill an instance batch (exe+0x21e68f5, +0x21e6943) | 0.25 | 0.89 | **5.03** |
| A: jobs read half-float arrays a compute shader wrote (+0x186b695) | 0.18 | 1.15 | 1.47 |
| C: the main thread copies a batch's draw arguments (+0x222ff24) | 0.24 | 0.51 | 0.36 |

**Cause of B and C.** An instance batch is a block of the game's heap: allocated, filled by a compute shader or by CPU
jobs, drawn, freed. A new batch gets the memory of an old one whose bytes the GPU wrote. On the PS5 the CPU just writes
over them. Here they are in graphics memory and the page belongs to the GPU, so the first write waited until the GPU's old
bytes had been copied back, though nobody reads them again (1.7 ms median, 12.6 ms p95; 3 % of it the round trip to the
command thread, the rest the copy).

**Fix, at the root: the game says when contents end.** Its heap's free returns the block's exact size, so the patched free
now calls the PS5's `madvise(block, size, MADV_FREE)` ("contents no longer needed"), through an import no code used.
AnyPS5 passes it on and Kyty drops the GPU's ownership of exactly these bytes. No page protection changes at the free (that
would cost the command thread): the pages are released, up to 1 MiB around it, at the first CPU access, which then costs one
round trip and no copy. GPU bytes of a neighbouring block on the same page stay the GPU's, so such a page still waits.
A discard runs in order before any submission made after the free, so it cannot drop newer GPU bytes.

**Checked:** three recordings with 40 random pieces of GPU memory discarded in every frame (`KYTY_TEST_DISCARD=40`, up to
1,400 a second, up to 36,000 pages released in 10 s): no stop. Pictures with normal settings equal the references in every
pixel. The menu frees ~1,000 blocks a frame, none of them in memory the GPU wrote, so it cannot show the gain.

**Also:** 0057 confirmed in this match: 96-97 % of the texture sets were kept after new images (80 % with 0056).
`slow-faults.csv` now says whether the touched byte was the GPU's or only lay beside GPU bytes (`page_gpu_bytes`,
`byte_gpu`).

**In play** (`profiles/run-20261224-120650`, 421 s): 56.2 fps, median 16.7 ms, p95 24.6, p99 33.6; 400 hitches, 10.3 s
lost; no stop. Waits of 0.5 ms or more: 38,623 -> 11,911 (99 -> 41 s over all threads). Up to 11,000 freed blocks (1 GiB)
dropped in 10 s for 11 ms of command thread. This match drew less (1,005 draws a frame instead of 1,603), so only frames
with the same number of draws compare (`work/scratch/bins.py`, from 130 s on; before -> after):

| draws a frame | frames | batch waits (B + C, all threads), ms | p95, ms | p99, ms |
|---|---:|---:|---:|---:|
| 600-899 | 736 / 6,917 | 11.47 -> 1.03 | 20.3 -> 17.6 | 36.2 -> 21.6 |
| 900-1,199 | 591 / 5,776 | 5.42 -> 0.83 | 24.9 -> 17.7 | 43.9 -> 20.2 |
| 1,200-1,499 | 1,156 / 1,233 | 3.02 -> 2.55 | 24.1 -> 26.8 | 34.7 -> 36.3 |
| 2,100-2,399 | 168 / 452 | 6.62 -> 0.04 | 43.1 -> 30.7 | 69.2 -> 33.1 |

The waits are the direct measure; the frame times also hold what else differed between the matches. The median of the
heaviest group did not move (22.6 / 24.7): it is not made of waits.

**What is left of B and C** (6,045 waits, 16.8 s): 4,126 waited for an eager copy (`KYTY_READBACK_EAGER_WRITES` copies
pages early that jobs often write to), 1,568 touched a byte beside a neighbouring batch's GPU bytes on the same 4 KiB page.
Both are in FINDINGS.md.

## 2026-12-24 – Only the texture next to a new one is looked up again; the profile logs every long wait (Kyty 0057)

**Seen:** `profiles/run-20261224-093922` (the full game, 275 s, 12 pitches, with 0056): 56.3 fps, frame median 16.7 ms,
p95 23.0, p99 38.8, 375 hitches, 9.0 s lost to them. What the slow gameplay frames (24-60 ms, 440 of them) have more of
than the others, mean per frame (`work/scratch/hvy.py`):

| | other frames | slow frames |
|---|---:|---:|
| page-fault handling, summed over all threads | 2.2 ms | 25.7 ms |
| of all threads' readbacks (`wait.ReadMemory`) | 4.5 ms | 27.9 ms |
| page faults | 39 | 291 |
| command thread idle | 1.8 ms | 8.1 ms |
| command thread, draw commits | 6.6 ms | 10.3 ms |

**1. The commits.** 0056 keeps a texture set unless a new image lies on the same 1 MiB as one of its textures. Many draws
share a few textures, so one image on such a page still made most sets look up all their textures. Now only the texture
on that page is looked up again (`TextureBindingMemo::RevalidateBinding`, the check single textures already had); the
first set that asks leaves the answer for the others. When another texture has taken the shared entry, the set asks with
its own copy of the description; without that, 63 % of the wide shot's sets still looked up everything.

Replays with `KYTY_TEST_IMAGE_REGISTRY_BUMP=2` (every frame changes the pages of ~20 textures in use), three alternating
rounds:

| command thread, ms a frame | no new image | 0056 (`KYTY_IMAGE_SET_PAGES=pages`) | 0057 |
|---|---:|---:|---:|
| wide shot | 14.8 | 17.1 | 14.8 |
| two batters | 12.4 | 13.5 | 12.6 |

`KYTY_IMAGE_SETS=verify`: 0 mismatches in 2.5 million checks of the three recordings and 2.8 million of a start to the
menu (10,500 sets kept after real new images, 3 resolved again). Pictures at pass 3 equal the references in every pixel.

**2. The waits, the larger part, are not explained yet.** Game threads touch memory the GPU owns and wait for it, and the
command thread then has nothing to do. The profile could not say which memory or which game code. A profile or F12
capture now writes `slow-faults.csv`, one line for each such wait of 0.5 ms or more (game code and callers, address,
thread, the way it waited, the GPU program before the last mark), and section 8 of `report.txt` ranks them. It costs
nothing in normal play.

**In play** (`profiles/run-20261224-111904`): 96-97 % of the sets kept after new images; what the waits are: 0058, above.

## 2026-12-24 – Camera cuts and pitches: one new texture no longer makes every draw look up its textures again (Kyty 0056)

**Seen:** `profiles/run-20261224-091530`: at camera cuts and after a pitch the command thread's draw commits take 13-15 ms
a frame instead of 5-6. A draw costs 6-6.5 µs instead of 3.65, and a frame looks up ~10,000 textures instead of almost none.

**Cause.** A draw's textures are resolved once as a set and reused while nothing about them changed (`KYTY_IMAGE_SETS`).
But a new image *anywhere* counted as a change for every set, since it could lie where one of the set's textures is found.
At a cut images come and go in every frame, so every set was resolved again in every frame ("ImageSets ... registry":
14,000-19,000 sets in 10 s with cuts, 0 without).

**Fix (`KYTY_IMAGE_SET_PAGES`, on by default).** The texture cache already counts changes per 1 MiB of guest memory, and
the lookup of a single texture relies on that count. A set now notes the counts of its textures' pages; after a new image
it compares them, and only a set with a change on one of its pages is resolved again. The log shows both: "registry N
(held M)", M being the sets that were kept.

**Measured in replays**, where nothing new appears, with `KYTY_TEST_IMAGE_REGISTRY_BUMP=1` (every frame counts as one with
a new image), three alternating rounds:

| command thread, ms a frame | no new image | one a frame, before | one a frame, 0056 |
|---|---:|---:|---:|
| wide shot | 15.3 | 17.2 | 15.0 |
| two batters | 12.4 | 13.7 | 12.5 |

**Exact:** `KYTY_IMAGE_SETS=verify` resolves every set anyway and compares: 0 mismatches in 2.5 million checks of the three
recordings and 2.9 million of a start of the game to the menu, where 9,300 sets were kept and 2,100 resolved again after
real new images. Pictures at pass 3 equal the references outside RivaTuner's overlay.
**In play** (`profiles/run-20261224-093922`, the full game): about 80 % of the sets were kept after new images, but the
slowest frames still looked up ~10,000 textures: 0057, above.

## 2026-12-24 – The stutter after every pitch: the lighting average runs 2.4 times faster (Kyty 0055)

**Seen:** `profiles/run-20261224-061321`: after every pitch about four frames in a row take 35-42 ms. In each, the game
waits 12.0-12.5 ms for a colour the GPU computes (29 such waits; FINDINGS.md, "Gameplay spikes"). The time is that of one
compute shader, `9a088ba48cbe3047`, which averages images of up to 4096x4096 pixels: 7 dispatches, 15.4 ns a workgroup.

**Where its time goes.** A small Vulkan program (`work/scratch/avg/bench.cpp`) times the shader and variants of it alone, on
random images, and compares the results. The suspects of December 11, the five atomic additions a group makes to the same
addresses, cost little (without them 5.05 instead of 5.15 ms). About 70 % is the loop in which lane 0 adds up the 64 values
of its group: every pass decided by a vote over all lanes whether to go on, and checked four addresses.

**Fix, for every compute shader (`KYTY_CONSTANT_LOOPS=1`, `FindConstantLoops`).** When a loop's number of passes follows
from constants alone (at most 64), all lanes decide alike, so the vote goes and the driver is told to unroll a small loop.
Then all addresses are constants and the checks go too. In the three recordings and the menu the rule meets five programs:
this one, `c9e1411b`, `e2b0a639` (unrolled), `10f2a7a6` and `f7c13e41` (vote only).

| one dispatch of 512x512 groups, GPU | before | 0055 |
|---|---:|---:|
| as the game runs it (whole waves) | 4.15 ms (15.8 ns a group) | 1.74 ms (6.6 ns) |
| as split waves (small dispatches) | 5.19 ms | 2.77 ms |

**Exact:** the sums are the same bits in every run. The final average varies rarely, before and after: the game's program
reads the sums when the last group has counted itself, while others may still be adding (about 1 in 400 runs before, 1 in
60 now, by less than 0.001 %). Pictures at pass 3 of all three recordings equal the references outside the overlay of
RivaTuner, which was on. New test: `shader_recompiler_compute_tests --constant-loops-only` (also that a loop whose bound
is read from memory is left alone).

**In play** (`profiles/run-20261224-091530`, the demo game): the waits after a pitch are 5.1-5.7 ms instead of 12.1-12.4,
in every burst. The frames of a burst still take 27-37 ms; FINDINGS.md, "Gameplay spikes", has what is in them.

**Also confirmed:** the user played an RTTS match with 0054 with "virtually no graphical glitches" (`work/scratch/match-0054`):
the crowd's table had 1,115 entries, tables held by GPU writes were read back instead of left empty, five reused view
handles were caught, and up to 164,661 stores over GPU-owned bytes in 10 s caused no flashes. That covers what 0052, 0053
and 0054 left to confirm at normal speed.

## 2026-12-24 – Faces on shirts and seats: the crowd's texture table has more than 1,024 entries (Kyty 0054)

**Seen:** in an RTTS match, crowd shirts and stadium seats with skin, hair and purple patches (two RenderDoc captures,
`work/scratch/rtts-0053`), and red flashes too short to capture.

**Cause of the wrong textures, from the second capture.** Each person and seat carries two texture numbers (vertex output
4, word 1: high and low half) into the game's T# table. Our texture heap held 1,024 entries and sent larger numbers to its
last one. The frame's depth pass uses numbers up to 1,086: 23 different ones above 1,023, in 36 drawn instances. Slot
1,023 of the heap is a woman's face and hair atlas with a purple square: exactly what the shirts and seats showed. What
the slot holds depends on the match: in the recorded close-ups (1,112 entries) it is a pale lilac shirt, which many
spectators wore unnoticed. The wide shot's table has exactly 1,024 entries and was right.

**Fix.** The heap holds up to 4,096 entries; a larger table is reported ("has N entries, the heap holds the first 4096").
Alone this cost 0.4 ms a frame in the wide shot: every check of a heap filled and compared all slots, ~80 times a frame,
mostly for a table of 3 entries. Now only the table's own slots are touched.

**Table not readable.** The same session's log has four tables "not readable" at scene changes, the first at the start of
gameplay (none in the two sessions before it): the GPU had written their bytes and they were not back in guest memory. The
heap was then all empty slots, so crowd and seats were drawn without textures for that frame. Now the write is finished and
read back first, as for the other resource tables ("held GPU writes: read back"). A possible cause of the red flashes,
**not proven**.

| settled frames, ms, 3 alternating rounds | 0053 | 0054 |
|---|---:|---:|
| wide shot | 17.66 | 17.38 |
| two batters | 18.92 | 19.05 |
| one batter | 17.30 | 17.41 |

The close-ups are equal within their spread (two batters: 18.2 to 19.6 in both).

**Pictures at pass 3:** the wide shot equals the reference in every pixel. Both close-ups differ, repeatably, where the
crowd is: spectators get their own clothes instead of the lilac shirt (0053 still gives the old reference). The old
close-up references were therefore wrong; the new ones are `work/scratch/wb/pic-n2-<recording>-3.png`.
**Still to confirm:** the RTTS match itself. The log names each new largest table. The shaders change, so the first start
builds them again.

## 2026-12-24 – Device loss: a texture table kept a deleted texture (Kyty 0053)

**Seen:** the game stopped in a match as the swing analysis screen opened (`work/scratch/crash-1224`): device lost, one
read at an unmapped address.

**Which shader:** the driver's dump gives the hash of the compute shader; building all recorded programs again finds it:
`94e6d46a9594149c` (both steps: `docs/kyty-switches.md`, "After a device loss"). It picks a texture from the texture heap
(set 1) by an index of the game. Its buffer reads are bounds-checked by the driver.

**Wrong in the code.** `CommitTextureHeap` writes a heap's descriptor set again only when an image view or layout differs
from what the set holds, and compared the views by their handles. The driver hands out handles again: in
`work/scratch/crash-1224/viewreuse.cpp`, a cache of 100 images, 3,897 of 4,000 new views had the handle of a deleted one.
So when a texture of the table had been deleted and made anew, its view could look unchanged, and the set kept pointing at
the old memory: an unmapped read, or another texture's contents where the memory was in use again.

**Fix.** The heap also remembers the images (ids never repeat). "TextureHeap: new images have the view handles of deleted
ones" in the log each time it would have gone wrong (first 16). The image-set tables compare change counters and the
descriptor-set reuse lives within one recording: neither has this.
**In play:** the case comes up. The next RTTS session logged it three times (tables of 3 entries, `work/scratch/rtts-0053`)
and did not crash. **Not proven:** that this caused the loss.

## 2026-12-24 – A CPU store over bytes the GPU made could be undone (Kyty 0052)

**Seen:** flashes of brightness and darkness in the first match with 0051 (`profiles/run-20261224-061321`). Its log has
what the menu never had: 0-3,834 stores per 10 s *over GPU-owned bytes*, served by `KYTY_WRITE_FAULT_UNOWNED`.

**Wrong in the code, by reading it.** Such a store was not noted as the newest writer of its bytes. A readback ordered
only behind the GPU's own, already submitted writer then copied the value from before the store and published it over the
game's; a later upload of the page gave the old value to the GPU too. In a replay 3,534 of 3,858 such stores were behind a
submitted writer. The store was also missing from the coherence log, which draws prepared ahead use to learn that memory
they read has changed.

**Fix.** The store is noted as a writer, ordered behind queued copies that still read the old bytes, and logged. The
10 s line now counts "behind a submitted writer". Pictures at pass 3 of both close-ups equal the references.
**In play:** the user's next session (about eight minutes, under RenderDoc, so slower than normal; `work/scratch/match-0052`)
had more such stores than the bad one (up to 6,329 per 10 s, 4,375 behind a submitted writer) and no visible flash or other
glitch. Still to confirm at normal speed.

## 2026-12-24 – Fewer submissions, and game threads no longer wait for the GPU (Kyty 0051)

**Where it came from.** A look at the whole close-up frame (`docs/frame-analysis.md`, "The frame as a whole") found the
GPU's shader cores mostly unused during character preparation, and ~54 submissions a frame. MLB sends ~54 command lists
and Kyty submitted at the end of each. A submission ends the render pass, and the hair pieces it carries run as a batch of
their own (~10 batches a frame) that lasts as long as its slowest piece.

**First part** (`KYTY_SUBMIT_BUSY_US=2000`, `KYTY_SUBMIT_BUSY_DEPTH=2`). While the GPU still has two submissions to do,
lists of the same frame are joined and submits keep 2 ms apart. Holding work until the GPU is idle is wrong: with 5 ms and
a depth of 1 two batters got 2.4 ms *slower*.

**What it uncovered.** One batter got 1.7 ms slower although the GPU had less to do. The replay's faults took 235 µs
each: threads waiting for the GPU. The live capture of the same scene (cap-20261222-121137) has one such wait a frame,
**11.7 ms** long, on a write. Kyty protects 4 KiB pages, so a game write next to bytes the GPU made must first get those
bytes back, behind everything the GPU has queued. Longer submissions make that wait longer. Shared buffers solve it for
small buffers, but in a match these pages lie in merged buffers of 1-60 MB, over the 256 KiB limit.

**Second part** (`KYTY_WRITE_FAULT_UNOWNED=1`). The CP does the store itself, in guest memory and in the GPU's buffer
behind everything recorded, and the game thread goes on after ~10 µs. Built and rejected on 2026-12-03, when the CP was
several times slower and the worst page was not shared yet. What changed:

- it is refused only when the store's own bytes are on their way back, not when anything on the page is;
- 32-byte stores are decoded (two thirds of the refusals in the menu);
- pages the GPU does not own no longer ask the CP (~15 faults a frame);
- a store-by-store loop over whole pages (128 faults a page) took the menu's fault time from 0.45 to 3.5 ms a frame. Now
  a page's stores are served only until they cost what its last wait did (`cache/storeBudget.h`): 0.44 ms again, 0.8 ms
  in the final two-minute run (`hybrid-run-0051`, with other work on the PC at the same time).

| settled frames, ms, 3 alternating rounds | before | after |
|---|---:|---:|
| one batter | 18.16 | 17.22 |
| two batters | 20.38 | 18.68 |
| wide shot | 17.46 | 17.17 |

Pictures at passes 3 and 20 of the three recordings are the installed build's (`KYTY_REPLAY_GPU_BYTES=0`). Menu:
60.0 fps, no errors.

**The replay was wrong about waits.** Readbacks that finished while a frame was recorded were replayed as game writes,
each with a wait of its own. Fixed (`docs/frame-replay.md`); numbers from before this entry include up to 5 ms a frame
of such waits on both sides of a comparison. **Not proven yet: a match.** The game's own stores in a close-up were not
seen on the new path, only the menu's.

## 2026-12-24 – The crowd: two attempts, neither kept

Both ideas followed from the hair work, were built, gave the installed build's picture and were taken out again. Details
and numbers are in FINDINGS "Dropped".

- **The crowd as mesh programs:** 0.3 ms slower. The crowd waits for its own vertex program (~6 M runs a frame), not for
  the fixed path that held the hair back.
- **Without the "does this lane run" test** that every translated vertex program makes around each load and output: half
  the branches, 0.1 ms with one batter, nothing with two or in the wide shot.

What is left in the crowd is the amount of work: more triangles than shaded pixels. A gain there has to come from running
the vertex program less often, not from running it another way.

## 2026-12-23 – Hair strips run as mesh programs (Kyty 0050)

**Where the time went.** With two batters the hair's depth and shadow passes draw 8 million triangles each. The shadow
pass, ~1.0 ms, taken apart in replays: ~0.2 ms the game's vertex program, ~0.2 ms triangles and pixels, and ~0.45 ms the
fixed path between them, which an almost empty vertex program costs too.

**The change** (`KYTY_STRIP_MESH=1`, `pipeline/stripMeshProgram.h`). A large non-indexed strip or list goes around that
path. Its own vertex program, taken from the finished SPIR-V, runs inside a mesh program: one subgroup of 32 lanes gives
30 triangles, lanes read their neighbours' positions, and only triangles that may touch a sample are passed on. The check
is conservative: a vertex may be off by the device's snapping. First the triangle's box against the sample grid; with
four samples a pixel, small triangles also against the sample of each of up to three columns they cross. Order and
primitive numbers stay, so hidden vertices (0047) work on top. Which draws qualify follows from their shape, never from a
list.

| ms a frame, median of 3 alternating rounds | off | on |
|---|---:|---:|
| two batters | 21.40 | 20.80 |
| one batter | 18.85 | 18.39 |
| wide shot | 17.46 | 17.27 (within the spread) |

Depth pass 1.60 -> 0.97 ms, shadow pass 1.34 -> 1.12 ms (stamped). Pictures at passes 3 and 20 of the three recordings
are the installed build's; a capture showed no large plain strip left. Not run under the Vulkan validation layer (not
installed); the mesh programs pass the SPIR-V validator.

**What did not work, and what the triangles look like.**

- Groups of 128 lanes that share positions through workgroup memory: twice as slow as the vertex pipeline (3.0 ms).
- The first exact check cost as much as it saved. The kept share decides: main hair 95 / 88 % by the box and 77 / 48 %
  exactly (two pieces), shadow hair 27 % and 20 %. So the shadow pass checks the box only.
- Most main hair triangles that touch a sample are then hidden by nearer hair. Only depth could tell, not shape.

## 2026-12-23 – Constant reads of mixed tables take the constant path too (Kyty 0049)

A search for costs that every shader pays. Tested and without effect: image creation flags, the driver's bounds checks,
the shaders' float rules (FINDINGS "Dropped"). The texture counters in the shaders are not it either: the game never
turns them on, so every draw already uses the version without them.

**What was left on the slow path.** A table became a uniform buffer only when every read of it had a fixed offset. The
light and shadow tables of the skin, field and player shaders are also indexed (by light or cascade) and read per pixel as
records, so their fixed reads were single-word storage loads too: 141 of 255 in `ps:3e3a3b17`.

**The change** (`KYTY_UNIFORM_VIEWS=1`). Such a table is bound twice. Fixed reads use the uniform view, the rest the
storage view as before. No size limit is assumed: only offsets below 64 KB qualify, as before, and tables the shader
writes never do. 173 tables qualify in the two-batter recording. Binding *indexed* reads as uniform too is not
possible as it is: tables of up to 698 KB are indexed, and the picture broke.

| ms a frame, median of 3 alternating rounds | off | on |
|---|---:|---:|
| one batter | 18.97 | 18.66 |
| two batters | 21.42 | 21.36 |
| wide shot | 17.28 | 17.22 |

One batter was faster in every round; the other two are within their spread. Aligned copies of constants
(`KYTY_CONSTANT_BASE`) stay as many as before. Pictures at pass 3: the three recordings differ from the reference by
exactly what the installed build does (at most 5 of 255). Trap: `tools/progcache.py` reads the installed game's shader
cache unless `--cache` names another.

## 2026-12-23 – Only the hair triangles that show are shaded (Kyty 0047)

**The cost.** The game draws every hair piece twice in a row: depth first, then the same vertices with the real shader and
an EQUAL depth test. Close up that second draw computed 8.7 million vertices a frame for about 20,000 pixels.

**How it works now** (`renderer/hiddenVertices.h`).

1. The depth draw also writes a number for its triangle to an extra colour target. Whatever wins the depth test leaves
   its number, so afterwards each sample names the triangle it shows. Numbers go on counting, so the target is never
   cleared.
2. A compute pass reads the target and sets a bit per triangle that shows; another makes index lists of those.
3. The shaded draw becomes indirect draws of the lists, with the game's own shaders.

**What made it pay.** Reading the target costs ~75 us (1920x1080, 4 samples) however little hair there is:

| version | reads a frame | two batters |
|---|---|---|
| one read per piece | 67 | +3.2 ms |
| shaded draws held across the game's plain memory barriers | 25 | 0 |
| small blended cards (lashes, brows) held as well | 7 | -1.3 ms |

The cards blend and write depth, so hair could not move behind them. But the only colour in the way was the depth draw's,
which the shaded draw always overwrites. Once a pair is approved its depth draw writes no colour, and the order of the
rest no longer matters (the argument is in the class comment). Needed for that: the shaded program discards nothing. Its
one `OpKill` hangs on a flag that is only ever set, which `PixelProgramKeepsSamples` proves.

Small pieces ride along only when large ones (100,000 vertices) are near, so players far away cost nothing.

| replays, 3 alternating rounds (wide shot 5) | off | on |
|---|---|---|
| two batters | 22.80 ms | 21.44 ms |
| one batter | 19.67 ms | 18.99 ms |
| wide shot | 17.02 ms | 16.83 ms (within its noise) |

**Checks.** Pairs are learned, not listed, and a new one is checked on the GPU first: its shaded draws draw everything and
count the pixels whose triangle the target does not show. Verify mode, one batter: 13,179 of 6.9 million. Those are
ties: a strand with exactly the depth the pixel already had, and too little alpha for the depth draw to leave a sample.
Pictures at pass 3 and 20: two batters 5,440 and 5,609 of 921,600 pixels differ, one batter 545 and 620, none by more than
5 of 255; wide shot identical. No validation-layer run (not installed here).

**What it taught.**

- The hair is drawn to 4-sample targets. A condition for one sample made the first version do nothing, with a perfect
  picture: check that a feature engaged before believing its picture.
- A cost that repeats is worth counting before it is made faster: 67 reads became 7.

## 2026-12-23 – The hair simulation waited for its own small writes (Kyty 0046)

**What it was not.** Variants of the shader, edited by hand and put in with `KYTY_SPIRV_OVERRIDE`: 128, 96 or 72 registers,
no collision and no colour reads all took the same time (2.9 ms a frame with two batters).

**What it was.** 64 strands are built at once and each writes its points as it goes: 8 or 16 bytes here, the next lane's a
strand further on. On the RTX 3060 Ti the order alone decides what that costs. A program that only writes, 147 MB
(`work/scratch/wb/write.comp`): 1.02 ms in the game's order in 8-byte pieces, 0.52 ms strand by strand in 16-byte
pieces, 0.32 ms gathered and in memory order.

**Fix.** The translator finds programs of that shape (it picked the four hair programs and no other). Each lane keeps its
first 7 records in shared memory and notes which 8-byte units it wrote. At the end, after one barrier, the group
writes them out side by side. Longer strands (up to 26 points; 77 % have 4) write the rest directly, as before.

| replays, 3 alternating rounds | before | after |
|---|---|---|
| two batters | 23.37 ms | 22.78 ms |
| one batter | 20.09 ms | 19.74 ms |
| wide shot | 16.91 ms | 16.70 ms (within its noise) |

**Checks.** 132 random groups with and without it against bytes computed on the CPU (uneven, long, backward, with gaps,
idle lanes, cut and misaligned buffers). Pictures of the three recordings, pass 3 and pass 20: 0 of 921,600 pixels
differ. `KYTY_DISPATCH_AHEAD=2`: 15,681 pieces compared, no mismatch.

**What it taught.**

- 8 records (20.5 KB with the notes) gave back half of the gain: just above 20 KB the driver raised the program from 168 to
  203 registers. 4 records (11.5 KB) were as fast as 7.
- Gathering the per-strand frames too was slower: one 48-byte record a lane is not worth the shared memory.
- Lanes of a last, half-full group skip most of the program. A barrier in its middle waits for lanes that never
  come; the one place all of them reach is the only return.
- A shortcut that took every strand to have at most 8 points drew the whole scene as stretched triangles. Edited
  shaders have to pass `spvtool val` before they are timed, and a timing counts only after its picture was compared.

## 2026-12-23 – Every shader's constants were loads into registers (Kyty 0045)

**Found while asking the driver about the hair simulation** (`VK_KHR_pipeline_executable_properties`): 128 registers a
thread, and 5.4 KB of shared memory a group although the program asks for none. The driver spills registers there.
About 185 values are alive at once, 63 of them plain constants.

**Why.** A PS5 constant buffer starts at any dword, a Vulkan uniform buffer at a multiple of 64 bytes. The translator
binds the address rounded down and adds the rest, a number read at run time, to every constant's index. NVIDIA can use a
constant inside an instruction only at a known place; with a run-time index it loads each one and holds it.

**Fix.** The rest is always zero now. Bindings that are not aligned get an aligned copy: 0.05-3 % of them, around 100
bytes each, from guest memory (on the GPU if it wrote them: not once in the three recordings). The offset is taken out of
the SPIR-V on its way to the driver, so the shader cache stays valid. Hair simulation: 128 -> 96 registers.

| replays, 3 alternating rounds | before | after |
|---|---|---|
| two batters | 23.67 ms | 23.25 ms |
| one batter | 20.24 ms | 20.06 ms |
| wide shot (waits for the command thread) | 17.02 ms | 17.08 ms |

The gain is in the other shaders: the hair simulation took as long as before (2.9 ms), so registers were not its limit.
Pictures of the three recordings: 0 of 921,600 pixels differ.

## 2026-12-23 – Skipping hidden hair, first try: right, but not faster (replaced by Kyty 0047, above)

The depth draw's pixel shader marked each triangle it ran for, and vertices of triangles without a mark left early:
23.6 -> 23.8 and 20.2 -> 20.5 ms. What is worth keeping:

- **A guest vertex shader counts its wave.** It starts with a ballot of all invocations and takes those whose number is
  below the count as its vertices (the PS5's merged wave info). Code put in front that lets some vertices leave makes the
  count too small: visible vertices are then computed from zeros. It looked like white, speckled hair and huge triangles
  over the crowd. Any such exit must come after the count, and a program that counts later or sums over its wave cannot
  have one.
- **How it was found.** Hiding a fixed pattern of vertices, with no marks involved, still lost 22 % of the pixels of
  triangles that were whole. After the fix the pattern lost none beyond the difference between two runs.
- **A check must draw in the original order.** Held behind later draws, the check counted a few pixels of triangles that
  another surface's draw had left at exactly their depth.
- **Compare pictures of a replay with RenderDoc:** `RENDERDOC_PASS=<n>` of `tools/replay.sh`, once per setting, and the last
  draw's target of both exported. The same pass of the same recording was identical in all 2,073,600 pixels, so any
  difference is the change's.
- **A ceiling must include what makes the change possible.** The 1.4 ms ceiling let every vertex leave at once, without
  reading anything, and left out the marks and the splits. Both could have been timed alone before the rest was built.

## 2026-12-23 – The command thread always runs on the fast half of its core (Kyty 0044)

**The symptom.** With the new start-up step (0043, below) the wide shot's replay was slower: 16 ms of command thread a
frame instead of 14.3, with the same work in both. Every function was a little slower and none stood out.

**The cause has nothing to do with shaders.** `KYTY_CPU_RESERVE=cp` reserves a core for the command thread, but not which of
its two logical processors to use. Windows took the thread's ideal processor from its creation, which goes round with the
number of threads started before. The step and the background builder together start more threads, and the command thread
landed on the second half.

| test (wide shot, command thread, median ms) | |
|---|---|
| old start, 0 / 1 / 2 / 4 / 7 empty threads started first | 14.5 / 14.7 / 14.3 / **16.1** / **15.8** |
| new start, 0 / 1 / 2 / 4 / 7 / 10 | **16.0** / **15.8** / **15.8** / **15.9** / 14.4 / **15.7** |
| one replay, the thread moved: second, first, second, first, second, first half | 15.9, 14.4, 16.0, 14.3, 16.0, 14.2 |
| other cores, first / second half: 4-5, 8-9, 10-11 | 14.1 / 15.6, 14.1 / 15.7, 14.9 / 15.8 |

**The fix.** A reserved thread prefers its core's first logical processor (`KYTY_CPU_RESERVE_IDEAL`, on).

| command thread, median ms, two rounds | off | on |
|---|---:|---:|
| wide shot, start-up step | 16.5 / 16.3 | 14.6 / 14.8 |
| wide shot, old start (was on the first half already) | 14.7 / 14.3 | 14.8 / 14.6 |
| two-batter close-up (limited by the GPU: same frame time) | 13.2 / 13.2 | 12.0 / 12.0 |

In the game's menu, moving the thread in one run (`work/scratch/menu44`): 11.4-11.5 ms from a frame's start to its end on
the first half, 12.5-12.6 on the second; 60.0 fps, p99 18.0 ms, no errors. No match played yet.

**Not known:** why the second half is slower. Both run a lone thread equally fast, and the slow state had less load on the
other half (10 % against 24 %), not more. The sequencer, the recorder and the preparation threads do not care.

**For older measurements.** Until now any build or setting that changed the number of threads could move the command thread, so an
earlier comparison of two builds or two settings may be off by up to ~1.5 ms either way. Within one setting it was
repeatable, so repeated rounds did not show it. Means that include the first 8 s of a replay hid it as well: compare
settled medians.

**Ruled out on the way,** each by a run: a separate heap for our C++ code (14.6 / 14.3 against 14.8 / 14.1 ms), the number of
pipelines built, the extra pipeline layouts, the placement of the other threads.

## 2026-12-23 – "Compiling shaders" at game start (Kyty 0043)

The user asked for the step most PS5 ports have. Design, what was missing before and what vodka does:
[shader-startup.md](shader-startup.md).

**What it does.** The game waits behind a progress screen until every shader and pipeline that earlier runs recorded is
ready (`KYTY_SHADER_STEP`, `RunShaderStep` in `window.cpp`). It runs on the window's thread before the game is told that
the graphics are up, so nothing competes for the CPU.

| start (test copy of the player's cache, 12 threads) | step | menu after |
|---|---:|---:|
| normal | 3.1-3.3 s | 35-37 s (before: 36 s) |
| empty or stale driver cache (after an update) | 37-39 s | 69-72 s |

1,945 items: 1,844 graphics pipelines and 101 compute ones, on top of 1,110 shader programs. No pipeline and no grouped
variant was built in the menu afterwards (before: 21 variants on the command thread).

**Why most recorded pipelines were not rebuilt before.** Not the shader's code, as FINDINGS said: 975 of 1,288 shader sets
were recorded with an older binding layout. `JournalReplay` now takes the layout from today's shaders
(`PipelineLayoutWords`, `ShaderModuleRegistry::LayoutOf`), and finds the pipeline every record leads to before it builds
any, so repeats are dropped and the number on screen is exact.

**The driver cache was about to be lost.** It only grows, and a file over 512 MiB is discarded. With this build's
pipelines in it, the player's 438 MB file reached 507.5 MB; the build uses 106 MB of that. When more than a third of the
known pipelines are leftovers and the file is over 256 MiB, the step leaves `<title>.refresh`, and the next start fills a
new file.

**Grouped variants in play.** One that nobody recorded is built in the background with its pipeline, and its dispatches
run one by one until then (`KYTY_DISPATCH_GROUP_ASYNC`), so cloth's ~7 s first compile no longer stops the game. No lock is
held during a compile any more.

**Checks** (`work/scratch/step-*`, `step_tests.sh`, `step_tests2.sh`). `KYTY_DISPATCH_GROUP=verify` with variants from the
step: 152,000 written spans in 20 s, 0 mismatches. A shader hung for 25 s on purpose: the step gave up at its limit, the
game reached the menu and the rest was built meanwhile. Window closed during the step: clean exit. No errors in any run.

**Measured and not built.** vodka compiles a throwaway pipeline at start because NVIDIA's driver loads its own cache at
the first unknown pipeline (4-12 s there). Here the first pipeline takes 1 ms on an empty cache.

## 2026-12-23 – Cloth reserves less shared memory: two-batter close-up 22.7 -> 22.2 ms (Kyty 0042)

**The cause.** The cloth program (cs `17052baf522a6f1b`) indexes its registers at run time, so all 156 lived in
workgroup shared memory (`KYTY_INDEXED_VGPRS`): 40 KB a group. A GPU core has a fixed amount of it, so few groups ran at
once. What counts is the size reserved, not the number of accesses: registers in per-lane private memory free the space
too, but each access is slower.

**The change (`KYTY_INDEXED_VGPR_WINDOW`, on).** Its relative moves only name four arrays in registers 0-95; those stay
in shared memory (25 KB), the other registers are ordinary values. The index comes from game data, so it cannot be proven
to stay in the arrays: the first copy of the program notes a lane that leaves them and lets it write nothing; a second
copy then runs those lanes from the start and reaches every register. Used only where that is exact: independent lanes,
and no relative move after a memory write.

| | off | on |
|---|---:|---:|
| cloth step, 18 groups, µs | 71 | 68 |
| 144 / 162 groups | 153 | 89 |
| 180 groups | 158 | 131 |
| frame, two batters, ms (4 alternating rounds each) | 22.69-22.72 | 22.11-22.25 |
| frame, one batter | 18.76-18.97 | 18.88-18.92 |
| frame, wide shot | 15.34-15.54 | 15.38-15.50 |

Evidence: `work/scratch/wab-121106`, `wab-121127`, `wab-025058`, `cl/slot2`, `cl/final`.

**Versions that lost.** The second copy's registers in private memory: 75 / 98 / 103 µs, same frame gain. Register
selects in the second copy written as the usual chains: the emitter made hundreds of switches of them, 22 s in the driver
on every start. Now a select tree for reads and one compare per register for writes: ~7 s, once per PC.

**Cost until a start-up compile step exists (FINDINGS):** the first cloth after this update freezes the game once for ~7 s,
and the grouped version's translation at each start takes ~0.84 s instead of 0.43 s.

**Checks.** `--movrel-only`: 24 random programs against select chains and against the old way; 16 got a second copy, 12
ran it, all equal. `--buffer-records-only`, `--cases-only`, `lane_local_tests`, `shader_cfg_tests` pass;
`resource_tracking_tests` has its three known failures. Menu run (`hybrid-42`): 60.0 fps, game frame p99 18.9 ms. No
match played yet. Also in 0042: `Barriers::operator[]`, missing since 0040, so the shader tests build again.
`scalar_provenance_tests` (last built December 3) no longer links: its own copies of four error functions clash with the
common library; not fixed.

## 2026-12-23 – Morph jobs travel in runs: wide shot command thread 14.2 -> 13.3 ms, frame -0.9 ms (Kyty 0041)

**The cause.** The wide shot has ~5,350 morph dispatches a frame. They were already drawn as a few batches
(`KYTY_DISPATCH_BATCH`), but each was still one command from the parsing thread to the command thread: taken from the
ring, its registers bound, its descriptor table looked up and read, its program checked. ~0.25 µs each, ~1.25 ms a frame,
while the parsing thread was idle ~80 % of the time.

**The change (`KYTY_DISPATCH_RUN_OPS=1`).** The parsing thread collects consecutive jobs of a program with nothing but
register writes between them into one command (up to 64; ~14 on average) and reads their tables itself. The command
thread checks the run once (same registers, the program's certificate) and appends all jobs. A table is read early only
if no GPU write marked its pages and no command-processor write is pending there, and is used only if the first still
holds when the command thread gets to it; the check is repeated whenever any GPU-side transition happened. Any other job
takes the old path. Every other packet ends the run first, so the order of the work is unchanged.

| ms a frame | rounds | off | on |
|---|---:|---:|---:|
| wide shot, command thread (`work/scratch/run41w`) | 5 | 14.06-14.43 | 13.16-13.38 |
| wide shot, frame | 5 | 18.12 | 17.25 |
| wide shot, frame, threads overlapping as in the game (`run41o`) | 4 | 17.26 | 16.36 |
| two batters, frame (`run41b`) | 4 | 27.26 | 26.75 |

The previous build measured 18.32 in the first row's rounds. 99.7 % of the jobs are appended in runs.

**Checks.** Verify mode, two replays: 6.5 million tables, 0 differ from a read at the old moment.
`memory_tracker_tests`, `dispatch_hold_tests`, `dispatch_ahead_tests`, `cp_recorder_tests` pass. Game run to the menu
(`run41-smoke`): 60.0 fps, game frame p99 18.3 ms, none over 33 ms, 98 % of its ~1,100 jobs a frame in runs. A match with
it has not been played yet.

Speed profile retrained right after it (same scenes): no measurable gain, not installed. Four alternating rounds, frame:
wide shot 16.72-17.02 -> 16.46-17.24 ms, two batters 26.60 -> 26.58 (`work/scratch/pgo41w`, `pgo41b`). The new profile
stays in `work/pgo` for the next build.

Also in 0041 (diagnostics, off): `KYTY_CP_SAMPLER_THREADS` samples the draw-prep workers, and `KYTY_DRAW_PREP_PHASES`
also names the programs whose preparation takes over ~20 µs ("PrepLong"). Result, wide shot: 81 such preparations a frame, 26 µs
each, spread over many programs, running 92 % of that time; no single one to fix. Window depth 64/128, 4 workers and the
helper scheduling switches changed nothing (17.0-17.5 against 17.1-17.5 ms).

## 2026-12-23 – Hidden overheads out of the command thread: wide shot 15.5 -> 14.0 ms, frame -1.3 ms (Kyty 0040)

**The cause.** A census of the command thread's samples in the wide shot (`rec-20261223-025058`, build with line info)
by what the code does, not by function, found about a tenth of it in bookkeeping: the `std::map` of GPU-write times
(4-5 %; ~2,800 written ranges a frame, most of them a new tree node), "is a commit worker running?" checks through
thread-local storage (2.3 %), memory allocation (1.9 %), reading the clock for 10-second report lines (1.6 %).

**The change.**
- `KYTY_GPU_WRITE_LOG=1`: write times in flat arrays (`rangeMaxMap.h`; ticks only grow, so the last writer of a byte is
  the highest tick over it).
- `KYTY_DISPATCH_GROUP_INDEX=bucket`: the dispatch groups' memory index in 64 KiB buckets. It was built on December 15
  (Kyty 0013, menu runs 656-660) and never documented nor switched on: the menu showed nothing, the wide shot does.
- Always: one plain flag in front of the commit-worker checks, report clocks read every 256-1,024 calls, a dispatch
  group's written ranges and an image's single barrier without allocations.

| ms a frame, wide shot, 5 alternating rounds (`work/scratch/ov-w`) | command thread | frame |
|---|---:|---:|
| before | 15.17-15.85 | 19.35 |
| always-on part | 14.92-15.29 | 18.95 |
| + bucket index | 14.18-14.58 | 18.23 |
| + flat write times | 14.00-14.41 | 18.06 |

Two batters (GPU-limited, 3 rounds): command thread 11.96 / 11.62 / 12.12 -> 11.38 / 11.14 / 11.54 ms, frame 27.7 ->
27.45 ms. Menu smoke run: 60.0 fps, game frame p99 18.5 ms, no errors.

**Checks.** Verify mode of both, two replays: 28 million index queries and 1.2 million write-time reads, 0 mismatches.
`memory_tracker_tests` (random model of the write times, narrow and wide), `dispatch_hold_tests`,
`dispatch_ahead_tests`, `cp_recorder_tests` pass.

Tried with it and left off, wide shot command thread against 14.6-14.9 ms: `KYTY_RENDER_LOCK_ASYMMETRIC=1` 13.8-14.7
against 14.0-14.4 (noise), dispatch plans 14.5-14.9, a larger read memo and texel written memo 14.5-14.6 (noise), all worker
probes 15.2-15.4 (slower).

## 2026-12-23 – Speed profile retrained with the wide shot: command thread 16.2 -> 15.5 ms there

`tools/train_kyty_pgo.sh`, trained on the two close-ups, the wide shot (`rec-20261223-025058`) and one start to the
menu, with today's settings. Alternating replays, old / new profile (`work/scratch/pgoab`): wide shot command thread
15.96, 16.25, 16.82, 15.67 / 15.15, 15.54, 15.75, 15.72 ms, frame 19.78, 20.06, 20.82, 19.53 / 19.02, 19.34, 19.66,
19.63 ms; two batters (GPU-limited) 28.4 / 28.1 ms, within the noise. The script's game step refused to run a second time
because it reused its evidence folder; it now makes a dated one. Menu smoke run with the new build: 59.8 fps, no errors.

**Live and replayed wide shot agree; compare them only in the same mode** (`work/scratch/gap`, `rec-20261223-025058`
against cap-20261223-025034). Command thread, mean a frame: replayed frame by frame 15.5 ms; with frames overlapping
as in the game (`KYTY_REPLAY_OVERLAP=1`) 18.0 ms; an F12 capture adds 0.9-2.6 ms to either. Overlapped and captured, the
replay's categories match the live ones: draw commits 9.0 against 8.8 ms, dispatches 9.2 against 9.4 ms (medians). So
an F12 capture overstates the command thread: 23.6 ms captured is about 21-22 ms without it.

## 2026-12-23 – Shader constants back on the GPU's constant path: about -1 ms a frame in every scene

`KYTY_TABLE_BUFFERS=0` in `hybrid-env.cmd`. Table mode made each word a graphics shader reads from a constant buffer a
load through a pointer with its own range check (1,299 of them in the skin shader). Without it constant-only buffers
are uniform buffers (`KYTY_UNIFORM_BUFFERS`, preset). Image tables stay on.

New recording `rec-20261223-025058`: replay camera, whole field and stands, 2,039 draws a frame, 40 fps live
(cap-20261223-025034: CP 23.6 ms median, GPU 9.5 ms in typical frames). Alternating replays, wide accesses on:

| | tables | no buffer tables |
|---|---:|---:|
| wide shot, frame | 20.6 / 20.9 / 21.5 ms | 19.6 / 20.2 / 19.9 ms |
| wide shot, command thread | 16.4 / 16.8 / 17.3 ms | 15.8 / 16.3 / 16.0 ms |
| two batters, frame (GPU-limited) | 24.3 ms | 23.3 ms |
| one batter, frame (GPU-limited) | 21.0 / 20.9 ms | 20.1 / 19.7 ms |
| menu, GPU busy | 8.4 / 8.2 ms | 7.7 / 7.6 ms |

Picture: stills of the wide shot are equal pixel for pixel outside RivaTuner's overlay. The 692 shader cases pass on
the uniform path. Draw runs with it (`KYTY_DRAW_RUN=1`): 20.6-23.1 against 19.8 ms, so they stay off.

## 2026-12-23 – Shaders read and write whole records: close-ups -8 % a frame (Kyty 0038, 0039)

Analysis of the whole frame and the ranked plan: `docs/frame-analysis.md`.

**The cause.** Every guest load or store of two to four words became one 4-byte access per word, each with its own
address, range check and branch (`LoadWideBuffer`, `StoreWideBuffer`). In the Nsight trace the hair simulation spent
73 % of its time limited by L2.

**The change.** `KYTY_WIDE_ACCESS=15` (on in `hybrid-env.cmd`; bits: 1 loads, 2 stores, 4 also 8-byte pieces, 8 also
8- and 16-bit formats). `PrepareWideSpan` picks a shape from the stride and the instruction's offset: a 16-byte block,
one or two 8-byte pairs, or a pair plus one word for 12-byte records. One check covers all of it; a misaligned or
partly out-of-range record takes the old path. The buffers get 64- and 128-bit views of the same descriptors (typed
pointers in table mode).

| ms a frame, alternating replays | off | on |
|---|---:|---:|
| two batters, release build | 27.5 / 26.6 | 24.5 / 24.5 |
| one batter, release build | 22.7 / 22.6 | 20.7 / 20.9 |

**Checks.** New GPU test `shader_recompiler_compute_tests --buffer-records-only`: 3,480 cases of size, stride,
instruction and host offset and buffer end, same bytes with the switch off and on; `--cases-only` (new; the full run
stops early at the old `TextureMinLodAfterSamplerClamp` failure): 692 of 692 both ways. Picture: 18 stills of the replay
differ from the old path's by 0.22-0.38 of 255 on average, the old path from itself between passes by 0.26-0.46.

The first start recompiles every shader; the first pass of a recording took ~50 s once, then 1.6 s. Shader caches of
test runs: `ASTROHYBRID_CACHE_TITLE_ID=PPSA9xxxx`, so the player's cache stays valid.

`KYTY_REPLAY_OVERLAP=1` (0039) lets a replay's GPU run one frame behind, as in a live game that the GPU limits; without
it a replay adds the CP's and the GPU's time.

## 2026-12-22 – The crowd behind the batter: no big gain; draw counters (Kyty 0037); Nsight's clock lock

**Crowd.** The crowd draws of the close-ups (2.6 / 3.2 ms a frame) stay as they are: removing the shader's two texture
loops completely gains 0.2-0.3 ms a frame, a depth pass first gains nothing (FINDINGS, "Dropped").

**Draw counters.** `KYTY_GPU_OP_DRAW_STATS=1` adds the GPU's own counts to each draw of a GPU-op capture: triangles in
and after clipping, vertex and pixel shader runs, samples that passed. They showed that most hair drawn in these scenes
is hidden and still costs 0.6-1.0 ms a frame (FINDINGS, "Hidden hair costs as much as visible hair").

**Nsight left the GPU locked at its base clock.** After a GPU Trace that terminated the traced program, the RTX 3060 Ti
stayed at 1410 MHz instead of ~1950, idle and under load: every replay was ~20 % slower (27.1 -> 33.3 ms). It lasted
until another session was started and detached and its target ended by itself. Rule in AGENTS.md, "Debugging".

## 2026-12-22 – Batter close-ups: every cloth chain starts at once, -1.5 ms a frame (Kyty 0036)

The scene between pitches (batter close up, depth of field, crowd behind) is too short for an F12 capture, so it was
recorded with F10: `rec-20261222-121106` (two batters) and `-121127` (one batter, challenge menu). Both are
GPU-limited. GPU time a frame with hair ahead on (`work/scratch/bat/a`, `bat/b`), ms:

| | two batters | one batter |
|---|---:|---:|
| hair: building, its draws, its shadows | ~9 | ~7 |
| cloth (`17052baf`) | 3.5 | 2.4 |
| crowd draws (`cf88ed5a`, 2-3 draws) | 2.7 | 3.3 |
| `3e3a3b17` (54-104 draws) | 1.7 | 1.6 |
| barriers | 1.3 | 1.0 |

**Cloth.** All characters were in one hold (`KYTY_DISPATCH_HOLD`), but it ran three chains of 24 steps one after
another. A job joined the first waiting group of its program, however late that group ran, and new groups went to the
end. A character whose first step used a program that the first character needed last therefore started behind the
whole first chain. Held jobs now go to the first level their memory allows, and each level is one barrier: 75 barriers
became 26. Unit test: `TestStaggered` in `tests/DispatchHoldTests.cpp`.

Replays, 5 alternating pairs each (`KYTY_DISPATCH_HOLD_LEVELS` 0 -> 1, `work/scratch/lv121106`, `lv121127`):

| Recording | Frame median | p95 | GPU busy a frame |
|---|---:|---:|---:|
| two batters | 35.5 -> 34.0 ms | 38.3 -> 35.9 | 26.5 -> 24.6 |
| one batter | 30.7 -> 29.1 ms | 32.1 -> 30.7 | 23.4 -> 22.0 |

Faster in 10 of 10 pairs. The menu stays at 59.9 fps either way (`menu36-0`, `menu36-1`).

**Hair ahead switched itself off in a match.** In the player's session (`work/scratch/ahead-live1`) the main hair program
went from "ahead" back to "being checked" dozens of times: about 20-22 % of its pieces are also read by something other
than draws, and the limit was 20 %. It now gives up only when such pieces are the majority. In the same log, programs
that no draw ever reads were built both ways for a long time (`8e625f40`: 103,224 dispatches and 493 extra submissions
in 10 s); the check now ends after 64 pieces nobody read. Unit tests cover both. In the two recordings no hair program
switches off; the match itself has not been played with it yet.

Verify on both recordings (`work/scratch/v36`): 40,832 ranges of cloth (6.9 GB) and 22,711 pieces of hair (58 GB)
compared, no mismatch; `KYTY_CP_RECORDER_VERIFY=1` clean.

Tried without gain: 512 MB of private memory for hair instead of 256 (4 pairs, same frame time). Ruled out: building a
piece of hair once for shadow map and picture (FINDINGS, "Dropped"). The old menu and match recordings were deleted for
space: record both scenes again before the next PGO training.

## 2026-12-22 – Hair is built before the draws: heavy match frame 27.9 -> 22.8 ms (`KYTY_DISPATCH_AHEAD`, Kyty 0035)

The heavy scene of `rec-20261222-094204` (match, all players in view) is GPU-limited, and hair with its draws, shadows
and waits is ~9-10 ms of it. The game builds one piece (1-6 dispatches into one shared scratch buffer), draws it, and
builds the next one over it, ~150 times a frame, with a flush on each side.

With `KYTY_DISPATCH_AHEAD=1` those dispatches go into a command buffer submitted right before the current one (its
prologue), each piece into private memory, without waits between pieces; the draws read the private copies. No program
is named: a candidate is one that overwrites its own output several times a frame with draws between, and it goes ahead
only after 32 of its pieces, built both ways, came out the same. Design and rules: `renderer/dispatchAhead.h`.

**The idea had been dropped the same day for a wrong reason.** Four programs often fill one piece together. Only some
of them had been approved, so their part went into the private copy and the others' part into the guest buffer, and the
draw read a piece with holes: triangles across the whole screen (the "exploded" hair the player saw), which cost 14-23 ms
of GPU time and made the switch look slow in itself. Now a piece is ahead or in place as a whole
(`DispatchAhead::InPlace`, tested in `tests/DispatchAheadTests.cpp`). The checker also took scratch bytes that no
dispatch writes for differences, which is what had kept the other programs from being approved.

Command thread: recording the prologue directly into the driver cost ~2 ms a frame. It is now encoded like everything
else and recorded by the recorder thread between the packets of the current buffer (`Op::SideBuffer`,
`CommandRecorder::BeginSide`).

Release build, alternating replays (`work/scratch/apm`, `apn`), second half of each run:

| Recording | Pairs | Frame median, off -> on | p95 | GPU busy a frame |
|---|---:|---:|---:|---:|
| match | 5 | 27.9 -> 22.8 ms | 30.5 -> 25.0 | 22.8 -> 17.1 |
| menu | 3 | 16.3 -> 16.3 ms | 17.1 -> 17.2 | 8.6 -> 8.0 |

Faster in 5 of 5 match pairs, with the command thread's work the same (14.7 / 14.7 ms). Verify
(`KYTY_DISPATCH_AHEAD=2 KYTY_DISPATCH_AHEAD_KEEP=1`, `work/scratch/af`): 23,873 pieces of the match and 10,872 of the
menu compared, 20.4 GB, no mismatch; `KYTY_CP_RECORDER_VERIFY=1` clean.

Not shown by this: a replay loops 8 frames, so its frame time is no promise for live play, and the dugout, where the old
version was slowest, is not in the recordings. `tools/play-ahead-ab.cmd` switches it every 2 s in the live game. The
first ~5 s of a scene with hair still run the old way while the programs are checked. The player then played a match with
it on (`work/scratch/ahead-live1`): the hair looks right.

## 2026-12-22 – PGO profile retrained on the recordings: command thread 18.5 -> 16.9 ms a frame in a heavy match scene

The PGO profile was from 2026-12-04, older than most of the patch queue. `tools/train_kyty_pgo.sh` now trains on the
frame recordings (match and menu) plus one game run, so the heavy scene is in the profile and no player is needed.
This time the game run had the player start the tutorial game from the menu.

Release builds of the same source, replays of `rec-20261222-094204` (match, all players in view), alternating, five
runs each (`work/scratch/sw`); mean of the command-processor categories without waits, ms a frame:

| Profile | Total | Draw commit | Dispatches | Runs |
|---|---:|---:|---:|---|
| 2026-12-04 | 18.51 | 6.63 | 8.73 | 19.2 18.1 19.3 18.8 17.1 |
| retrained | 16.86 | 5.76 | 7.88 | 16.3 16.7 18.2 17.0 16.1 |

Faster in 5 of 5 pairs. An earlier comparison (3 runs each, with other work on the PC) showed only 0.26 ms: runs of
one build then spread over 1.4 ms, so leave the PC alone during these runs and use at least five pairs for effects
under 2 ms. `tools/build_kyty.cmd` hands the compiler a copy named after the profile's hash: under the same name Ninja
kept old objects, and files built with two profiles do not link.

**It does not raise the frame rate of that scene by itself.** In its live capture (cap-20261222-094142, 24.4 ms a frame
on average) the GPU was idle for 0.4-1.2 ms a frame: the GPU is the limit there. The gain counts where the command
thread is.

Old switches on the same recording, two runs each against eight of the default (15.0-15.6 ms, `work/scratch/swset`):
`KYTY_DRAW_PREP_WORKERS=5` +2.2 ms, `KYTY_DRAW_RUN=1` +0.7, the worker probes together +0.5, workers 4, windows 16 and 64
and `KYTY_BINDING_MEMO_BITS=18` within 0.15. `KYTY_GPU_WRITE_LOG=1` looked like -0.4, but five more pairs gave -0.05.
`KYTY_DISPATCH_HOLD=0` -0.5, kept on for its GPU gain (Kyty 0030). Nothing adopted.

## 2026-12-22 – Frames recorded once play again with the game closed (Kyty 0034)

`docs/frame-replay.md` has the design and the use. First recording: the menu, 8 frames, 343 submissions, 4.7 GB
(`work/recordings/rec-20261222-090345`, live capture of the same run `work/scratch/fr-rec3`). It loads in 0.9 s, plays
at ~55 frames/s for as long as asked, and shows the game's menu (`work/scratch/fr-play2/shot.png`).

| Check | Result |
|---|---|
| Same work as live, per 10 s (live / replay) | draws committed 718,268 / 705,946; grouped dispatches 389,595 / 405,375 at 14.3 / 14.1 a batch; image dispatches 73,506 / 71,300; holds 2,371 / 2,352 |
| Command thread, median ms a frame (live / replay) | draw commit 6.30 / 4.97, dispatch work 3.69 / 3.39, resolver 0.37 / 0.31, waits at the head 1.18 / 0.10 |
| Same build, three runs | 10.07, 9.95, 10.18 ms of command processor a frame (spread 0.23) |
| A known effect: `KYTY_IMAGE_SETS=0`, alternating, two runs a side | 10.17 -> 11.50 ms (+1.33; live in the menu, 2026-12-09: about +1.0 of draw commit) |
| `KYTY_DISPATCH_HOLD=0` (menu, few characters) | 9.95 against 10.17 ms: inside the spread, no statement |

So it is good for changes of about 0.3 ms and more, compared replay with replay. Absolute times are lower than live
(no game threads beside the command thread). One wait times out (2 s) in the very first frame of most replays and never
again; the queue waits for something from before the recording.

**A match.** The player's wide shot (`work/recordings/rec-20261222-094204`, live capture cap-20261222-094142). Two
faults had to go first; the menu showed neither:

- Everything in 3D was black and smeared across the screen at 14 fps. RenderDoc on the replay: the stadium and players
  were drawn right but unlit, and the effects at the end of the frame made the smear. The images made while loading
  (lighting) exist only on the GPU and were not recorded. Now every GPU-only image is written back before the snapshot
  (`TextureCache::PublishGpuImages`).
- Then one stretched model flashed. The recorder took a write-protected page for one Kyty wrote itself, but the game
  had written it and a draw had used it since, so the player changed it without Kyty noticing and the GPU kept the old
  bytes. All ~800 such pages of the recording were the game's.

After both: all 7 drawn frames of three passes and 60 screenshots at full speed are right. Per CP frame, live / replay
(ms, medians): draw commit 6.6 / 5.8 at 1,509 commits each, `disp.other` 4.1 / 4.0, `disp.rebind` 2.4 / 1.8,
`disp.program` 0.86 / 0.71, resolver 0.78 / 0.75. Two runs differed by 0.8 ms of 13.7, more than in the menu: alternate
runs.

What made the recorder usable: reading guest memory the game never touched makes Windows allocate it (7.7 GB, 5 s a
look), so untouched chunks are found with `K32QueryWorkingSetEx` and skipped (0.43 s a look).

## 2026-12-22 – The hair shader runs lane-local: 26.6 -> 25.4 µs a job; its floor is memory latency (Kyty 0033)

Question: can the hair simulation itself (cs `0x6aff9a78`, 4-7 ms a frame op-stamped in crowds) be made much faster
with the same results? The two kinds of waste in its translation were measured. The menu runs ~45 hair jobs a frame.

**1. The split wave (removed).** It ran as two 32-lane halves that met at 31 workgroup barriers. The lane-local proof
(`LaneLocal.cpp`) refused it for reasons that are no dependence between lanes; what it learned:

- A spill VGPR may also be an ordinary VGPR in other stretches of the program (`LaneSpillSlots`, now on the CFG): a
  lane read needs a lane write on every way to it with no ordinary write since; an ordinary use needs no lane write
  before it, or a whole write in its own block with EXEC unchanged. Image addresses named one by one (NSA) count as
  uses instead of ending the analysis.
- A lane mask spilled to two slots and read back is that mask, with what was known of it (`State::origin`). This also
  closes a hole: halves of two different masks, or swapped halves, used to pass as one mask.
- A mask that holds EXEC's lanes holds them again when EXEC is restored from the pair that saved it
  (`State::saved_covers`).

Five programs become lane-local: `6aff9a78`, `260eda6e`, `9254220d`, `af6fd298` (all hair) and `f5783d3c`; the other
cached compute programs keep their verdict (60 -> 65 of 90 without the workgroup). Tests: `lane_local_tests` 57/57 (20
new cases); all five compile to valid SPIR-V, barriers 31 -> 0 for `6aff9a78`.
Menu A/B, alternating (`work/scratch/ll-ab-1..4`, 1,320 hair jobs a run, op-stamped median): 26.6 / 26.6 -> 25.5 / 25.4 µs.

**2. The constant table read again and again (no gain for hair).** The main loop has 76 loads of `flattened_srt` a pass
against 5 of hair data, and 84 % of the shader's scoreboard waits in the runner trace come from buffer loads. Loading
each word once at the function's entry (81 -> 13 loads a pass) changed nothing: 25.4 / 25.4 -> 25.2 / 25.4 µs. The
driver already did it. Removed. Declaring the table NonWritable did not help hair either, but lowers the menu's GPU
time: 9.52, 9.46, 9.46, 9.43, 9.43 -> 9.24, 9.18, 8.89, 9.10, 9.43 ms (medians of ten runs, `srt-ab-*`,
`srt-bal-*`). Kept, under `KYTY_READONLY_BUFFERS`.

**What is left** is the algorithm: along a strand each step waits for a texture or buffer read before the next can
start (the guest code itself stops after each read), and a job of 1-4 workgroups has nothing to fill the wait with.
So a "much faster" hair shader with identical results is not there to be had by translating it better.
Not measured: crowds, where jobs are larger (up to 1,024 groups) and throughput counts more.
The player checked the hair in a match with this build (2026-12-22): it looks right.

For A/B runs: `ASTROHYBRID_CACHE_TITLE_ID` must be `PPSA` and five digits. Any other name turns the program cache off
(these runs used such names: each compiled every shader itself, so the comparison holds).

## 2026-12-22 – Scenes full of players: every character's cloth in the same GPU steps (Kyty 0030)

**Fixed: 32.6 -> 28.3 ms and 50.7 -> 42.1 ms a frame in the player's crowded scenes; on in `hybrid-env.cmd`.**

The game simulates a character's cloth with 24 small dispatches (copy the positions, move them, 12 times), each
behind a partial flush, and does one character after another. With 10 characters (cap-20261222-012813) that is ~240
dispatches one at a time, ~9 ms of a 38 ms frame with the GPU almost idle. The chains do not depend on each other;
they share scratch memory (the copy's target `0x148c608ff0`, the collision grid `0x148c911100`), and between two of
them the game draws the next body into a depth map and turns it into the grid. The entry of 2026-12-16 ("cannot
overlap") is about the guest's order as it stands; this change moves the dispatches past that work.

`KYTY_DISPATCH_HOLD` (`renderer/dispatchHold.h`) keeps the groups of such a chain pending across work whose memory
does not meet theirs, compares every access of that work with them, and records everything held in order at the
first clash. Shared scratch gets private copies: a snapshot of what held jobs only read, fresh memory for what a job
surely overwrites whole (a compile-time proof, `IR::DenseStore`), copied back when the hold ends.

**What went wrong on the way.** The first version ended every hold after one character (-0.3 ms). `5555f7819d00cf57`,
once a character on its finished cloth, was not grouped because a program joined only at its second run. Now what
depends on the held jobs joins them, and a program whose freely joined jobs ended a hold is recorded at once from
then on. Replayed on the capture (`tools/hold_sim.py`): 264 -> 56 dependent layers a frame.

**Measured** with the switch alternating every 2 s while the player played (`tools/play-hold-ab.cmd`). Each "on" slot
against the mean of its two "off" neighbours, slots where those differ by more than 12 % left out:

| Session, reference slots | Pairs | Frame off | Frame on | GPU | Faster |
|---|---:|---:|---:|---:|---:|
| `hold2-play`, >= 28 ms (dugout replay) | 15 | 32.6 ms | 28.3 ms | -3.7 ms | 15 |
| `hold3-play`, >= 28 ms (last scene) | 4 | 50.7 ms | 42.1 ms | -7.3 ms | 4 |
| `hold3-play`, 20-28 ms, GPU the limit | 10 | 23.4 ms | 23.7 ms | -0.6 ms | 6 |
| both, 20-28 ms, command thread the limit | 3 | | | | 1 |

(The off and on columns are medians of their own; the 20-28 ms row's median pair is -0.4 ms.) Menu: 60 fps both ways,
GPU -0.1 ms. `hold2-play` ran before private copies were limited to the shared scratch; until then the 32 MB ring ran
out ~20 times a frame.

**Correctness.** Verify mode runs every job both ways. `hold2-play` showed 10 mismatches: the checker did not keep
the original of a range whose held writer had a private copy, so an earlier held job that reads the original saw
later data (in the check only). With that corrected, `hold3-play` compared 66,088 ranges (5.9 GB) in 13 checks with no
mismatch, the menu 142,928. The player saw nothing wrong in three sessions. `dispatch_hold_tests` runs the bookkeeping
against a serial execution. Known rare case: a submission from inside a draw leaves a hold open across it ("submissions
crossed": 1 in `hold3-play`); a label recorded before could then be seen before the held jobs finish.

Three `resource_tracking_tests` fail (invariant indirect images, bounded compute image loop, conditional buffer
materialization); they fail the same without this patch.

## 2026-12-22 – The full-game launcher ran every compute dispatch alone: overlap back on, menu GPU 14.5 -> 9.1 ms

The player's three F12 captures (demo cap-20261222-000243, slow scene -000325, RTTS -000442) all ran from
`play-full.cmd`, which set `KYTY_DISPATCH_OVERLAP=0` since the RTTS device loss of 2026-12-21 07:40. Every capture
before cap-20261221-075520 had it on. Off costs two systems: a compute barrier between nearly every pair of
dispatches, and dispatch grouping as a whole (`renderCompute.cpp`: grouping needs overlap; no "Kyty dispatch group
10s" line in any overlap-off session).

| per frame (pass-stamped) | cap-20261221-015321, on | slow scene, off | RTTS, off |
|---|---:|---:|---:|
| GPU | 17.3 ms | 29.7 ms | 27.6 ms |
| `segment.compute` | 4.1 ms | 13.0 ms | 13.6 ms |
| `segment.emulator` | 2.7 ms | 3.8 ms | 3.9 ms |
| barriers | 327 | 926 | 1,229 |

These are different scenes, so the table shows where the time is, not the switch's own cost. Two signs that it is
the switch: `cs:0x6aff9a78` (hair simulation) costs 27 µs a dispatch pass-stamped with overlap and 41-48 µs without,
and without overlap its pass-stamped cost equals its op-stamped one (nothing left to overlap). RTTS suffers most: it
has ~2,000 dispatches a frame against ~1,000 in the demo, many of them tiny (hair: 137 of ~17 workgroups).

**Measured** in one process, menu, `play-hybrid.cmd`'s settings, the switch alternating every 8 s
(`tools/menu_live_ab.sh`, `work/scratch/ovl-live-2`, 6 pairs, ~2,880 frames a side):

| median per frame | off | on |
|---|---:|---:|
| GPU busy | 14.53 ms (14.37-14.60) | 9.08 ms (9.01-9.11) |
| command thread | 14.55 ms | 14.25 ms |
| frame | 16.69 ms | 16.68 ms (vsync) |

Slow scene and RTTS not re-measured yet; they need player captures.

**The switch did not prevent the device loss.** Windows logged GPU timeouts (nvlddmkm 153) on 2026-12-21 at 02:15,
07:40 and 07:59. The 07:59 session logged `DispatchOverlap 10s (off)` from start to loss
(`work/scratch/rtts-crash-075923`, dump size 46896 matches). Its 330 instruction pointers and the 341 of 07:40 are
the same shader: one shift aligns 186 of them exactly. The span is ~14.7 KB of machine code, and both skip the
same middle part (0x1800-0x2c00 from its start), as waves going round a loop would. Which shader it is: open
(`FINDINGS.md`).

## 2026-12-21 – Torn right cuff: a texture table kept an old copy of the arm's depth map (Kyty 0028)

**Fixed: checked offline against the capture, and the player confirmed the sleeve in the game.**

The capture is `kyty_1797903982343623_capture.rdc` (RTTS hotel room, right rolled-up cuff torn, left one
fine). The game deforms the shirt on the GPU (event 185, correct: recomputed offline with no wrong
vertex), then pushes each cuff outside its arm (CS `48148fbc22876164`, events 277 left and 290 right).
That step reads a 256×512 depth map of the arm, drawn just before, from a texture table by arm index.
Event 284 drew the right arm's depth map correctly (image 30589), but event 290 read image 30582, a colour
image that Kyty had filled from old CPU memory at event 266: noise, so vertices moved at random.

Cause: Kyty keeps one image per format of the same memory (here D16 and R16_UNORM) and copies the newest
contents over when a texture is looked up. Our texture heap was looked up once at event 277, before the
right arm's map existed, then reused: its validity check only saw changes of its own images, never a write
to another image of the same memory. (The capture holds no guest addresses. That 30582 and 30589 share
theirs follows from the code and the creation order.)

Fix: images that share memory with a texture heap's image are marked (`Image::texture_heap_twin`), and a
GPU write that takes over that memory makes heaps check again; the check (`TextureCache::AliasContents`)
resolves the heap again when another image holds newer contents, which runs the existing copy. Images with
no such partner cost one flag test. `KYTY_TEXTURE_HEAP_ALIASES=0` restores the old behaviour.

**Checks** (`work/scratch/sleeve-2146`, `interp.py` runs the captured shader on the captured buffers):

| Event 290 with | Vertices moved | Edges stretched over 2x | Largest stretch |
|---|---|---|---|
| the image it read (30582) | 659, as captured, within 0.001 | 690 (captured) | 16.4x (captured) |
| the right arm's depth map (30589) | 335 | 60 | 9.1x |

Event 277 (left) is reproduced within 4e-6. The mesh drawn with the right depth map has no spikes.
Frame time with the fix is not measured.

## 2026-12-21 – Full-game launcher, RTTS walkup GPU loss and experimental image readback

The player confirmed that listing both local chunks (`APS5_PLAYGO_UNLISTED_CHUNKS=0,1`) reaches the
full game and that the imported Switch RTTS and Franchise saves load. The player also confirmed hair
motion with 0026. Keep `play-hybrid.cmd` unchanged for the short tutorial route. `play-full.cmd` uses
the two chunks. (It also turned dispatch overlap off after the device loss; undone 2026-12-22, entry above.)
Pass `renderdoc` to use the capture launcher with the same environment.

**Open.** The player still sees spikes on the right sleeve and a black RTTS portrait alongside a
normally coloured player. The palette readback logged all 524,288 bytes nonzero in this run. That
alone does not establish what the portrait used. The crash after Batter walkup and Scorebar was
a Vulkan device loss at tick 230151, with 341 unknown instruction pointers and no shader checkpoints.
Logs and NVIDIA dump are in `work/scratch/rtts-crash-074017`. The failed queue submit is where the
loss was reported. Its arguments do not identify the offending draw.

`play-rtts-diagnostic.cmd` additionally enables GPU checkpoints, copies stream data at preparation
instead of deferring it, and opts into Kyty 0027. For isolated comparisons set one of
`KYTY_AUTO_IMAGE_READBACK=1`, `KYTY_STREAM_COPY_DEFER=0`, or `KYTY_DEVICE_FAULT_DIAGNOSTICS=1`
before calling `play-full.cmd`. Preserve logs before another launch.

0027 watches eligible GPU-owned colour images at submission. A guest read fault asks the command
processor to download overlapping images and waits for publication before retry. Writes, retirement
and renderer-internal faults can drop watches. Shared pages with protection disabled, partial owners,
depth and compressed images are outside this experiment. Search stdout for `Image CPU read:`.
Keep both proven eager overrides. The player will check the portrait, sleeves and match launch.

## 2026-12-21 – Restore guide motion by reading back the scalp map (Kyty 0026)

Removed `hair_standard_geometry` from the game patch list. The hybrid executable again matches the
pre-workaround binary byte for byte. The user confirmed the previous workaround corrected the shape,
but it bypassed independent motion.

The game copies a GPU-generated 512×512 triangle and weight map into its CPU table at ELF 0x39c89e8
(copy at 0x1e02686). Guide setup at 0x16c8020 uses the table to locate the roots on the scalp.
With the first two indices zero, it falls back to an identity frame at the origin. Kyty kept the
image on the GPU, leaving the whole CPU table zero. The renderer can still see its higher-resolution
1024×1024 scalp map, so a healthy map in a GPU capture alone cannot verify the CPU attachment points.

Kyty 0026 adds an optional decimal Vulkan format to each `KYTY_READBACK_SIZES` entry. The hybrid
default keeps the 256×512 skin palette and adds `512x512@95` (R16G16B16A16_UINT). Run 735 logged
four matching 2 MiB images alongside the palette. Existing environment overrides still take priority.

**Checks.** In `hybrid-run733-motion` the CPU map had 0 of 2,097,152 bytes set. In run 734 with
both resolutions enabled and run 735 with only 512×512 enabled for hair, the two maps were identical
with 1,998,388 nonzero bytes. Using the 23 guide UVs from event 4464 of the Barger capture below,
valid root samples went from 0/23 to 23/23. Interpolating the captured scalp mesh with the CPU map
and comparing with the 1024×1024 map at the same UVs gave a maximum separation below 0.005 world
units. Dumps are in `work/scratch/hair/cpu-{733,734,735}.bin`. Run 735 reached the menu in 34 s.
These checks cover the attachment data and selection of the original path. Motion in a match and
side-by-side PS5 parity still need visual confirmation.

## 2026-12-21 – Long hair stays under the helmet with standard geometry

`hair_standard_geometry` in `patches/01.018.000.toml` takes the renderer's existing standard path for all
hair groups. It retains the scalp pose, hat collision, and legacy motion when enabled. The tradeoff is
loss of independent guide motion. Why the guide transforms become unstable is still open.

**Replay evidence.** In `kyty_1797845402786739_capture.rdc`, Barger #47, events 4464–4485 use
`af6fd29828468902` (18,226 curves), 4489–4495 use `260eda6e337436a1` (454), and only the last 767
curves at 4499–4505 already use standard `6aff9a78726acbd9`. The first two read guide skinning matrices.
Bypassing those transforms on the first shader alone clears the arm but leaves stray strands.
RenderDoc's embedded Python accepts binary SPIR-V through BuildTargetShader. Replaying both dynamic
variants with the standard shader, remapping the captured bindings and using standard flags 0x8f,
clears the remaining strands at event 4964. Of 604,582 vertices read after event 4505, the count beyond
0.9 units from the hat origin in collider space drops from 197,951 to 0. Maximum radius falls from
1.649 to 0.734. The last 10,550 positions remain identical. The distance is a measurement only.

**Build check.** The original and relinked hybrid executables differ only at file offset 0x16ea510
(74 to eb). The version and input hash check passed. `work/scratch/hybrid-run729-hair` reached the menu
and ran there for 12 s without a fatal error. Its early hair dispatches also used the standard shader
in run728, so the visual comparison above comes from replay. Live gameplay still needs a visual check.

## 2026-12-21 – Activity proof no longer trusts conditions on GPU-read constant buffers (Kyty 0025); hair still open

**Cause of the sleeves' "still open" question, found:** the game rewrites small per-object constant buffers after
Kyty's command processor has prepared the draws that read them.
- `KYTY_STREAM_DEFER_CHECK=1` (new diagnostic, off by default) makes the CP copy each deferred stream copy at its
  draw, and the recorder compare it with the bytes it copies later.
- In the menu, 1 copy changed (hybrid-run717). In 90 s of tutorial gameplay, at least 64 did (hybrid-run718): 80-byte
  buffers at `0x14_9c6a2880` and neighbours, with a flag at +0x1c going 0 -> 1 and 1 -> 0, and moving floats at
  +0x20.
- The GPU gets the later bytes (`KYTY_STREAM_COPY_DEFER` copies them on the recorder thread, as the PS5 GPU reads
  them at execution). The activity proof decided from the earlier ones.

**Hair (third capture, `kyty_1797834888484818`):** the hair strand VS `017a9ce478d11f5b` runs a physics block only
when `s35 > 1` (pc 0x1ac). `s35` comes from `S_BUFFER_LOAD_DWORDX2` at +16 of a constant buffer whose descriptor is
read from the table at `s[32:33]`+32.
- The proof called the block inactive and zeroed buffer 3 (descriptor from that table at +16, the physics constants).
  `KYTY_ZERO_STRIDE_LOG=017a9ce478d11f5b`: zero mask 8 (hybrid-run715, run718).
- With the proof off (`KYTY_ACTIVE_SOURCES=0`, hybrid-run716), buffer 3 is real.

**Fix (Kyty 0025):** a branch condition that depends on a scalar constant-buffer read (`ReadConstBuffer`) or a raw
address read (`LoadAddressU32`) no longer decides the activity proof; both successors count as reachable.
- Such reads are made by the GPU itself, through the buffer's binding, when the shader runs.
- Table reads (`ReadConst`) stay trusted: the CP flattens them into the shader's flat SRT at preparation, so the GPU
  uses exactly the value the proof saw.
- The rule is decided once per program, when its plan is built: no per-draw cost.
- `KYTY_ACTIVE_BUFFER_CONDITIONS=1` restores the old behaviour. 0024 (user-data descriptors) stays; this covers its
  case too.
- Results: the hair VS's 7 buffers all arrive real (hybrid-run719). Menu pace 59.6 fps, median 16.68 ms, p95
  17.03 ms (hybrid-run720), against 59.7 / 16.68 / 18.82 before.

**Not fixed by it:** the user's new capture with this build (`kyty_1797845402786739`, hair draws 4514/4523) still
shows long hair fanned out in every direction. The hair VS now has its real constants, so the remaining cause is
elsewhere, likely the strand simulation's data. Under investigation.

## 2026-12-21 – Spiky sleeves fixed: user-data descriptors stay real whatever the activity proof says (Kyty 0024)

**Bug:** from time to time, players' sleeves (umpire, catcher) render as jagged spikes. It has been there since the
start of the hybrid.

**Trace** (user RenderDoc capture `kyty_1797834865650938`):
- Draw 6218 (76,614 indices) draws the sleeves. About 280 of its 13,280 vertices sit far off the surface.
- Its vertex shader, `0990814884b8903d` (found in the program cache by the SPIR-V id bound), adds sparse morph
  offsets. It binary-searches a bit-packed vertex list read with `BUFFER_LOAD_DWORD v, v, s[20:23]` (idxen).
- In the translated shader both reads were the constant 0. All 6 buffers coming straight from user data (s8, s12,
  s16, s20, s24, s28) were specialized as stride 0 with bounds mode 0. Kyty's zero-stride rule (upstream HITMAN 3
  fix) folds those reads to 0.
- With reads of 0, a vertex equal to the list's base finds another vertex's entry and takes its offset: the spikes.

**Cause:**
- `KYTY_ZERO_STRIDE_LOG=0990814884b8903d` (diagnostic, hybrid-run707-709) showed the user data held real
  descriptors. For example `s[20:23]` = `9d85ed00 00040013 0017b854 00005204`: stride 4, 1.55 M records.
- The values used for the specialization were zero because Kyty's activity proof (`SrtWalker::FindActiveSources`)
  zeroes sources that only blocks it proves inactive use.
- The deciding condition is bit 0 of a word in a small per-frame buffer (found through the table at `s[32:33]`+32),
  read from guest memory at preparation. When the bit says "skip", the morph block counts as inactive.
- The GPU reads that word through the buffer's binding, and sometimes sees the morph on. It then runs the block
  with zeroed descriptors.

**Fix:** a descriptor whose words are all user-data registers is evaluated and specialized from its real words even
when the proof calls it inactive. That needs no memory read, and those are exactly the values the GPU uses.
`KYTY_ACTIVE_USER_DATA=0` restores the old behaviour.
- With the fix, all 9 sleeve buffers arrive real (hybrid-run714).
- Menu pace is unchanged: 59.7 fps, game frame median 16.68 ms, p95 18.82 ms, against 59.6 fps, 16.71 / 18.68 ms
  without it (hybrid-run713, the same scene).
- The user confirmed the sleeves stay right in gameplay.

**Still open:** why the GPU's view of the flag word differs from guest memory at preparation. Either the binding
serves a stale copy (a CPU write Kyty missed), or the word is written after preparation.
- `KYTY_DRAW_PREP_VERIFY=1` found 0 mismatches in 276,080 menu checks (hybrid-run712), but the menu probably never
  turns the morph on.
- The same mismatch could hit any shader whose activity proof reads per-frame memory. The fix only covers
  descriptors taken straight from user data.

New diagnostics (off by default, free when off):
- `KYTY_ZERO_STRIDE_LOG=1|<program hash>`: descriptors folded by the zero-stride rule and why; for one program,
  its user data and each buffer's source.
- `KYTY_ACTIVE_SOURCES=0`: no activity proof at all. Menu 49.7 fps in its run.
- The corpus tool (`--corpus-spirv-stats`) dumps the guest code of a VS or PS too: `KYTY_CORPUS_DUMP_IR=1`, with a
  file named `*_vs_*` / `*_ps_*`.

## 2026-12-21 – Black faces fixed: the skin tone palette is written back (Kyty 0023); RenderDoc launcher (Kyty 0022)

**Bug:** players' faces rendered black, with eyes, beard and relief intact. Fastball had the same symptom with
NVN-specific causes. Here the cause was the one mlb_pc found on MLB 24:
1. The game fills its skin tone palette (`SkinTonePalette2016`, 256x512 RGBA8, tiled) on the GPU once at startup.
2. Its CPU then copies the palette's guest memory into a table and looks skin colours up there.
3. Kyty keeps GPU-written images on the GPU. It writes them back only for linear images or tiled ones of 64x64
   texels or less, and both switches are off in the hybrid, so the CPU's table held zeros.

The user's RenderDoc capture showed the face drawn black in its pass with no 256x512 texture bound anywhere in the
frame, consistent with a CPU-only reader.

**Fix:** `KYTY_READBACK_SIZES=<W>x<H>[,...]` (`textureCache.cpp`, `WantsDownload`). Colour images of these extents
are written back to guest memory after each GPU write, whatever their tiling. `hybrid-env.cmd` sets `256x512`
before the tuning block, so `FASTBALLX_KYTY_TUNING=0` keeps it; `0` turns it off.
- The first write-back of each image is logged. User run: one image at 0x150d583100, "524288 of 524288 bytes
  nonzero".
- The user confirmed the faces are right.

**Cost:** none measured.
- Menu smoke run with it on and nothing else on the GPU (hybrid-run703, cap-20261221-030313): 59.3 fps, median
  16.7 ms, p95 17.0, 40 µs a fault.
- Earlier runs at 25-34 fps (the user's run, run700, run702) all had my RenderDoc replay (`renderdoc-mcp.exe`) open,
  holding 2,072 MB of the 3060 Ti's 8 GB. Under that pressure faults cost 1.4-3.3 ms instead of 40 µs, and one
  compute shader (cs 0x8e625f40) took 18.7 ms a dispatch instead of 0.15 ms.
- **Close RenderDoc captures and stop the MCP replay before any game run.**

**RenderDoc on the hybrid** (`run-hybrid/renderdoc-hybrid.cmd`, Kyty 0022 `KYTY_RENDERDOC=1`):
- The launcher starts the game under `renderdoccmd capture`. F1 captures two guest flips into `run-hybrid/_RenderDoc/`.
- It turns sparse texture residency off: with it on, RenderDoc's replay lost the device as the title intro started.
- RenderDoc's overlay is hidden, and the launcher warns when RivaTuner runs. RTSS's present hook stacked on
  RenderDoc's layer hung the present thread in `NtDxgkSubmitPresentToHwQueue` (stacks:
  `work/scratch/rdtest/hang-stacks.txt`).
- RenderDoc has no `VK_EXT_external_memory_host`, so shared buffers are off under it.

The user's other two captures of that session (`kyty_1797834865650938`, `kyty_1797834888484818`) show separate
glitches, still to look at.

## 2026-12-21 – The cloth step runs lane-local (Kyty 0021): 70 -> 61.5 µs a step

cs 0x17052baf (the per-character cloth step) now passes Kyty's lane-local proof (`KYTY_LANE_LOCAL=1`, on): one
guest lane per host invocation, each 32-lane subgroup a half wave with its own scalar state, instead of the split
wave's two-subgroup exchanges. What the proof (`LaneLocal.cpp`) learned:

- **Relative moves** (`V_MOVRELS/D`): a lane's own registers at the index in M0; accepted while M0 is not a lane
  mask. A MOVRELD may write any VGPR from its base up (uniform and thread-ID facts cleared).
- **SGPR spill slots** (`LaneSpillSlots`): a VGPR used only by `V_WRITELANE`/`V_READLANE` at constant lanes holds
  scalars. Each (VGPR, lane) is scalar state of the half in the proof (liveness, the ways after a lane-mask branch;
  a register spilled and restored there counts as unchanged), and a register of its own in the translation
  (`IR::Program::lane_spill_slots`). A slot may hold a lane mask's word: in lane-local mode a half's mask bits sit
  in word 0, so the copy stays one. Assumption: relative moves stay inside their arrays (a compiler's spill VGPR is
  outside them); otherwise the guest itself has no defined result.
- **Waterfall loops that repeat on SCC** (`s_andn2_b64 sX, sX, exec ... s_mov_b64 exec, sX ... s_cbranch_scc1`):
  SCC from a 64-bit lane-mask operation holding EXEC's lanes is a branch on EXEC for a half; each half loops over
  its own lanes' values. Also fixed: `S_*_SAVEEXEC` writes SCC from the new EXEC, which the proof did not mark.

Tests: `lane_local_tests` 37/37 (8 new cases); offline compile valid, SPIR-V 206,938 -> 183,358 words, 211
workgroup barriers -> 0. Menu smoke run (hybrid-run260-ll): 71 compute programs, only 17052baf and f7c13e41 changed
verdict (both to lane-local). `shader_recompiler_compute_tests` builds again (27 `Image` constructions given an
`ImageHot` record since the image-set change).

**Gameplay** (player F12 captures in runner scenes, per-dispatch GPU time of 17052baf, median): before 70.1 µs
(cap-20261216-034216, 1,080 dispatches; 71.3 in cap-20261216-022005), after 61.5 µs (cap-20261221-015221, light
scene, 300 dispatches, 59.9 fps; cap-20261221-015321, heavier, 508 dispatches, 22 a frame, 56.3 fps, p95
33.1 ms). -12 % a step, ~0.2 ms a frame at 22 steps. The Nsight ceiling (~25 %) was not reached: the dependent-
instruction waits and the indexed registers in shared memory remain. The heavier scene still drops frames.

## 2026-12-16 – The characters' cloth chains cannot overlap: each sits in its character's own pass

**Probe** (`KYTY_DISPATCH_PROBE`, Kyty 0019/0020, `tools/dispatch_probe_report.py`; player F12 captures
cap-20261216-034216, 3 characters, and cap-20261216-040514, 2 characters, across-flush grouping on). A character's
cloth is 12 iterations of copy (cs 0xc453f32c, 106 workgroups, copies the 26,928-byte output into the next
iteration's input) -> cloth step (cs 0x17052baf, 18 workgroups), each step ordered by a CS partial flush. Every
character binds its own exactly sized buffers (V# records = 1,122 items, strides 76/12/24/24, written 24), so whole
ranges are already precise; only a read-only index buffer and the constants are shared. In theory 3 characters'
72 steps fit in 24 dependency levels (ceiling ~1.8 ms of GPU in the 3-character scene).

**Why they still run one after another.** With `KYTY_DISPATCH_GROUP_ACROSS_FLUSH=1` a character's whole chain
stays in one grouping run (its 23 partial flushes carried across), but between characters the game runs that
character's other work: skinning (cs 0x0e472476, 6 dispatches), vertex-only indirect draws (vs 0xb48c8d3d), a
ReleaseMem, then the next character's cloth. The next chain comes after draws in the command stream; overlapping it
needs compute moved past draws, which the grouping cannot do. Op rows over the capture: ReleaseMem ended 5,504
pending runs, DrawIndirect 3,670, partial flushes 918 (all with a morph batch pending), 84,666 carried across.

**Across-flush side cost:** a cloth step recorded as a one-job group runs the batched variant: ~78 µs against
~70 µs direct (gpuops-4575.csv), part of the +0.63 ms measured for across-flush mode. It stays off.

Next: the cloth step itself (2 characters 1.86 ms, 3 characters 2.5-2.7 ms a frame), from Nsight stall data. Its
guest code has 44 waterfall loops (`V_READFIRSTLANE` + `V_CMPX_EQ` + `V_MOVRELS` per distinct index), 162
`V_MOVRELS` and 21 `V_MOVRELD` over arrays in the 40 KB indexed-register block.

**Nsight GPU Trace of the runner scene** (MCP `nsight`, launch mode with `tools/hybrid_env_json.py`'s environment,
manual trigger in the scene, 3 frames, real-time shader profiler; `work/scratch/nsight/runner-cloth.ngfx-gputrace`).
The cloth is trace shader 126 (`indexed_vgprs` of 10,048 words), 5.7 % of all samples. Its stalls: wait (fixed
latency of dependent instructions) 36.8 %, short scoreboard (shared memory: the indexed registers and the split-wave
exchange) 20.5 %, selected 19.1 %, long scoreboard 11.5 %, barrier 5.6 %, constant-cache miss 2.5 %. One workgroup
(2 warps) per SM on 18 SMs leaves nothing to hide latency behind. Line attribution covers only ~15 % of its samples
(the intermediate-to-SASS map is poor). Ceiling of translation changes: the shared-memory and barrier stalls, ~25 %
of a step (~0.5-0.7 ms in the 3-character scene). The top compute shader overall is 6aff9a78 (trace shader 48,
10.0 %: long scoreboard 39 %, short scoreboard 16 %, wait 13 %, barrier 8.4 %).

**Why the cloth was a split wave, not lane-local:** the proof refused `V_MOVRELS/D` (hybrid-run255 log), though a
relative move reads and writes the lane's own registers at a scalar index, and the indexed-register array is already
addressed by the lane's invocation index. Its 15 `V_READLANE`/8 `V_WRITELANE` all use lanes 0-6 of v112: the guest
compiler's scalar spill slots (write s at a constant lane, read it back), not data exchange between lanes. Fixed
2026-12-21 (entry above).

## 2026-12-16 – Heavy runner scenes: cloth simulation per character, run one at a time

**What varies between runner scenes.** cs 0x17052baf is a cloth/hair step: each item reads a position (two
buffers of 3 floats) and a record, loops over arrays of collision shapes (the `V_MOVRELS/D` arrays, counts read
from memory) and writes 6 dwords; one dispatch is ~1,150 items in 18 workgroups, apparently one character.
Dispatches a frame: 10 (cap-20261215-234726, 60 fps), 22 (cap-20261216-012354), 36 (cap-20261216-022005, the
player's "very heavy" scene, 47.9 fps): 0.8, 1.8 and 2.6 ms of GPU. The game orders each character's chain: cloth
(18 workgroups, ~74 µs) -> CS partial flush -> cs 0xc453f32c (106 workgroups, ~3 µs) -> partial flush -> next
character, so the GPU runs one small dispatch at a time.

**Uniform branches on 17052baf** (cap-20261216-022005 against -012354): 82.3 -> 73.6 µs a dispatch.

**The 02:20 capture was also CPU-starved**: one thread spent 17.8 of 20 s in `nvgpucomp64.dll`; game frame 20.3
ms, CP fault handler time 8.4 -> 32.7 ms a CP frame; GPU busy only 15.9 ms. `tools/thread_starts.ps1` (busiest
threads with name and start address) in the next run: the thread starts at `nvoglv64.dll+0xa3d280` (a driver
thread), ran at ~92 % from 80 to ~200 s into gameplay, then went idle. Kyty's log over the same time: a wave of
new pipelines (114 queued, 18 s building, ~1,350 draws skipped while they built; the driver cache grew 315.5 ->
324.0 MB, so it is not capped). A shader-codegen change (uniform branches) or new content makes the driver
compile; it is a one-time cost per codegen version, not a steady drain.

**Across partial flushes, live A/B in the heavy scene** (`work/scratch/liveab-stdout.log`, `tools/live_ab.py`, 10 s
slots alternating, 36 pairs, KYTY_GPU_TIMING=1): `KYTY_DISPATCH_GROUP_ACROSS_FLUSH=1` costs +0.63 ms of GPU a frame
(17.27 -> 17.90 median) and +0.69 ms of frame time. Stays off. Why: with it on, `KYTY_DISPATCH_GROUP_STATS` shows
`program 0x17052baf: 11457 jobs in 11457 batches (1.0 each)`; every cloth job meets an earlier group, so the chain
stays serial and only pays the grouped path's barriers. The meeting comes from the ranges: the cloth's buffer
index is `S_BUFFER_LOAD` (a constant-buffer dword) + thread id, and `AnalyzeBufferWriteRanges` treats a memory
load as unknown, so the whole binding counts as written (and read). Whether the characters' data is really
disjoint is not known yet: a diagnostic that reads each dispatch's base from the constant buffer would tell, and
bounds the gain (ceiling: most of the 2.6 ms chain in this scene).

`6aff9a78` (2.1 ms, 61-76 dispatches) is refused by grouping for its images (4 images, 3 samplers; FINDINGS.md,
"Compute chains with an image stay ungrouped").

## 2026-12-16 – Split-wave votes on branches both halves decide alike (`KYTY_WAVE64_WARPS_UNIFORM_BRANCHES=1`)

**Runner scene with clone exits** (player F12 cap-20261216-012354, copied to `work/scratch/`): 55.4 fps, every
~12th frame misses a vblank; GPU busy median 16.96 ms against 18.0 ms of game and 13.7 ms of CP, so the GPU is
the limit by a hair. The stretch is heavier than cap-20261215-234726 (more dispatches of the two shaders below),
so the frame rates are not comparable; per pass, `draw.auto` fell 4.53 -> 2.88 ms (clone exits) while compute
rose 3.24 -> 4.77 ms. Top compute: `cs:0x6aff9a78` 2.08 ms a frame (76 dispatches of ~57 workgroups) and
`cs:0x17052baf` 1.82 ms (22 dispatches of ~18 workgroups, 82 µs each). Both are one-wave workgroups run as split
waves (two 32-lane host subgroups, a workgroup barrier for every whole-wave decision).

**Unsplit is slower**: `KYTY_WAVE64_WARPS_SKIP=6aff9a78726acbd9`, menu A/B alternating (skip6a-A/B-1..4, cache
titles PPSA30630A/B so the player's cache stays): 30.5 / 30.7 -> 37.3 / 37.5 µs a dispatch.

**Uniform branches**: Kyty's `SplitWaveUniformBranches` proves a branch condition is the same value in both halves
(forward divergence analysis over the SSA values), and such a branch skips the vote. Off by default until now.
Verify run (`ub-verify`, `=verify`, menu + 60 s): `SplitWaveVerify: 0 mismatching of 3835599936`. With
`KYTY_WAVE64_WARPS_LOG=1`: 17052baf 100 uniform branches (110 sync blocks), 6aff9a78 17 (31), b90542dc 145,
f7c13e41 45, f5783d3c 41. Menu A/B alternating (ub-A/B-1..4): 6aff9a78 32.5 / 30.4 -> 28.5 / 27.8 µs a dispatch,
0.84 / 0.85 -> 0.78 / 0.77 ms a frame; menu GPU busy 9.11 / 9.16 -> 9.03 / 9.07 ms. On in `hybrid-env.cmd`.
17052baf runs only in gameplay: its gain needs a runner capture.

**17052baf's indexed registers**: it uses `V_MOVRELS_B32`/`V_MOVRELD_B32` (skinning-style arrays at v0, v24,
v49, v72 with stride 3, indices from loaded counts), so Kyty keeps registers v0-v156 in a workgroup array
(`indexed_vgprs`, 10048 words = 40 KB) and the translator loads each register a block reads and stores each one it
writes at the block's end, flushing everything before each relative move (`IREmitter::FlushIndexedVgprs`): 3540
array accesses in the SPIR-V for 4240 guest instructions. Candidate: no flush around relative moves inside a block
(a relative read selects the block's dirty cached registers over the array load; a relative write updates the
cached registers with a select). Waiting on Nsight stall data from the runner scene.

## 2026-12-16 – fs 0xf75e82d8 ran through the dispatcher loop: 2 ms of menu GPU a frame (`KYTY_CFG_CLONE_EXITS=1`)

**Runner scene after Kyty 0017** (player F12 cap-20261215-234726 against cap-20261215-205959): 55.6 -> 58.9 fps,
frame p95 33.3 -> 17.0 ms, frames over 25 ms 80 -> 21, GPU 17.65 -> 16.77 ms a pass-stamped frame, barriers 366
-> 280 a frame. GPU busy median 16.43 ms: still the limit.

**Nsight GPU Trace of the menu** (MCP `nsight`, `gpu_trace.launch_session` with the launchers' environment in
`work/scratch/nsight-env-now.json`, timer trigger 90 s, 3 frames, real-time shader profiler; trace
`work/scratch/nsight/menu-preload-on.ngfx-gputrace`). The top shader, 19.9 % of all samples, is the pixel shader
of the 2104x1184 RGBA16F pass, fs 0xf75e82d8 (identified by its bindings 61/62/82/107; the trace's SPIR-V line
count does not match the cache's, so `progcache.py find-lines` cannot name it). 74 % of its stalls are long
scoreboard, and the hottest line (7 % of all GPU samples) is the branch of a loop around an 80-case `OpSwitch`:
the **dispatcher fallback**, which emits an unstructurable program as one loop over a switch on its guest blocks.
There the driver cannot schedule loads early or keep values in registers across blocks.

**Why it fell back.** Its guest code (`ASTROHYBRID_SHADER_DUMP`, `work/scratch/shaderdump`) has a reducible CFG
(`work/scratch/rdna_cfg.py`: 80 blocks, 3 loops). At 0x2a4, inside the first selection, `S_BRANCH 0x1ee0` jumps to
the final export block (2 packs, exec restore, `exp`, `s_endpgm`), which the normal path also falls into. The
structurizer cannot place a jump into a shared tail from inside a nested selection.
`KYTY_CFG_CLONE_EXITS=1` (in Kyty, default off, written for Wolverine's discard tail) gives each entering branch
its own copy of such a small terminal block and retries; with it the program has no switch, its 3 real loops,
and validates (`tools/spvtool.cpp`, `work/tools/spvtool.exe val`).

**Menu A/B**, alternating, separate warm caches (`work/scratch/env_ab.sh`, clone-A/B-1..4):

| | off | on |
|---|---|---|
| GPU busy median | 11.06 / 11.04 ms | 9.09 / 9.06 ms |
| GPU, pass-stamped frame | 11.49 / 11.33 ms | 9.41 / 9.34 ms |
| fs 0xf75e82d8, 2 draws a frame | ~1.0 ms | ~0.02 ms |

~55 µs a draw is about the time to write a 2104x1184 RGBA16F target, so most pixels take a short path; the
dispatcher made that path cost ~0.5 ms. Frame time stays 16.7 ms (the menu is command-thread bound); frames over
25 ms varied 7-34 per run on both sides, all command-thread frames. No errors or device losses. On in
`hybrid-env.cmd`; changes the shader cache key (first start recompiles every shader). With it no program
reaches the fallback in a menu run (`KYTY_CFG_FALLBACK_LOG=1 KYTY_PROGRAM_CACHE=0`, Kyty 0018, which prints each
fallback program once with its CFG failure). The other "switch" programs in the cache are indexed-register
switches (16 cases in 124 blocks), not dispatcher loops. In the runner scene that pass costs ~0.75 ms a frame
(op-stamped), not re-measured with the fix yet.

**Dead end on the way:** loading table-mode buffer entries once per invocation and NonWritable physical blocks
(FINDINGS "Dropped"): no GPU change. Nsight's stall data, not SPIR-V size, picked the real cause.

## 2026-12-15 – Grouped dispatches no longer take a full barrier where the guest orders nothing (Kyty 0017)

The runner-on-base pitch is GPU-bound at 17.65 ms a frame (player capture cap-20261215-205959, 54 fps). Against
the 59 fps capture of the same scene on 2026-12-05 (cap-20261205-191256), no shader grew. Kyty's own GPU work
between guest ops did grow (`segment.emulator` 2.30 -> 2.89 ms), and so did its full compute barriers
(`work/scratch/barrier_cmp.py`): 299 -> 366 a frame, of them `batch.mixed` in scope `dispatch.group` 14 -> 87.
`work/scratch/group_ctx.py` shows them as chains: group, barrier, group, barrier.

The cause is the dispatch-group layers (2026-12-09, `docs/dispatch-batching.md`). A job that meets memory of an
earlier pending group goes into a later group marked "ordered": a full barrier first, and no dispatch overlap.
A direct dispatch that meets a pending group records it and breaks the overlap. That rule was written for runs
that go across a partial flush. Across-flush is off by default, though, so every such meeting happens inside one
run, where the guest orders nothing. The direct path records those same dispatches back to back with no barrier
(`KYTY_DISPATCH_OVERLAP`), and so did the grouping rule before layers. The layers A/B measured command-thread time
only, not the GPU.

Now meeting memory keeps only the recording order (the later group is recorded after the one it meets) and takes
the overlap like any direct dispatch. Only a run that absorbed a partial flush still orders with a barrier
(`MeetingOrders`, `dispatchGroup.cpp`). `KYTY_DISPATCH_GROUP_RUN_BARRIERS=1` (live) restores the barrier for every
meeting.

Menu smoke runs, same build, alternating old (`RUN_BARRIERS=1`) and new, a 20 s capture at 70 s each
(`work/scratch/runbar-old-1`, `-new-2`, `-old-3`, `-new-4`):

| per frame | old | new |
|---|---:|---:|
| full barriers in `dispatch.group` | 59.5 / 59.1 | 2.5 / 2.6 |
| all barriers | 296.5 / 296.6 | 237.3 / 236.8 |
| GPU busy, median | 11.68 / 11.68 ms | 11.07 / 11.04 ms |
| `segment.emulator` (pass-stamped) | 2.26 ms | 1.71 ms |

The menu is not GPU-bound (game frame 16.7 ms either way), so it shows the saving as GPU time only. Verify mode
(`KYTY_DISPATCH_GROUP=verify`, `work/scratch/runbar-verify`): 184,560 spans checked, 0 mismatches, no errors. The
runner scene had 87 of these barriers a frame against 59 in the menu, so it should gain at least the menu's 0.6 ms,
which brings its GPU frame to ~17 ms. The player's runner capture will tell.

## 2026-12-15 – Held pipelines: a draw's first pipeline no longer asks the driver (`KYTY_PIPELINE_HOLD`, Kyty 0016)

The 233 ms hitch at 149 s of the run profile below was a graphics pipeline created on the command thread from the
NVIDIA driver cache. The pipeline journal replay at start-up only warmed that cache: it skipped the keys the cache
held (1,533) and destroyed the pipelines it built. With `KYTY_PIPELINE_HOLD=1` (on in `hybrid-env.cmd`) it builds
them all on its background threads and keeps them by content key. The first creation of such a pipeline, by a draw on
the command thread or by the prefetch and skip builders, takes the held object. The content key is the whole create
info (the snapshot refuses what it cannot record), shader modules by SPIR-V hash and the layout by its interned
signature, so the held pipeline is the one the creation would make. Interning is required (checked at start).
Pipelines still held at exit are destroyed after the replay stops.

Menu smoke runs, alternating (`work/scratch/hold-off-2`, `hold-on-1`, `hold-on-2`, `mem_watch.sh`):

| | hold off | hold on |
|---|---:|---:|
| replay at start-up | 0 built, 1,534 skipped as known | 442 built and held, 210-366 ms on 4 background threads |
| command-thread driver probes (fast-first line) | 303, 125.4 ms | 27, 3.6-3.8 ms (compute pipelines, not held) |
| peak private memory | 6,884 MB | 6,810 / 6,955 MB |

1,187 journal records have modules no longer published (older translator revisions; `KYTY_PIPELINE_JOURNAL_RETARGET=0`
in the preset) and can be neither held nor warmed. No errors or device losses.

Player's match (2026-12-15 22:16, normal launcher): 428 held pipelines taken by creations, 18 creations found none
held, 14 left unused. Over the whole match the command thread probed the driver for 32 new pipelines, 4.2 ms in
total; the profile run before had 354 and 346 ms. The player saw a steadier 60 fps in the menu.

## 2026-12-15 – First player run profile: a tutorial game, 184 s (`run-hybrid/profiles/run-20261215-204107`)

The player played the tutorial game with `profile-run.cmd` and pressed F12 after four big stutters (57.9, 70.7, 145.1
and 150.9 s). Whole run: 54.0 fps, game frame median 16.9 ms, p95 22.7, p99 30.0. 101 hitches cost 2.82 s over the
pace (1.5 % of the run), plus one 5 s loading stall.

**The closing scene (pitching with a runner on base, 150-184 s, 54 fps) is GPU-bound.** In pace.csv, 160-184 s
against a 60 fps stretch (125-140 s):

| median ms | 125-140 s | 160-184 s |
|---|---:|---:|
| game frame | 16.71 | 18.47 |
| command processor | 15.30 | 14.92 |
| GPU busy | 13.47 | 17.82 |
| GPU idle / starved | 3.56 / 3.16 | 0.48 / 0.00 |
| ready − reserve (GPU tail) | 0.39 | 20.49 |

The GPU never waits for work, and the command thread has ~2 ms to spare. The same scene measured 16.3-17.1 ms of GPU
on 2026-12-05 (cap-20261205-191256: 59 fps, cap-163714 and cap-163755). It now measures 17.8 ms. The run profile
records no GPU time per pass (`KYTY_CAPTURE_GPU_OPS=0`), so the extra ~1 ms is not split yet. The 10 s counters of
the same window also show 10.6 MB a frame of texture uploads from buffer-written memory (6.2 MB at 125-140 s).
`wait.ReadMemory` is ~8 ms a frame summed over threads (0.4 ms before). The log's last fault-cost minute has 23 read
faults a frame at 200 µs each in the handler, against 12 at 40 µs in the first gameplay minute.

**Hitches by cause** (report section 3):
- 680 ms: the command thread inside the NVIDIA driver. The worst, 233 ms at 149.09 s (just before the 150.9 s mark),
  is a graphics pipeline built on the command thread: 91 of its 299 CP samples run
  `CreatePipelineInternal <- PipelineCache::GetGraphicsPipelineImpl <- (draw) <- DrawIndex/DrawAuto <-
  DrawPrep::Engine::Commit`, in `nvoglv64.dll`. The log at exit: 354 new pipelines, all driver-cache hits, 346 ms of
  probes. The journal replay skipped 1,533 pipelines known to the driver cache, and destroys the ones it builds
  (`pipelineCache.cpp` `JournalReplay::Replay`). So every first use pays a driver call on the command thread,
  and one of them took ~200 ms. The 31.6 s hitch (358 ms, after the stadium load) has the same stack in 18 samples.
- 482 ms: game thread 25184 in mlb26.exe at the attract scene (12.8-18.3 s).
- 466 + 316 ms: frames where no stage grew alone, and command-processor commit growth (26 hitches, 31-43 ms each)
  with large texture uploads (`TilerImageBlockUploadBytes`, `TextureUploadBytesAsync`).
- 262 ms: thread 21284 in `nvgpucomp64.dll` (NVIDIA's shader compiler) at 97-100 s.
- 209 ms: runs of 36-44 ms frames that wait on GPU readbacks (`wait.ReadMemory` / `ReadbackSideWait` 12-25 ms a
  frame) at 55.7, 69.3 and 144.2 s, the marks' stutters: the colour read after each pitch (FINDINGS, "Gameplay
  spikes").
- `RTSSHooks64.dll` (RivaTuner) and `graphics-hook64.dll` (OBS) are injected into the game; one 44 ms hitch at
  39.3 s ran in RTSS's hook.

**Kyty function names in reports are partly wrong.** The Kyty build compiles without debug information (no `/Z7`
or `-gline-tables-only`; the link writes `/DEBUG:FULL` from public symbols only). Functions that LTO made internal
take the name of the public symbol before them. The report's "commit grew in `ImageOps::RenderTargetTransferFormat`"
(a function that only returns a format) is the draw's pipeline lookup. Line-table debug information would name
them; with clang it should not change the generated code (check the DLL's text section against a build without it).

## 2026-12-15 – Whole-run hitch profile (`profile-run.cmd`, `KYTY_RUN_PROFILE=1`)

Fastball profiles a whole session with `MLB_SAMPLER_SLOW`: a 1 ms sampler of every thread that dumps the stacks of
each slow frame. We had the richer F12 capture, but only 20 s at a time and only when the key was pressed. Kyty patch
0015 turns the F12 capture into a run profile: one capture from launch to exit. At every flip it judges the game's
frame time (guest submission to submission). The presents are not used because the 60 Hz vblank steps a steady
44 fps into 16.7/33.4 ms judder, and a present-based rule counted 156 "hitches" in 20 s of an ordinary F12 capture
(19 with the game's frame time). A hitch is a frame time of at least 1.4 x the pace and the pace + 8 ms. The pace is
the mean of the last 61 frames, each clipped to 2.5 x their median. Each hitch, one baseline frame a second and each
F12 mark go into a shared window ring. The outside thread sampler runs for the whole session at 5 ms, keeps 8 s in
memory and writes only those windows' samples. `tools/run_report.py` ranks the hitches by cause and time lost and
lists each one's evidence: stages, command-thread categories and functions, counters scaled to the frame's length,
guest waits, busy threads. A timeline and the steady cost of the slowest segments follow.

Smoke runs to the menu (`work/scratch/runprof-smoke1`, `-smoke2`; 77-93 s): the files survive `taskkill /F`, the
report takes under 1 s, and the folder grows about 5 MB a minute, logs included. smoke2 found 12
hitches and a 4.9 s loading stall. The 3 worst after the stadium load (84-359 ms) were the "Texture staging copies"
thread busy 41-77 ms in a memcpy inside `GuestBackingStore::TryTransferBacking`. Two at the attract scene (150 and
261 ms) were an unnamed game thread in mlb26.exe. One was GPU work (GPU busy +129 ms). F12 marks and gameplay are not
tested yet (the smoke script presses no keys).

## 2026-12-15 – Another port of the same game: show26-pc (AnyKyty)

ChronoRixun's show26-pc runs the same game and version on AnyKyty: AnyPS5 with the KytyPS5 `main` core compiled in,
not int21 plus shims. Diamond Dynasty works through a local server. The Show 26 runtime changes are published only
in their release source ZIP. From the release notes: readback changes (+7-10 % field fps on an RTX 5070, and about
half of the freeze after the pitch), half-size shadow maps on small cards, FSR 1 with 900p/720p render rows, and a
readback for created uniforms. The most useful piece for us is their scripted Exhibition route, which drives the game
through the existing `APS5_PAD_INPUT_FILE` support: unattended gameplay runs. Comparison and list:
`docs/show26-pc.md`.

## 2026-12-15 – Proof B: a GPU mirror of guest memory for read bindings doesn't pay

Kyty patch 0014 (`KYTY_MIRROR`, off by default) mirrors guest memory into sparse 1 GiB device buffers and binds
read bindings straight from them: no memo, no stream copies, no uploads. The mirror keeps itself coherent with its
own write watchers, compares and copies changed pages once per batch of submissions, and leaves hot pages
writable. Verify finds 0 errors in the menu (after three fixed bugs) and 85 % of read bindings are served. Wide
shot, player's alternating runs (`work/scratch/mirror-wide-*`): 42.1 / 41.3 fps off against 35.8 / 38.6 on; CP
wall 22.6 / 22.8 against 27.4 / 24.9 ms; faults 58 against 274 a frame. CP samples show why: read-binding lookup
and memo work falls from ~14 % to ~3 %, but that is only ~1.2 ms a frame, while collections (~1.7 ms on the CP),
lookups and extra faults (+1.9 ms on game threads) cost more. The earlier 4-4.5 ms estimate counted written
bindings and the census's own instrumentation. So no read-binding redesign can gain more than ~1.2 ms a frame
there. Details: `docs/cp-coherence.md`, "Proof B".

## 2026-12-15 – Weave step 3.3: synchronous commit phases don't pay, on any threads

`KYTY_CP_WATCH_CENSUS=1` (Kyty patch 0012) watched every normal CP draw in the menu (hybrid-run650). 95 % change only
what holes treat as safe, in long runs that end at sync-epoch advances. But nearly all of them write shared state a
concurrent worker would read: target acquisition 97 %, stream ring 97 %, LRU touch 86 %, buffer upload 47 %. An
external sampler (hybrid-run651) shows Kyty's threads on ~5 of the 6 cores, with commit-thread draws at ~16 µs
against ~7 µs for a normal commit. `KYTY_COMMIT_ON_PREP=1` runs the phase chunks on the draw-prep threads instead of
separate commit threads. It works (recorder verify clean, hybrid-run652) and makes a phase cheaper (84-90 against
94-97 µs), but phases shrink and preparation falls behind. Menu A/B (run653 against run654): draw commit plus phases
8.3-8.9 -> 9.7-10.7 ms a frame. Off by default. The remaining design, the CP committing normally while workers
commit behind it, has a ceiling of ~1.5-2 ms a frame and needs six frequent writes made safe for concurrent
readers. Not built. Details: `docs/parallel-commit.md`, "Step 3.3".

## 2026-12-15 – Weave step 3.1: more lead doesn't pay; defaults stay

Self-label waits were never the limit: `KYTY_CP_WAIT_JOURNAL=1` (release preset) already lets the sequencer parse
through them, and `CpSeqBarrierWaitSelfLabel` counts waits, not stops. The lead is capped by the 32-slot draw-prep
window. In the wide shot (player runs `work/scratch/lead-base-3235` and `lead-lead-3907`, `tools/bench-lead.cmd`) a
256-slot window takes the lead from 0.09 to 0.22 ms, but strict guards then hold for ~58 % of draws instead of
~71 %, the CP spends ~10 % more per draw and per dispatch, and the frame time is unchanged (median/p95 23.1/28.6
-> 23.2/28.5 ms). The menu showed the same cost (+0.45 ms of commit a frame at 256 slots, +1.1 ms at 1024). Parcels
made ahead of the CP don't pay on this game: the weave's remaining path is concurrent commit at the CP's position.
Details: `docs/parallel-commit.md`, "Step 3.1: lead".

## 2026-12-15 – Weave step 3 census: parcels made ahead need lead first

Before building workers that commit ahead of the CP, `KYTY_AHEAD_CENSUS=1` (new, diagnostic, off by default) measured
the time from a draw's preparation to its commit and which shared-state guards moved in between (menu, hybrid-run638
to run641). The lead is 0.1-0.16 ms (11-17 draws), and a window 32 times larger barely changes it. The sync epoch
moves for 30 % of draws at that lead and for over half at the lead a parcel needs. Its advances come in clusters of
release-mem, flushes, CP writes and self-label waits. The global image epochs move for nearly every draw. In the wide
shot 217 of 218 waits a frame are self-label waits, and the sequencer found its window full 2,583 times a frame. The
weave model with that availability (`--weave-avail seqwait`) gives 24.5 -> ~20.7 ms instead of ~15. Step 3 now
starts with lead (parsing through self-label waits), then certificates that survive ordering clusters, then the
concurrent workers. Details: `docs/parallel-commit.md`, "Step 3, before building".

## 2026-12-15 – Weave step 2: holes keep 99.9 % of a commit phase's draws

A draw a worker can't make no longer ends its commit phase. It becomes a hole: the CP commits it in place, and the
worker carries on behind it in a new fragment (`KYTY_COMMIT_HOLES=1`, with `KYTY_COMMIT_WORKERS=1`; off by default,
Kyty patch 0010). The fragments behind a hole are spliced only if the hole changed nothing they could have read.
While the CP commits it, every place that would stop a worker notes its reason instead. Menu, per 10 s: phases keep
444,377 of 444,738 draws (99.9 %) against 302,908 of 435,063 (69.6 %) without holes (hybrid-run627, run622).
Recorder verify is clean (hybrid-run636, run637). Two findings on the way:
- A thrown stop costs ~7.2 µs to unwind (hybrid-run619).
- The "no planned pipeline" check can't be done up front: more than half of those draws complete.

No frame-rate gain yet, as the model said: phases are still synchronous, and the CP spends ~0.9 ms a frame more
with them (hybrid-run632 to run635). That comes with step 3, parcels made ahead. Details:
[parallel commit](parallel-commit.md), "Step 2: holes".

## 2026-12-15 – Weave step 1: a worker draw costs ~0.75 µs less

A draw committed by a worker cost about twice the CP's own commit (10.7 against 5.3 µs, menu, shadow mode). The
sampler split the extra ~5.7 µs; two parts were pure waste and are gone (Kyty patch 0009): per-draw copies of the
draw's preparation, and a second check of the draw-prep worker's memo hits. Alternating menu runs (hybrid-run614 to
run617): extra 5.71 -> 4.97 µs, ratio 2.15 -> 1.99, same share of draws completing. About 2.2 µs of what is left is
work moved from the recorder thread, not new work. Still open: the image-set copy (~0.65 µs) and stops as
exceptions (~0.5 µs on stopped draws). No frame-rate change yet: worker commits run only in shadow mode or in
`KYTY_COMMIT_WORKERS=1`, both off. Details: [parallel commit](parallel-commit.md), "Step 1, first part".

## 2026-12-14 – The weave of DevList1454's KytyPS5 fork, modelled on the wide shot: CP 24.5 -> ~15 ms

DevList1454's fork of chenxiao07's KytyPS5 (Demon's Souls 50 -> 82 fps in its heaviest area) spreads draw
translation over workers that run ahead of the GPU thread. A draw a worker can't make becomes a hole the GPU thread
fills. Its code doesn't port to int21, but its design answers why our commit phases lost. Replayed with
`run_trace_schedule.py --weave` on the player's wide shot (`work/scratch/wide-weave-20261214`, CP 24.52 / 34.02 ms
median / p95; the game waits for the CP), the draws-only variant with 2 workers gives 15.41 / 21.36 ms at 0.5 µs
of CP time a spliced draw and 17.39 / 23.35 ms at 1.5 µs. That holds even at today's doubled worker-draw cost.
Splicing the 7,947 dispatches a frame too loses at 1.5 µs. The splice cost was then measured. Commit phases of
three sizes (menu, hybrid-run609 to run611, `KYTY_COMMIT_WORKERS=1`) plus the census's certificate check give
0.32 µs a spliced draw and ~4 µs a parcel. With those, the model gives a CP frame of ~15 / ~21 ms with 2 workers,
and dispatches (7.9 ms, staying on the CP) become the next limit.
The other fork pieces don't help us:
- core reservation: we have it (`KYTY_CPU_RESERVE=cp`);
- hot constants: a chenxiao07-specific BDA sync cost;
- result snapshots: they can't speed up our post-pitch readback, which waits for its writer on the GPU.

Details: [parallel commit](parallel-commit.md), "The weave model".

## 2026-12-15 – Proof A passes in the wide shot: 1.45 ms a frame, none of it on the CP

The player's wide-shot trace (`work/scratch/coh-wide-14664`): ~1,400 of ~14,900 page hand-overs a frame are
changes, in 56.7 MiB; the game admits all 54 submissions of a frame in one ~21 µs burst, so one or two
write-watch takes a frame serve everything whatever the CP's speed, and no page is rewritten while its submission
is translated. Replayed: write-watch 1.45 ms median / 2.58 ms p95 (half first-store faults on game threads, half a
helper thread), protection faults 4.1 / 7.5 ms. Next: proof B (GPU cost). Details: [coherence proof](cp-coherence.md).

## 2026-12-12 – Proof A (menu): write-watch can feed a GPU copy of guest memory for ~0.7 ms a frame

The command-processor redesign (shaders read their own resource tables and buffers from a GPU copy of guest
memory) needs the CPU's writes delivered cheaply. `KYTY_COHERENCE_TRACE` (Kyty patch 0008, off by default) in two
menu smoke runs: the CP hands ~8,100 pages a frame to the GPU today, but only ~580 change; all changes are in the
two singly mapped blocks, in ~48 MiB of address space; the game admits submissions in bursts ahead of the CP, so
2 takes a frame serve all 25 submissions. Replayed with private write-watch memory: 0.69 ms a frame median,
1.23 ms p95, nearly all on a helper thread (a protection-fault detector: 1.85 / 3.3 ms at its floor). Write-watch
memory can replace Kyty's placeholder reservations at fixed addresses. Wide shot pending (the player's run with
`tools/coherence-wide.cmd`). Details: [coherence proof](cp-coherence.md).

## 2026-12-12 – Wide-shot draw commit census: no single block over ~1 ms to remove

The player's wide shot on the census DLL (`work/scratch/census-wide-20261212`) splits draw commit (10.1 ms a frame
under census timing, 1,580 draws) into buffers 2.9, images 1.4, render targets 1.3, descriptors 1.1, vertex/index
1.0, target resolution 0.9 and smaller parts. The removable parts are repeated target resolution and acquisition
for targets the previous draw already had (~0.8-1.0 ms release), the image-set hit path repeated per draw
(~0.5-0.7) and buffer-hit overhead (~0.3-0.5); stream copies are needed. About 2 ms in all, so the 16.67 ms goal
also needs the dispatch hazard index (`disp.other` 4-5 ms). Details: [table mode](table-mode.md), "Wide-shot
census with tables, draw reads, runs off".

## 2026-12-11 – Wide-shot draws repeat in structure, not in bindings: no draw-group plan cache

The player's wide-shot run with `KYTY_CP_REPEAT_TRACE=1` (`work/scratch/wide-repeat-20261211`) shows
every shader, state and texture of a frame again in the next one, but about 95 % of draws get new buffer
addresses and user SGPRs each frame, and no window of 4 or more draws keeps its bindings from one frame
to the next (4.3 % two frames back). Reusable execution plans for draw groups would only cache what the
program cache, pipeline cache and image sets already cache, so they are not built. Dispatches differ:
90 % repeat their registers and user SGPRs two frames later, a lead for a two-frame dispatch cache.
The repeat trace turns off the CP sequencer and with it dispatch grouping, so that run's timings do not
count. Details: [command-processor rework](command-processor-rework.md), "Execution plans for repeated
draw groups".

## 2026-12-11 – Sharing morph preparation improved the wide shot from 43.54 to 45.53 FPS

The player's `work/scratch/early-wide-18882-27409` tested all six orders of the three settings in one
launch. Early descriptors alone reached 44.08 FPS. Both changes together won five of six blocks
against each alternative. Mean command-processor time fell from 22.80 to 21.80 ms per frame.
Present intervals spanning two refreshes fell from 37.8% to 32.1%, with p95 still around 33.55 ms.
Both switches are now on in `hybrid-env.cmd`. Set `KYTY_DISPATCH_EARLY=0` and
`KYTY_DISPATCH_RUN_PREP=0` to disable both. See [dispatch batching](dispatch-batching.md).

## 2026-12-11 – Wide shot at 44.51 to 45.49 FPS with faster descriptor preparation

The player's `work/scratch/early-wide-13154-16304` compared `KYTY_DISPATCH_EARLY` off and on over
six three-second slots each. Average CP time fell from 22.30 to 21.82 ms. GPU busy time stayed
near 15 ms. Present intervals barely moved (median 16.821 to 16.813 ms, p95 33.561 to 33.555 ms).
The gain varied enough between pairs to leave the switch opt-in. The next comparison tests
sharing preparation across consecutive morph dispatches with `KYTY_DISPATCH_RUN_PREP`. Its menu
verification passed (`early-runverify2`), but the warm menu test (`early-runpace2`) gave 58.08 FPS
with both switches on versus 58.52 FPS with both off. Both stayed off until the wide-shot test above.
See [dispatch batching](dispatch-batching.md) for the checks and benchmark procedure.

## 2026-12-11 – Faster morph preparation in the menu

The two morph decoders used 43% less worker time in a same-process menu test. Present intervals
were unchanged at the menu cap.
The test keeps the same jobs, shaders and graphics settings. Details and verification results are
at the end of [dispatch batching](dispatch-batching.md).

## 2026-12-09 – Depth targets cleared whole are no longer uploaded first

The image churn of the substitution screen (FINDINGS.md) also happens in the menu. A hang trace of the 20 MB block
at `0x1388420000` (hybrid-run406, `KYTY_HANG_TRACE_CP_WATCH`, new cp.csv events `refresh`, `rt-rect`,
`materialize`) shows each frame's compute passes writing scratch buffers there. The 1920x1080 depth target
(8.8 MB), a 768x768 one and three 256x512 ones lie over the same memory. Each was therefore "buffer-modified" at
its next binding and re-uploaded whole (~1,100 times per 20 s each), then cleared by its draw's depth load op.
Kyty: `KYTY_DEPTH_CLEAR_DISCARD=1` (on in `hybrid-env.cmd`) decides the draw's depth clear (DB clear or HTile
clear state) before the target is refreshed. When the clear covers every texel of a single-level image (render
area and layer count), the refresh is taken as done without an upload. The stencil plane is refreshed as before.
After the draw's BeginRendering, a check confirms that a new rendering instance began, which is the one whose
load op is the clear. Verify mode (hybrid-run407): ~1,750 skippable uploads per 10 s (~5.7 GB), 0 mismatches.
Before/after in the menu, alternating (hybrid-run408/410 off, 409/411 on, last 50 s): GPU busy per frame
median 10.32/10.43 → 10.11/10.23 ms, p95 14.74/15.16 → 14.22/14.41 ms. CP time unchanged; fps unchanged (vsync
cap). Left: the colour targets in the block (the menu's 4.7 MB render target once a frame; the substitution
screen's 16.7 MB format-71 image).

## 2026-12-09 – A byte recheck would not beat the stream copy

`KYTY_STREAM_RECHECK_STATS=1` (diagnostic) timed the certificate proposed below against the copy it would save.
In the menu (hybrid-run404), ~560 stream copies a frame end at an ordering point with unchanged bytes (0 changed
of ~1.26 million). Rechecking them costs ~145 ns each (read ~3 KB, XXH3), but the CP's whole miss path costs
~110 ns, because deferred stream copies leave the memcpy to the recorder thread. All of it is ~0.06 ms a frame.
Dropped: stream copies are not where the CP's time goes. Details: `docs/parallel-commit.md`, end of "Stage 5b,
sixth slice".

## 2026-12-09 – Stream copies across dispatches: correct, but not where the refusals are

Kyty: `KYTY_STREAM_CROSS_DISPATCH=1` (off by default, not in `hybrid-env.cmd`) lets the binding memo reuse a stream
copy after a dispatch packet moves the sync epoch. A dispatch is no ordering point, the rule worker copies already
use. Verify (copies made at once, hybrid-run397): ~45,000 reuses per 10 s, all bytes the same. Worker-hit verify
(hybrid-run402): 0 mismatches. It reuses ~57,000 copies per 10 s in the default setup, but commit time does not
move (9.37 against 9.32/9.50 ms, hybrid-run399-401). The workers' ~380,000 `hit stream-epoch` refusals all
cross real ordering points (~150 waits and ~80 CP slices a frame). Across those, the guest bytes almost never
change: 0 of ~1.6 million rechecked worker copies per 10 s. So the certificate they need is a byte recheck after
the ordering point, work for a stage-5 commit worker. Fixed on the way: a recorded worker copy took its epoch
after its byte check, a small race. Also: the first verify runs compared deferred copies that were not in the ring
yet. Details: `docs/parallel-commit.md`, "Stage 5b, sixth slice".

## 2026-12-09 – Why the workers missed: a memo hash that ignored the low address bits

A new "WorkerMiss" line (with the worker probes on) breaks down, per binding the CP still looks up itself, why no
worker answer was bound. In the menu, almost all dispatch misses came from MLB binding formatted ranges in pairs 8
bytes apart with one size. The binding memos hashed `vaddr >> 4`, so both ranges of a pair took one slot and
evicted each other at every dispatch, at any table size. The hashes now use every address bit (read memo,
written-epoch memo, range memo, GPU-write log). With the worker switches on, dispatch stages that need no CP
lookup went from 20.8 % to 52.9 % (74.6 % with `KYTY_BINDING_MEMO_BITS=18`). The written memo accepts 88 % instead
of 75 %. Verify: 0 mismatches (hybrid-run393). No CP time change in the default setup (hybrid-run391/392 against
378/380). Details: `docs/parallel-commit.md`, "Stage 5b, fifth slice".

## 2026-12-09 – Parallel commit 5b, fourth slice: texel reads through the read memo; worker ring per worker

Kyty: `KYTY_TEXEL_READ_MEMO=1` (on in `hybrid-env.cmd`). A formatted buffer read of pages that hold no registered
image (`NoImagesOnPages`, the lock-free page counts) is a plain read binding, so it goes through the binding memo,
and the draw-prep workers probe it. In the menu every texel read qualified: ~890,000 per 10 s, verify 0 mismatches
(hybrid-run366), plus memo and probe verify 0 (hybrid-run367). `disp.rebind` is about 0.13 ms a frame lower, with
the worker stages and without them (hybrid-run374-381, alternating). Commit total and fps are unchanged.

Found on the way: the worker stream ring was split into 16 segments for 6 workers. 40 of its 64 MiB were never
used, and the workers' segments ran full (1.8-3.8 million refused copies per 10 s). It is now split by worker
count (workers + 1), with 0 full: draw stages answered wholly by workers went from 62 % to 85 % at the same 64 MiB.
With every worker switch on, 20.6 % of dispatch stages need no CP lookup (from ~1 %; hybrid-run382). Details:
`docs/parallel-commit.md`, "Stage 5b, fourth slice".

## 2026-12-09 – Parallel commit 5b, third slice: written answers bound; formatted reads block dispatches

Kyty: `KYTY_WRITTEN_PROBE=1` lets the CP bind a worker's certified written answer without its lookup;
`KYTY_WRITTEN_EPOCH_TEXEL=1` puts formatted writable bindings through the written-epoch memo and the probes
(their synchronization is the same as plain written ones); a memo key fix (always on) stops a range bound with and
without `FindBuffers`' buffer id from evicting itself. Verify hybrid-run353/359 with the memo's own verify mode:
0 mismatches. With texel and 32,768 slots (`KYTY_WRITTEN_EPOCH_BITS=15`) the memo accepts 81 % and workers answer
~850,000 dispatch bindings per 10 s (hybrid-run361-364). No CP time change (hybrid-run349-352, 362-365): the lookup
was never the cost. The new "WorkerRebind" line shows why dispatches stay on the CP: ~1 % of dispatch stages need
no CP lookup, held back by formatted *reads* (~900,000 per 10 s, image synchronization) and plain read misses.
Next: a "no image in this range" certificate so texel reads use the read memo and probes
(`docs/parallel-commit.md`, "Stage 5b, third slice").

## 2026-12-08 – Parallel commit 5b, second slice: workers probe written bindings

Kyty `KYTY_WRITTEN_PROBE=verify` (off by default, diagnostic): the written-epoch memo's slots got a sequence word
(and keep their binding), so the draw-prep workers can read them; the workers probe every whole writable binding
they plan and the CP compares each probe whose certificate still holds with the binding it obtained. Verify
hybrid-run347 (menu, with `KYTY_DRAW_PREP_DISPATCH_PLAN=1`): ~19,500 written probes a second (78 % of the CP's
written-epoch lookups), 69 % of them hits, all certified at the binding; ~135,000 held probes every 10 s agreed
with the CP's binding, **0 mismatches, 0 races**. 9 % of the held probes found records the CP's own lookup had
lost to slot reuse. No speed change by itself (verify only); it gives a worker the certified buffer of a written
binding, which committing dispatches on workers needs (`docs/parallel-commit.md`, "Stage 5b, second slice").

## 2026-12-08 – Parallel commit 5b, first slice: the GPU-write log

Kyty `KYTY_GPU_WRITE_LOG=1` (off by default): the buffer cache's write-tick marks are batched per recording
(`WriteTickLog`), exact repeats dropped, and assigned to the map at the first read or tick change. Every read
sees the map eager assignment gives. Model test in `memory_tracker_tests`; verify hybrid-run342: 0 mismatches,
~104,000 marks a second, only 9 % exact repeats within a recording. A/B/A/B hybrid-run343-346 (menu): buffer
resolution of dispatches ~0.04 ms a frame less. Small on its own; it is the hand-off for commit workers. The
diagnostics build (hybrid-run341) put writable storage bindings at ~0.6 ms a frame and read misses copied to the
stream ring at ~2 ms a frame, the larger binding cost. Next 5b slice: worker probes of written bindings against
the written-epoch memo (`docs/parallel-commit.md`, "Stage 5b, first slice").

## 2026-12-08 – Parallel commit 5a, first slice: dispatch binding plans; written buffers are the dispatch cost

Kyty `KYTY_DRAW_PREP_DISPATCH_PLAN=1` (off by default): draw-prep workers also plan a dispatch's bindings, so the
existing certificates, verify modes and stages 1-3 cover dispatches. Verify hybrid-run331: 99.9 % of ~1.08 million
window dispatches per 10 s use a plan, 0 mismatches in ~41 million plan-item checks and ~7.1 million probes.
A/B/C hybrid-run332-337: ~0.1 ms a frame less dispatch preparation, buffer resolution unchanged. The CP sampler
(hybrid-run339) shows why: a third of `RebindBuffers` is the side effects of buffers a dispatch writes (GPU-write
marks, image preserve/disown, invalidation). So 5b (logged GPU-write marks) comes before worker-encoded dispatch
fragments. Details in `docs/parallel-commit.md`, "Stage 5a, first slice".

## 2026-12-08 – Parallel commit stage 4c: image-state logs; workers stop at the first transition

Kyty `KYTY_CP_IMAGE_LOG=1|verify` (with chunks on, off by default) logs per CP chunk the image states the chunk
relied on and changed; image state changes only in `Image::GetBarriers` and `Image::AdoptState`, which report to
the log. Menu verify run hybrid-run326: 0 unlogged changes in ~8.7 million checks per 10 s. 83 % of chunks change
no image state, and 92 % of draws and dispatches come before their chunk's first change. So stage 5 needs no
transitions emitted ahead of a fragment: a worker stops its chunk at the first image-state change and the CP
checks the ~13 assumed states at the splice. Cost with the switch off inside the spread (hybrid-run327-328).
Details in `docs/parallel-commit.md`, "Stage 4c".

## 2026-12-08 – Parallel commit stage 4b: chunk edges, and what they must carry

Kyty `KYTY_CP_FRAGMENT_OPS=<N>` (with `KYTY_CP_FRAGMENTS=1`, off by default) cuts the CP's ops into chunks of N
draws and dispatches, one fragment each: the unit a commit worker will take in stage 5. At each edge the emission
state returns to a state a worker can assume. The first version reset everything there and cost the GPU ~1 ms a
frame in the menu (GPU busy 11.2-11.4 against 10.4 ms, hybrid-run309-312). Leaving out one part at a time
(hybrid-run315-320) put the whole cost on two parts: flushing the pending barrier batch, and closing the
dispatch-overlap chain. Ending rendering and forgetting bound state cost nothing measurable, so the planned
End/Begin render-pass elision is not needed. The edge now carries both over (`KYTY_CP_FRAGMENT_EDGE`, default
27). Verify run hybrid-run321: 0 recorder mismatches, ~343,000 edges per 10 s, 84 % of them with barriers still
pending. A/B/A/B hybrid-run322-325: GPU busy 10.39 / 10.31 / 10.40 / 10.33 ms, CP work ops inside the spread.
Stage 5 has to hand the pending batch from one chunk to the next and merge it into the next chunk's first flush;
details in `docs/parallel-commit.md`, "Stage 4b".

## 2026-12-08 – Parallel commit stages 4-5 planned; 4a (command fragments) built

The wide shot's CP profile (cap-20261208-010442) is flat, with no function above ~6 % self, so the gain has to
come from committing on more threads. `docs/parallel-commit.md`, section "Stages 4-5: the concrete plan", lists
what still ties the commit to the CP: the emission state, not the caches. The pieces are 4a fragments, 4b
emission state per fragment, 4c layout logs, 5a commit workers for ops without ordered effects, and 5b logged side
effects. Expected after 5a: ~6 ms of CP off a wide-shot frame.

4a is built (Kyty `KYTY_CP_FRAGMENTS=1`, off by default): packet buffers filled by any thread and spliced into the
recorder ring with one packet. Menu verify run hybrid-run303: ~950,000 fragments per 10 s, 0 mismatches. A/B
hybrid-run304-307: no cost outside the run-to-run spread. No speed change is expected from 4a alone.

## 2026-12-08 – Player captures after the two fallback fixes: fallbacks gone, still 30 fps

The player's F12 captures with commit 962047f (cap-20261208-010311 substitution screen, cap-20261208-010442 wide
shot), against cap-20261207-134931 / 135037. `work/scratch/cp_cmp.py` puts the CP categories side by side.
- Mismatch and backing fallbacks are 0 in both scenes (were 75 + 41 and 27 + 7 draws a frame).
- Frame time unchanged: 33 ms (two vblanks) in both.
- **The substitution screen is GPU-bound, not CP-bound** (corrects the earlier "GPU 17 ms"): GPU busy 28.8-29.4 ms
  a frame with no idle time, while the CP is idle ~4.7 ms a frame. Draw commit 11.4 to 10.7 ms there, which
  cannot show. GPU time is spread out: the largest single item is compute shader `0x3883335bdf871ce5`, one
  dispatch of ~2.9 ms a frame; next `0x6aff9a78726acbd9` (66 dispatches, 1.75 ms).
- The wide shot stays CP-bound (GPU starved ~16 ms a frame), CP ~27 ms. This capture had more work than the old one
  (draws 1,875 to 2,097 a frame, dispatch categories +21 %), so totals do not compare; draw commit per committed
  draw 6.5 to 6.1 µs.

## 2026-12-08 – Shaders stored in the game executable no longer fall back to the serial preparation

- Some of the game's shaders (header and code) live in its executable's data segment (`0x343c000`, the `.bss`
  of `eboot.elf`), which Kyty neither owns nor tracks. The serial path reads and hashes them in place when the
  clean backing read fails; a draw-prep worker failed the whole preparation instead ("backing"), so every draw and
  dispatch using them was prepared again on the command thread.
- New: `KYTY_DRAW_PREP_UNOWNED_READS` (default on, `0` off). A worker reads such a range (outside every range the
  address space owns, every page committed and readable) from the guest mapping, as the serial path does, and
  records it apart from the certificate (`ReadSet::RecordUnowned`, `RecordUnownedDigest` for hashed code). No
  tracker or coherence log covers those bytes, so the commit compares every one of them again (code by its XXH3),
  whatever the certificate mode.
- Menu (hybrid-run297): backing fallbacks 4,100 draws and 19,400 dispatches per 10 s to 0. Player runs before
  both fixes had, per 10 s, 13,500 mismatch + 2,700 backing draws and 26,000 backing dispatches in the wide shot
  (hybrid-run259-user), 25,000 + 16,000 draws and 17,000 dispatches on the substitution screen (hybrid-run280):
  roughly 55 draws + 90 dispatches (wide shot) and 140 draws + 60 dispatches (substitution) a frame no longer
  prepared on the CP. Menu A/B (hybrid-run299 on, 300 off): within noise (few such draws there).
- `KYTY_DRAW_PREP_VERIFY=exit` (hybrid-run298): ~355,000 draws and ~543,000 dispatches per 10 s compared with the
  serial preparation over the whole menu run, no difference. `draw_prep_tests` (new `TestReadSetUnowned`) pass;
  the target links again (it lacked `gpuTouchedPages.cpp` and `common`).
- Diagnostics: with `KYTY_HANG_TRACE=1`, `unclean.csv` lists the ranges a worker cannot read
  (`backing-worker-owned` / `backing-worker-unowned`), and host callers inside `kyty_gpu.dll` print as
  `kyty+0x<rva>` (resolve with `llvm-symbolizer --obj=work/kyty-gpu/kyty_gpu.dll --relative-address`).

## 2026-12-08 – Alpha-to-mask draws no longer fall back to the serial preparation

- The command processor counts a pixel shader as active when alpha to mask is on (a coverage side effect);
  the draw-prep workers' copy of that rule lacked it. Every such draw without a color output was refused at
  commit ("mismatch") and its programs were prepared again on the CP. Both sides now call one function,
  `DrawPrep::PixelShaderActive`.
- Menu (hybrid-run289 before, 290 after, same switches): mismatch fallbacks 34,000 to 0 per 10 s; draws
  falling back to the serial path 6.4 % to 1.6 %; draw commit 9.1-9.3 to 8.7-8.9 µs (at the edge of the
  run-to-run spread). Player captures before the fix had 75 such draws a frame on the substitution screen and
  27 in the wide shot (each ~6 µs of program preparation on the CP: ~0.5 ms and ~0.2 ms a frame).
- `KYTY_DRAW_PREP_VERIFY=exit` (hybrid-run292): ~350,000 prepared draws per 10 s compared with the serial
  preparation over the whole menu run, no difference.

## 2026-12-08 – Parallel commit stage 3, first part: the CP binds the workers' memo hits (`KYTY_WORKER_HITS`, off)

Details: [parallel-commit.md](parallel-commit.md), section "Stage 3, first part".
- The CP binds a worker's memo-hit probe when its certificate holds (signature, structure epoch, sync epoch or
  a clean cross-epoch hit, tick for stream copies), without its own memo lookup.
- Menu verify (hybrid-run285): ~3.1 million hits compared per 10 s, 0 mismatches. On (hybrid-run286): 3.06
  million of ~3.5 million bound per 10 s.
- Speed: A/B/A/B in the menu (hybrid-run286-289) within run-to-run noise (±0.3 µs a draw). A memo lookup was
  already cheap; the CP's draw time is in buffer syncs and stream copies, the next steps.

## 2026-12-07 – Profiles of both slow scenes with correct names; write-tick map without allocations

The player's F12 captures with the `KYTY_DEBUG_LINES` DLL (cap-20261207-134931 substitution screen,
cap-20261207-135037 wide shot). `work/scratch/cp_lines.py` expands inlined frames to file:line.
- **Both scenes are CP-bound at 30 fps.** Wide shot: CP busy 99 %, ~24 ms a frame, GPU 11 ms. Substitution
  screen: CP 21.5 ms, GPU 17 ms. The CP time is spread out: no function above ~2.5 % self once inlined
  frames are named. Draws 53 % of the CP, dispatches 32 % (wide shot). So no single CP fix gives the frame
  rate; the parallel-commit stages remain the path.
- **The substitution screen's image traffic** (hybrid-run280, `KYTY_TEXTURE_UPLOAD_STATS=1`, the player on
  that screen): every frame, images in one reused 20 MB block at `0x1388420000` hand their bytes back and forth.
  The 16.7 MB 1920x1080 image (format 71) is copied into a buffer 3 times a frame (tiler downloads) and
  uploaded 3 times; the 8.8 MB one (format 22) 3 times; five smaller ones 1-2 times. All "buffer-written", none
  CPU-written: ~3.2 GB/s. Costs the GPU ~1.7 ms a frame, the CP little. Why the images re-read each other's
  bytes needs a trace of that range on that screen (`KYTY_HANG_TRACE=1`, `KYTY_HANG_TRACE_CP_WATCH`).
- **`WriteTickMap::Assign`** (each written buffer binding) was 2.9 % of the wide shot's CP, mostly `std::map`
  node allocation. A range written again by a later recording now updates its entry in place, and erased nodes
  are reused. Benchmark (`work/scratch/wtm_bench`, 2.4 million assigns of a binding-like pattern): 160 to
  95 ns an assign, identical results; about 0.3 ms a frame in the wide shot. `memory_tracker_tests` (its
  per-byte model test now also rewrites exact ranges) passes; it had stopped linking (missing
  `gpuTouchedPages.cpp`), fixed. Menu A/B/A (hybrid-run281-283): within noise, as expected (few written
  buffers there).

## 2026-12-07 – Parallel commit stage 2: stream copies on the workers (`KYTY_WORKER_STREAM`, off by default)

Details: [parallel-commit.md](parallel-commit.md), section "Stage 2".
- **Profile correction:** release builds have no debug info, so `UpdateRegionWatchers<0,1,0>` in CP profiles is
  the dispatch handler mislabelled, not page protection. Wide shot (cap-20261207-114246): CP busy 99.6 %, draws
  49 % of it, dispatches 29.5 %, read bindings 8.5 %. A profiling build with line tables names samples correctly:
  `KYTY_DEBUG_LINES=ON` through `tools/build_kyty_variant.cmd prof` (same code, the DLL is the same size). Menu
  with it (hybrid-run279): draws 56 % of the CP, dispatches 23 %, and no function above ~6 % self.
- Workers copy each stream range while preparing the draw, into their own segment of a second ring, with an
  XXH3 digest. The CP binds the copy when its certificate holds. Menu: 43 % of draws now have no shared-state side
  effect (was 2.8 %); 99.7 % of worker copies bound. Verify: 0 changed bytes in ~3 million copies per 10 s.
  No measurable speed change by itself (hybrid-run275-278).
- Pitfalls found: the GPU-visible ring is very slow to read from the CPU (a `memcmp` against it tripled the draw
  time), and `GuestBackingAlias` takes the mapping lock on every call.

## 2026-12-07 – Parallel commit stages 0 and 1: run statistics, worker-readable binding memo (`KYTY_BINDING_PROBE`)

Details and numbers: [parallel-commit.md](parallel-commit.md).
- **Stage 0** (`KYTY_RUN_STATS=1`, player run hybrid-run259-user). Wide shot: 23.8 ms of draw and dispatch commit
  a frame, 89 % of it in runs of 16+ ops between hard ordering points. Substitution screen: 18.8 ms and 82 %.
  ~94 % of draws make stream copies, and almost none is a pure cache hit.
- **Side finding:** the substitution screen re-uploads ~88 MB of images a frame (3.4 GB/s, 2.2 GB/s through the
  tiler), costing ~1.7 ms of GPU a frame. Not looked into yet.
- **Stage 1**: the draw-prep workers can read the binding memo (a per-slot sequence word) and the tracker
  (`MemoryTracker::ProbeDirty`, a consistent lock-free snapshot) without locks. `KYTY_BINDING_PROBE=verify`
  compares their answers with the CP's. Menu (hybrid-run261): 49.5 million agreements, 0 mismatches. The
  workers answered 86-88 % of the CP's memo hits and 97 % of its stream copies. No cost with the switch off
  (hybrid-run262).

## 2026-12-05 – Nsight traces of both slow scenes; lane-local compute with per-lane LDS (`KYTY_LANE_LOCAL=1`, on)

**Nsight GPU Trace** (launched through the Nsight MCP server with `work/scratch/nsight-env.json`; traces in
`work/scratch/nsight/`). Shaders were named with `tools/progcache.py find-lines` (a trace's SPIR-V line count is
the instruction count plus a few header lines).
- Wide shot: ~22 ms of GPU a frame (~40 fps). The top shader is the fragment shader `0x97b05ce7`, 13.5 %.
- Substitution screen (the player heads): `cs:0x3883335b` 12 %, `f7c13e41` 10.5 % (instruction-cache misses
  from its 264k-word SPIR-V), `6aff9a78` 9.3 %. `3883335b` waits on memory latency (WAIT stalls 51 %). Its 384-thread
  workgroups are several waves, so `KYTY_WAVE64_WARPS` (one-wave groups only) does not apply. Each host thread ran
  two guest lanes in series.

**Why lane-local refused it.** `KYTY_LANE_LOCAL` (chenxiao07) runs a proven program one lane per host thread for
any workgroup, but its proof refused all LDS. `3883335b` uses LDS only to spill four values per lane: the
address is `4*(x + 8y + 64z)` from the local thread ID, offsets 0/1536/3072/4608, no barriers. The proof
(`LaneLocal.cpp`) now tracks, per VGPR, a form `a*x + b*y + c*z + k` of the thread ID through moves, adds, shifts
and multiplies by constants. A write keeps the form only under an EXEC holding every lane, or if the form is the
same as before. An LDS read or write passes if:
- its address has such a form;
- no byte is touched by two threads of the workgroup (checked over every thread);
- it stays inside the allocation.

Translate passes the workgroup (`LaneLocalWorkgroup`). `tests/LaneLocalTests.cpp` has 6 new cases (29/29 pass).
The corpus tool takes `KYTY_CORPUS_SUBGROUPS32=1`. Offline, `3883335b` goes from 68,892 to 32,765 SPIR-V words.
Menu smoke run (hybrid-run255): 63 of 89 compute programs are lane-local, no errors. Refused programs either
really share LDS (9) or read other lanes (`V_MOVREL`, `V_WRITELANE`: `f7c13e41`, `17052baf`, `6aff9a78`).

**The player's run with it on** (hybrid-run256-user):

| Capture | Frame (med / p95) | GPU a frame | CP busy | Bound by |
|---|---|---|---|---|
| 213650 (substitution screen) | 33.2 / 33.6 ms | 26.8 ms (cap-194357: 32.5) | 21.0 ms | both |
| 213620 (wide shot) | 33.2 / 33.6 ms | 13.7 ms | 25.9 ms | **CP** (2,060 commits, commit 12.4 ms) |

- `3883335b`: 3.45 to 2.56 ms a dispatch (2 a frame). The same shader with the same dispatch count, but the two
  numbers come from different sessions.
- The substitution screen's compute went from 21.2 to 15.7 ms a frame. That scene also had fewer `6aff9a78`
  dispatches (64 vs 112), so not all of the drop is this change.
- Both scenes stay at 30 fps, because the command thread is over one vblank in both (21-26 ms). The wide shot's
  GPU (13.7 ms) now has room. The next big cost common to both is the CP's draw commit (A2).

## 2026-12-05 – Which slow scenes are GPU-bound, and what a draw's commit costs (A2 sizing)

**Per capture** (hybrid-run252-user and run250-user, F12 captures; medians from pace.csv and cp-frames.csv):

| Capture | Frame (med / p95) | GPU busy | CP busy | CP idle | Bound by |
|---|---|---|---|---|---|
| 193501 | 17.0 / 33.6 ms | 9.9 ms | 23.0 ms | 0.1 ms | CP |
| 193630 | 16.7 / 33.3 | 13.7 | 16.6 | 0.3 | CP, near 60 fps |
| 193715 | 33.3 / 34.1 | 14.7 | 30.2 | 0.1 | CP (draws 13.3 ms, dispatches 11.2 ms) |
| 194248 | 16.8 / 33.6 | 21.9 | 21.5 | 0.3 | both; plus 12.5 ms/frame in fault handlers |
| 194357 (substitution screen, player heads; first named the wide shot) | 33.4 / 33.7 | **32.5** | 23.9 | 9.3 | **GPU** |
| 194658 (substitute screen) | 16.7 / 33.5 | 18.0 | 14.2 | 5.1 | faults: 59.7 ms/frame in fault handlers |

**The substitution screen is GPU-bound** (the player says cap-194357 is the screen where a substitute is
picked and the players' heads render, not the wide shot; the wide shot traced later runs at ~40 fps). Its GPU profile (6 pass-stamped frames every 2 s) is 21.2 ms of compute
segments and 11.6 ms of render passes a frame. `cs:0x3883335bdf871ce5` alone takes **6.9 ms**: 2 dispatches a
frame at 3.4 ms each, 17.7 % of GPU time, the same in every measured frame. Then `6aff9a78` 3.6 ms (112
dispatches), `17052baf` 2.0 ms, `f7c13e41` 2.0 ms. `3883335b` is 1,980 guest dwords and 69,129 SPIR-V words
(13.7k instructions: 4.6k bitcasts, 1.6k phis, 950 selects, 876 extended math, 374 ballots), with no `OpSwitch`
(`tools/spv_ops.py`). So it is not the indexed-register ladder of `17052baf` (324 switches). Why it takes
3.4 ms needs a shader profile of the wide shot (Nsight GPU Trace, with the player).

**What a draw's commit costs** (hybrid-run254, menu, diagnostics build, `KYTY_CP_COMMIT_STATS=steps`,
`KYTY_CP_GAP_STATS=1`; ~1,200 draws a frame; diagnostics add about 0.7 µs a draw):
- 81 % of draws start a draw run, so `KYTY_DRAW_RUN` continues only 16 %. Why they start: the pipeline changed
  58 %, the structure 28 %, the rendering instance 12 %. 390k of 523k draws per 10 s are runs of one.
- A starting draw costs 11.2 µs, a continuation 4.5 µs. Phases of a starting draw, in µs: buffers 2.01
  (read-binding misses 1.08, hits 0.48), prepare bindings 1.69 (textures 1.40), commit bindings 1.68, emit 1.26
  (draw-run record 0.70), programs 0.95, images 0.84 (views 0.80), vertex/index 0.73, targets 0.46, attachment
  acquisition 0.44, FindBuffers 0.43, setup 0.31, post 0.25, pipeline 0.17.
- The part a second thread could take without touching the caches is the descriptor list, push constants and
  the descriptor push or set (`cbbuild` + `cbpushconst` + `cbdescriptors`, 1.3 µs of a 13.4 µs pipeline start),
  plus the small emit steps: about 10-15 % of draw time. Everything else is the buffer cache, texture cache,
  tracker and memos that the draw-prep workers deliberately leave to the CP (`bindingPlan.h`): the workers
  already do every pure part (P4b). Parallel recording of whole draws needs those caches to be safe across
  threads.
- The threads have room: in the wide shot the CP recorder thread spends ~20 % of its time in the driver and
  the rest spinning or waiting; DrawPrep#1/#2 mostly spin.

## 2026-12-05 – Dispatch grouping built and on (`KYTY_DISPATCH_GROUP=1`)

Design and findings: [dispatch-batching.md](dispatch-batching.md), section "As built".

**Verify** (`KYTY_DISPATCH_GROUP=verify`, hybrid-run248, menu): about 222k written spans compared per 10 s,
0 mismatches.

**Write-range spans were 8 bytes loose on each side** (`WriteRangeEvaluator::AccessSpan`). Buffers without
atomics now get exact dword spans. This also narrows what the normal path marks as GPU-written.

**Batching** (menu, per 10 s, on): 240k dispatches became 32k batches (7.5 each).
- Not grouped: 73k with images, and 195k from 14 "address memory" (BDA) programs, which have no variant yet.

**Menu A/B**, alternating off/on, last 60 s (work/scratch/ab-group-r1/r2):

| | off | on |
|---|---|---|
| fps | 57.4 / 58.6 | 59.1 / 59.4 |
| game frame median ms | 17.18 / 16.86 | 16.80 / 16.73 |
| game frame p95 ms | 20.56 / 19.84 | 19.50 / 19.21 |
| frames over one vblank | 155 / 83 | 56 / 37 |

- Command thread `disp.*`: about 4.2 to 3.8 ms a frame.

**CP sampler** (hybrid-run249): what the grouping costs per frame.
- Append: about 0.15 ms (write-range proof, conflict checks).
- Flush: about 0.23 ms, two thirds of it in `BufferCache::ObtainWrittenBuffer` per window
  (`PreserveImagesForGpuWrite`, locks).

**Next:** trim the window binding cost, cover the BDA programs, then the wide shot.

**The player's match with grouping on.**
- Runner pitch: 59.2 fps, 1.4 % slow frames (cap-191256, hybrid-run250-user).
- One freeze after "Pitch thrown", when the camera cut to the wide shot:
  - the game reported "GPU busy… Kick failed to complete";
  - the CP's 10-s counters stopped;
  - the Windows event log has no GPU timeout, and the log has no device loss.
  - The player could not reproduce it (hybrid-run252-user). `tools/hang_dump.sh <out>` attaches cdb
    non-invasively and prints every thread's stack, for the next freeze; it was tested on a live menu run.

**Wide shot** (cap-194357, hybrid-run252-user; in fact the substitution screen, see the entry above): 30.1 fps,
**GPU-bound** (corrected in the entry above; this entry first said CP-bound). `tools/cp_frames_compare.py` gives the median per CP frame, against the morning's
wide shot without grouping (cap-164129):

| | before | after |
|---|---|---|
| CP busy | 26.0 ms | 23.9 ms |
| disp.rebind | 3.38 ms | 2.07 ms |
| disp.program | 1.07 ms | 0.80 ms |
| disp.emit | 1.07 ms | 0.68 ms |
| commit (draws) | 12.9 ms | 11.7 ms |

- ~~GPU busy is 13.1 ms median, so the GPU is not the limit.~~ Wrong: the capture's pace.csv gives GPU busy
  32.5 ms median, and the CP is idle 9.3 ms a frame (entry above).
- CP split: draws about 70 % (~2,270 draws a frame, about 7 µs each), dispatches about 28 %; the grouping's own
  append and flush are 5.4 %.
- Gameplay coverage per 10 s: about 165k dispatches grouped; not grouped: 138k from address-memory (BDA)
  programs and 77k with images.
- Even with dispatches at zero cost, the draws alone (~16.6 ms) fill the 16.7 ms budget. So 60 fps in the wide
  shot needs the draw side too, once the GPU is under 16.7 ms.

## 2026-12-05 – A1 and dispatch batching measured (nothing built)

**Stream copies** (`KYTY_STREAM_COPY_STATS=1`, hybrid-run232, menu, steady state between frames 3,000 and 3,600):
- 6,300 stream copies a frame, 3.2 MiB in total.
- They cover only 672 distinct 4 KiB pages (2.7 MiB); 990 of the copies repeat a range already copied that frame.
- So copying each CPU-written page once per submission would copy less than the per-binding copies do now.

The mirror-buffer A1 still needs to know which pages changed. The rings live in guest memory that AnyPS5 maps as a
shared section with an alias view (0x1080000000 aliases 0x1680000000; ring writes fault at 0x1085…). Windows' write-watch
works only on private memory, which cannot be aliased. Protecting the pages instead costs ~23 µs per fault
(menu captures), about 15 ms a frame over 672 pages. A1 as planned is therefore blocked, not just large.

**Dispatch chains.**
- The wide shot has ~1,380 guest dispatches a frame, mostly chains of 5-11 shaders repeated 25-40 times.
- The menu runs the same shaders (~920 a frame), so the work can be measured without a player.
- The dispatch-run counters (hybrid-run232): of 1.7 M same-shader dispatches, 0.4 M continued; 6.6 M bindings
  were resolved again because a V# moved, 1.25 M because user data changed.
- `KYTY_BINDING_VLOG=8e625f4056266a9c` (hybrid-run234) shows that shader's 204-dispatch run:
  - every V# moves by exactly one job's size: b1/b2/b4 read 12.1 MiB contiguous, b3 0.6 MiB, b0 a 16-byte constant ring;
  - b5 writes 21 MiB of ranges inside a 36 MiB window.
  - So one binding per window plus a per-job offset table covers the whole run, the morph batch's shape.
  - That run is worth ~1 ms of CP a frame. The larger part of the wide shot's dispatch time is in interleaved
    chains, which can only be batched after reordering them across repeats.

## 2026-12-05 – Frame chain: end-of-frame interrupt raised ahead of the GPU (`KYTY_EOP_AHEAD`, opt-in)

**Bindings (A1) measured first.** In the diagnostic build's menu run (hybrid-run223), about 20k binding lookups per frame cost
about 4 ms of CP time in release, spread over many small costs. Stream copies of CPU-written rings are the
largest part (about 5.9k misses a frame at ~400 ns). No single change there is worth more than a fraction of that.

**The frame chain is the structural cost.** The CP trace (hybrid-run224, `KYTY_HANG_TRACE_CP=1`) shows one
end-of-pipe label with an interrupt per frame (`0x20a4ca490`, counter values). The game waits for that interrupt
for frame N, then submits frame N+1 about 0.05 ms later, so a frame costs CP translation plus the GPU's tail in series.
On the console the command processor is hardware and that tail overlaps.

`KYTY_EOP_AHEAD=1` writes that label and raises its interrupt as soon as the CP has finished the submission that
holds it. It runs at most one such event ahead of the GPU: the next one waits for the previous one's tick.
Two crashes on the way showed what "frame done" lets the game do. Both had the same bad label address,
0x1300000001, at the same tick:
- The game reuses the same top-level command buffer every frame. So the label waits for the end of its submission,
  not for the CP to reach the packet: the sequencer may still be reading the packets after it.
- The game keeps small per-buffer labels (value 1) inside its command memory and rewrites that memory once it
  hears "frame done". A split-mode label written later at completion landed in the next frame's packets.
  So every earlier pending label of the frame (tick up to the event's) is written first, with its record-time
  value, and its completion then skips the write (`GuestGpu::WriteDeferredLabelsAhead`). A pending GDS snapshot,
  whose value only the GPU has, makes the event wait for its tick instead. With `KYTY_EOP_TIMESTAMPS=gpu`, those
  clock values then hold CP time, as in record mode.

Menu, same build, alternate runs:

| | off | on |
|---|---:|---:|
| pace log, last 40 s (228 / 229): fps | 55.1 | 57.1 |
| game frame median / p95 | 18.15 / 21.32 ms | 17.47 / 20.50 ms |
| frames over one vblank | 195 | 115 |
| F12 capture (231 / 230): fps | 49.3 | 53.2 |
| frames ≥ 25 ms | 21.6 % | 12.7 % |
| CP idle per frame | 1.71 ms | none |

The CP's commit work per frame is unchanged (10.03 vs 10.24 ms). The pace log's "cp" column grows only
because the CP now runs while the GPU finishes the previous frame. The expected gain is larger where the GPU tail is
long: runner pitch, where GPU busy is ~15.6 ms against ~13 ms of CP. In the menu, 1,874 of 3,600 events found a shared buffer
(`KYTY_SHARED_BUFFERS`, read and written in place) with a GPU write pending. `KYTY_EOP_AHEAD=strict` waits for
the GPU in that case if gameplay shows wrong data.

Player captures with it on (`work/scratch/user-caps/`), no image problems reported; now on in `hybrid-env.cmd`:

| Scene | Capture | fps | frames ≥ 25 ms | CP wall median | GPU per frame |
|---|---|---:|---:|---:|---:|
| Runner pitch, off | 14:49 (`144930`) | 54.2 | 10.8 % | 18.47 ms | ~15.6 ms busy |
| Runner pitch, on | 16:37 (`163714`) | 55.8 | 7.4 % | 17.86 ms (2.6 idle) | 17.5 ms pass-stamped |
| Runner pitch with a pitch selected, on | 16:37 (`163755`) | 59.3 | 1.1 % | 16.87 ms | ~17 ms |
| Wide stadium, on | 16:41 (`164129`) | 37.2 | median 33.1 ms | 26.2 ms, never idle | 12.3 ms |

The runner pitch is now GPU-bound. In its 17.5 ms of GPU time:
- `cs:0x6aff9a78`: 1.36 ms over 41 dispatches, plus 0.57 ms shared with `af6fd298`/`260eda6e`.
- `cs:0x17052baf`: 1.0 ms.
- Kyty's own work between guest ops (`segment.emulator`): 2.1 ms.
- The 3D grass (`vs:fbe3d141`, 740 draws a frame; called the crowd until 2026-12-25): 1.4 ms.

The wide shot is command-thread-bound. It has 1,946 draw commits and 1,664 dispatches a frame, against 1,706 commits at 14:08.
Its CP frame splits as: commit 13.3 ms, dispatch rebind 3.5 ms, other dispatch work 5.4 ms.
Binding work (ObtainBuffer, RebindBuffers, CommitBindings, PrepareBindings, FindBuffers, texture memo) is about a third
of the CP thread's own samples, ~8.6 ms a frame. That is A1's target.

## 2026-12-05 – Indexed VGPRs on by default

The player's 14:49 runner-pitch capture (`work/scratch/user-caps/cap-20261205-144930`, `KYTY_INDEXED_VGPRS=1`)
against 14:06 (off), from the op-stamped runs:
- `cs:0x17052baf` went from 176.7 to 80.5 µs a dispatch. The scene had 11 dispatches a frame against 36 at
  14:06, so compare per dispatch.
- Presented frames 54 fps (median 16.7 ms, p95 33.4 ms); GPU busy median 15.6 ms (p90 16.3 ms), now under budget.
- `cs:0x6aff9a78` is unchanged at ~45 µs a dispatch and is the largest compute cost left there.

`KYTY_INDEXED_VGPRS` is now on by default in Kyty's `CodegenOptions` (`=0` turns it off). `--movrel-only` passes;
hybrid-run221 reaches the menu at 38 s with no fault. The first start recompiles every shader once.

## 2026-12-05 – Runner pitch and wide stadium shot on the 256-byte retirement build

Player captures `cap-20261205-140635` and `cap-20261205-140801` are under `work/scratch/user-caps/`.

| Scene | Presented frame median / p95 | CP busy median / p95 | Pass-stamped GPU median / p95 | Sequencer lockstep reads |
|---|---:|---:|---:|---:|
| Runner pitch, 14:06 | 33.1 / 33.6 ms | 15.13 / 19.89 ms | 24.15 / 24.26 ms | 34 (1.69/s) |
| Wide stadium, 14:08 | 16.8 / 33.5 ms | 20.14 / 25.10 ms | 9.43 / 9.58 ms | 165 (8.21/s) |

**Wide stadium.** The 13:06 wide capture on page retirement had 22,431 lockstep reads (1,116/s). The new
capture recorded over 99% fewer stops. The two stadium shots have different
workloads (1,990 and 1,706 draw commits per frame), so their frame times include the effect of the scene.
Draw commit still costs 10.52 ms of CP time at the median. The processor used about 1,631 worker-prepared
binding plans per frame. Buffer resolution, texture view resolution and barrier/descriptor work remain
in commit after preparation. This is the serial work the mirror-binding design in
[the big gains plan](big-gains-plan.md#a1-in-kytys-terms-analysis-2026-12-04-nothing-built) targets.

**Runner pitch.** `17052baf` does 36 dispatches of 18 workgroups per frame here, in three chains of 12
interleaved with `c453f32c`. `17052baf` alone costs 6.36 ms/frame (174 µs median, 206 µs p95 per dispatch).
`6aff9a78` alone costs 2.31 ms/frame. Individual timestamps and pass timestamps agree on the cost of the
heavy chain. The three chains explain the tripling of `17052baf` GPU time since the 13:08 capture (12 calls).

**Addressable VGPRs in Kyty.** The old lowering expands every relative register access into SSA selects
across the possible registers and rebuilds switches from those selects. `KYTY_INDEXED_VGPRS=1` gives an
eligible one-wave compute shader directly indexed workgroup storage with disjoint slots for each guest
lane. Direct accesses retain their SSA values within a block and publish writes when the code takes an
indirect access or crosses a block boundary. Out-of-range reads select VGPR0. Inactive lanes and invalid
writes use a separate slot. Eligibility checks the actual device shared-memory limit and leaves room for
split-wave exchanges. If descriptor provenance needs SSA registers, the translator retries with them.

- Offline recompile of `17052baf` using its 64×1×1 workgroup and split waves. Vulkan 1.2 validation passes.
  The module goes from 511,112 to 206,938 words, and the 1,704 `OpSwitch` instructions disappear.
- The installed build with indexing enabled reached the main menu at 37 s (`work/scratch/hybrid-indexed-vgpr-smoke`).
  Startup replay compiled 524 permutations. In the saved runtime cache, the `17052baf` permutation matching
  the baseline's static state and resource specialization changed from 518,772 to 215,134 words. It was the
  only program using indexed VGPR storage in that cache.
- `shader_recompiler_compute_tests --movrel-only` passes lane 33 masked writes, fixed and indexed reads,
  and out-of-range cases in both wave layouts. The program-cache tests pass.
- `--indexed-vgpr-bench` runs the same 18-workgroup, 48-iteration read/write loop on the RTX 3060 Ti
  in alternating modes and checks every lane's checksum. Median GPU time per dispatch was 187.26 / 186.72 µs
  with SSA switches and 16.64 / 16.26 µs with direct indexing.

The new switch is opt-in pending the matching runner pitch capture. Capture the same pitch with 36 dispatches
of `17052baf` per frame and compare its pass-stamped segments and the whole GPU frame against 14:06.

## 2026-12-05 – Split-wave comparison and the cost of compute in the pitch

Self-play runs 220 (normal split waves) and 219 (four shaders on the skip list) finished. Both captured 44
dispatches of `6aff9a78` and 204 of `8e625f40` per frame. The raw traces contain no dispatch of `af6fd298` or
`2d8458d5` in either run. Each run covered 30 op-stamped frames and 24 pass-stamped frames.

| Self-play measurement | Normal split waves (220) | Skip list (219) |
|---|---:|---:|
| `6aff9a78`, mean µs per individually stamped dispatch | 30.0 | 37.7 |
| `8e625f40`, mean µs per individually stamped dispatch | 5.2 | 6.4 |
| `6aff9a78`, mean ms/frame in compute segments containing only this shader | 0.799 | 0.957 |
| Whole pass-stamped GPU frame, median / p95 ms | 10.71 / 11.12 | 10.95 / 11.33 |
| Presented frame, median / p95 ms outside the GPU profiling windows | 16.8 / 33.5 | 16.7 / 33.4 |

Keep split waves enabled for normal play. Run 220 logged 31 sync blocks for `6aff9a78`, yet it ran faster split
in this scene. The pair tests the GPU code and gives no evidence of a presented frame-time gain. The opt-in
`KYTY_WAVE64_WARPS_SKIP` switch can repeat this comparison for a named program.

The pitch captures from 13:07 and 13:08 have enough detail to time compute with overlap preserved. Section 9 of
`tools/capture_report.py` now associates each `segment.compute` timestamp with all the shaders dispatched since the
previous boundary. A segment containing several shaders contributes one time for the whole set. The sums from
the raw rows match the profiler's compute totals for every pass-stamped run in these two captures and runs 219/220.

| Mean GPU ms per frame in pass-stamped segments | No runner | Runner |
|---|---:|---:|
| `6aff9a78` alone | 0.809 (28 dispatches) | 1.557 (64 dispatches) |
| `260eda6e`, `6aff9a78` and `af6fd298` together | 0.561 | 0.292 |
| `17052baf` alone | 2.000 (11 dispatches) | 2.138 (12 dispatches) |
| `2d8458d5` alone, all 26 dispatches | 0.086 | 0.085 |
| All segments containing `8e625f40`, including other shaders in those segments | 0.147 | 0.142 |
| Whole pass-stamped GPU frame, median / p95 | 16.47 / 16.85 | 18.09 / 18.20 |

The runner adds 0.75 ms/frame in segments running `6aff9a78` alone. Two sequences seen only with the runner
account for 0.615 ms/frame. Each occurs twice per frame. In dispatch order their X workgroup counts are
`1,1,3,7,11,17,20,20,15,7,6` (0.348 ms/frame) and `1,2,31,321` (0.267 ms/frame). The common sequences
`1,80,199`, `1,14,233` and `224,44,1` have similar cost in both captures. These sequences identify the work
to select in a pitch trace. Individually stamping every dispatch put `2d8458d5` and `8e625f40` near 1 ms/frame each and overstated
the time available from optimizing them. The largest individual shader cost in both pitches remains `17052baf`.

Section 10 now derives one vblank from the present timestamps and vblank counter. On the 13:06 wide shot it gives
a 16.7 ms budget and identifies the 28.0 ms command processor. Section 1 computes FPS over the included intervals.
Section 11 uses the capture-start/end markers for reads per second (the recorded frame span for older traces).
Run 216's five reads give 0.25/s. The wide-shot baseline with page retirement is 22,431 reads in 20.1 s. A player
F12 capture of that same camera on the installed 256-byte retirement build is still needed.

## 2026-12-05 – Third capture set: GPU-touched marks per 256 bytes, retired where the sequencer stops

Player captures with the page-level retirement (`work/scratch/user-caps/`): 13:06 wide shot, 13:07 pitch without a
runner, 13:08 pitch with a runner.

- **Wide shot:** still CP bound (29.8 fps, CP 28.0 ms busy, GPU 8.8 ms). Lockstep reads 5,361 -> 1,117 per second.
  The log shows 1,519 page marks retired. Of the stops left, 91 % hit pages no transition marked during the
  capture, so stale, but the pages failed the retire check: 70 % sit beside a 1 KB `BufferDirtyAdd` range whose bytes
  stay GPU-owned (nothing ever reads them back), and the check asked about the whole page.
- **Pitch scenes:** GPU 16.1-16.9 ms per frame without a runner (at the 16.7 ms budget), 17.6-18.2 ms with one. Now
  that frames are counted right, the GPU time is steady (no heavy frame). The runner doubles the dispatches of compute
  shader `cs:0x6aff9a78726acbd9` (34 -> 67 per frame, 1.3 -> 3.5 ms). Single-workgroup dispatches are slow:
  `cs:0x6aff9a78` 71 µs with 1 group, `cs:0xaf6fd298` 127 µs, `cs:0x2d8458d5` 38 µs; `cs:0x17052baf` 183 µs at
  18 groups. Next: what these shaders do and how the recompiler translates them.

**Fix (Kyty `gpuTouchedPages.h`):**
- Marks are per 256-byte granule. A page summary bit stays set while any granule of the page is marked.
- The sequencer's register reads use the granule query and read through the backing
  (`Memory::TryReadBackingDirect`), because the page may be read-protected for GPU-owned bytes elsewhere on it.
- Command buffers, which are parsed in place, keep the page query.
- The retire check asks only the exact byte predicates. The tracker's page bit is dropped: it is GPU-dirty exactly
  when the page holds GPU-dirty bytes.
- A lockstep read retires its own quiet, clean granules right after the resolver reads them (`RetireRead`).
- The background sweep halves refused runs down to 1 KB, and re-asks refused pages only every 8th pass.
- Retirements run inside a sequence window, so the queries never miss a racing mark.

Evidence:
- Unit tests, including GPU-owned bytes beside clean ones and a refused page that becomes clean.
- hybrid-run216, verify mode: 159 M untouched queries with 0 mismatches, 6.0 M sequencer verify checks, lockstep
  reads 5 per 20 s capture (274 with sticky page marks, 47 with granules alone). 46 granules retired, 26 of them on
  lockstep reads.
- Self-play runs 217-218: median 16.96 / 17.50 ms, p95 20.83 / 20.94. Runs 210-213 had median 17.42-18.38 and p95
  21.01-21.76. The wide shot needs the player's test.

## 2026-12-05 – Second capture set; stale GPU-touched marks retired; GPU op frames counted right

Four more player captures (`work/scratch/user-caps/`): 12:26 pitch with a runner, 12:29 close-up (2 s), 12:29:45
pitch without a runner at ~50 fps, 12:31 wide shot of the stadium.

- **Wide shot (28.5 fps, median 33.3 ms):** command processor (CP) bound, 28.6 ms busy per frame, GPU only 9.4 ms.
  5,361 sequencer lockstep reads per second; every one stops the sequencer until the CP catches up. 69 % hit a page
  whose mark lies elsewhere on the page, and the marks are ~28 s old: 1 KB `BufferDirtyAdd` ranges in memory the
  game later reuses for register pairs.
- **Both pitch scenes:** GPU bound. GPU busy 17.3 ms (runner) and 18.4 ms (no runner) per frame against 16.7 ms, so
  frames alternate 1 and 2 vblanks (44-45 fps). CP 11.6-13 ms. Compute outside render passes (`segment.compute`)
  ~7 ms per frame, draws ~5 ms. The close-up is GPU bound too (p90 24 ms).

**Fix 1, stale marks (Kyty `gpuTouchedPages.h`):** the GPU-touched bitmap was sticky forever. Now a mark also sets
a bit in a "recent" bitmap; two of them rotate every 30 flips. The GPU thread sweeps 512 pages per flip and clears
marks of pages that no GPU-side transition touched for a full rotation and that are clean now
(`Memory::IsGpuRangeRetirable`: clean for backing reads, not GPU-modified in the buffer cache). A mark racing the
sweep is restored. `KYTY_CP_SEQ_TOUCHED_RETIRE=0` keeps the old sticky behaviour. Unit test `TestTouchedRetire`
(quiet, dirty, active, split runs, concurrent marker). Correctness: `KYTY_CP_SEQ_VERIFY=1` shows no read divergences
or mismatches, `KYTY_CLEAN_UNTOUCHED=verify` 0 mismatches. Self-play: lockstep reads 274 -> 0 per capture, untouched
certificates 96.8 -> 98.9 %. Frame time in self-play (no stale reads there to remove), alternating runs 210-213:
off 18.07 / 17.85 ms median (p95 21.62 / 21.01), on 18.38 / 17.42 (p95 21.76 / 21.06): no cost. The wide shot
(where the reads were) needs the player's test.

**Fix 2, GPU op frames:** the "heavy frame every 4-5" in the pitch captures (30 ms GPU, then 12 ms) was the profiler
counting frames by completed presentations, which lag and put two guest frames under one index. Frames are now
the CP's flips (`CommandStream::g_cp_flips`, carried in each command buffer's `BeginPacket`). hybrid-run214
(self-play): every pass-stamped run reads a steady 10.3-11.0 ms per frame.

**Captures now alternate stamps:** odd GPU op runs stamp passes (times close to an unprofiled frame), even runs stamp
every draw and dispatch (+40 % total, but they rank shaders). The report's section 9 lists pipelines from the
op-stamped runs. In self-play the top compute shaders are `cs:0x6aff9a78726acbd9` (44 dispatches, 1.3 ms),
`cs:0x8e625f4056266a9c` (204, 1.05 ms) and `cs:0x85a341eab38cdf76` (132, 0.9 ms). Next: the same list from the
pitch scenes, where compute is 7 ms.

## 2026-12-05 – First F12 captures from the player: two kinds of slow scene

Five captures (copied to `work/scratch/user-caps/`), the user's scenes: pitching with a runner on base (11:42),
the same pitch without a runner (11:48), wide shot and close-up (11:43, 11:45, 11:47).

- **Pitch without a runner:** 57 fps (60 outside the profiled frames), no slow frames, GPU 15.1 ms, CP 10 ms.
- **Pitch with a runner (the HUD's runner picture):** GPU busy 15.1 -> 17.65 ms per frame, command buffers 32 -> 46.
  It runs in a 4-5 frame cycle: one light frame (12-13 ms), two or three at ~17 ms, one at 22 ms with twice the
  command buffers. Frames alternate 1 and 2 vblanks (46 fps). New render targets only with the runner:
  512x512 RGBA16F + D32 and a 512x1536 D16 shadow map, ~42 draws each.
- **11:45 (the worst, 37 fps, stalls to 100 ms):** for its first 10 s the CP thread needs ~33 ms per frame, then
  17 ms. The difference: ~4,800 sequencer lockstep reads per second (~160 per frame; 0 afterwards) and 46 MB/s of
  image downloads. Each lockstep read stops the CP sequencer until the command processor has executed everything
  before it, so the draw-prep window restarts empty (DrawPrepCommitWaitsBarrier 1 -> 14 per frame).
- 11:43 and 11:47: GPU over budget on slower frames (11:43: GPU 28 ms on the slow ones), CP near its budget.

The reads come from `ReadRegisterPairs` (register-indirect packets) when a page of the pairs is in the sticky
GPU-touched bitmap (`gpuTouchedPages.h`: 4 KiB pages, marked by GPU-side transitions, never cleared). New capture
file lockstep-reads.csv says what first marked each page. In the self-play scene (hybrid-run206, 51 reads/s):
74 % hit a page whose mark (a 1 KB `BufferDirtyAdd`, a shader-written buffer, 50+ s earlier) lies elsewhere on the
page (false sharing), 26 % read bytes that range covered itself (memory the game reuses). Next: the same file from
the 11:45 scene, then make the bitmap exact enough (finer than a page, cleared when the CPU owns the bytes again).

GPU op captures now cover 6 consecutive frames (`KYTY_CAPTURE_GPU_OPS_FRAMES`), so cycles of a few frames show,
with per-frame summary sections and "what the heaviest frame of a run adds" in the report.

## 2026-12-05 – F12 performance capture of the scene on screen (Kyty patch 0001, tools)

The user sees scenes that drop frames with a regular, spiky frame time. Instead of a new switch per
question and a new run per switch, F12 now records everything we have looked at so far for 20 s of the scene on
screen (Fastball's idea; spec in Kyty `src/common/perfCapture.h`, usage in AGENTS.md). Press F12, one beep, play on,
two beeps at the end; `py -3 -I tools/capture_report.py latest` writes `report.txt` next to the files:

- pace.csv / waits.csv (stage times per flip, as `KYTY_PACE_LOG`), GPU timestamps per submission;
- cp-frames.csv: command-thread categories (`CpGaps`) plus faults and page-protection calls per CP frame;
- counters.csv: every profiler event and wait per frame;
- cp-stacks.txt / cp-samples.csv: the command thread every 1 ms (in-process, the stack is copied first), appended
  every 2 s so a capture cut short keeps them;
- threads.txt / thread-samples.csv: the busy threads (5 % of a core or more) every 20 ms from outside
  (`run-hybrid/tools/thread_sampler.exe`), threads named via `SetThreadDescription`;
- gpuops/: GPU time per pass of one frame every 2 s (`KYTY_CAPTURE_GPU_OPS=1`, on in `hybrid-env.cmd`);
- info.txt: every KYTY_/APS5_/ASTROHYBRID_/FASTBALLX_ switch and the DLL's build time.

The report says how often slow frames come (spacing, runs, autocorrelation), which stage grows in them, which CP
categories, counters, functions and threads grow, the GPU per pass, and a verdict (CP, GPU or game over budget).

**Cost.** Unarmed (F12 never pressed) nothing changes: `KYTY_CAPTURE_KEY=1` only reads one atomic per hook
(hybrid-run185-193, armed 17.83 ms vs off 17.68 ms median, noise). While capturing, the first version cost +2.2 ms
per frame (19.90 vs 17.68 ms, same runs). Parts (194-197): the external sampler suspending ~100 threads every 4 ms
(rounds of 9 ms) was nearly all of it. Sampling only threads that used CPU: +1.25 ms (198-203: off 17.83 / 17.37 /
17.55, capturing 18.81 / 18.64 / 19.05). The default is now 5 % of a core and 20 ms, about 4x fewer suspensions
(not measured again: a steady ~1 ms does not hide the spikes the capture is for). `KYTY_CAPTURE_THREAD_SAMPLE_MS=0`
turns that sampler off.

**Trap found on the way:** the first in-process unwinder read a garbage frame pointer and faulted inside its own
`__try`. AnyPS5's vectored crash handler (priority 1) sees every fault first, prints a FATAL report, and parks every
later faulting thread in `Sleep(INFINITE)`: in-process code must not fault at all, even under `__try`. The CP
unwinder now checks the instruction pointer lies in a loaded image and the frame register inside the copied stack,
with 1 MB of zero slack after the copy (runs 185-204: no FATAL).

**First reading (hybrid-run204, self-play scene, capture overhead included):** 16.6 % slow frames, almost all
single, every 3-5 frames, no strong cycle. They are two-vblank frames: CP busy median 17.0 ms, p90 20.9 ms against
16.7 ms, GPU 10.2 ms. The command thread is the long pole, draw commit ~9.4 ms of it. The slow windows grow in
`DrawIndex` / `RequestMemoryBarrier` (CP samples 42 -> 46 % inclusive) and `ObtainBuffer` (7.9 % self). Names
come from the LTO + ICF PDB and can be folded, so read them as areas.

## 2026-12-04 – kyty_gpu.dll built like Kyty's releases: x86-64-v3, LTO and PGO

Our build had Kyty's slow build options (no `KYTY_MARCH`, no `KYTY_EMULATOR_IPO`, no profile). With the command
thread's cost spread over many functions (RebindBuffers, ObtainBuffer, binding preparation, no single hot spot),
whole-program optimization is the matching tool. `tools/build_kyty_variant.cmd` builds variants in their own
trees; the PGO profile comes from one instrumented menu + gameplay smoke run (the bridge writes the counters every
20 s, `KYTY_PGO_FILE`). Same scene, rotated normal / optimized / PGO, two runs each (hybrid-run177-182; the scene
now runs at the game's 60 fps pace, so the command thread's own work per frame is the measure; `CpGaps` wall minus
its idle/blocked/wait categories):

| | normal (177, 180) | x86-64-v3 + LTO (178, 181) | + PGO (179, 182) |
|---|---:|---:|---:|
| command-thread work per frame | 14.2 / 13.9 ms | 11.6 / 11.3 ms | 9.7 / 9.6 ms |
| draw commit per frame | 8.3 / 8.1 ms | 6.5 / 6.4 ms | 5.3 / 5.4 ms |
| frames per 10 s | 591 | 600 | 600 |
| frame p95 / p99 | 18.4-18.3 / 19.9-19.6 ms | 17.5-17.3 / 18.1-17.9 ms | 18.1-17.7 / 18.5 ms |

`tools/build_kyty.cmd` now builds that way (PGO when `work/pgo/kyty.profdata` exists; `tools/train_kyty_pgo.sh`
makes it). The profile counts Kyty's own code paths, no game data; it stays untracked. The shader cache key is
unchanged (compile options only).

## 2026-12-04 – Indirect multi-draws with CPU-written arguments go native (Kyty patch 0001)

After the VirtualQuery fix the user confirmed the stutter was much better, and the command thread was the frame's
long pole in gameplay (CP ~16.5-17.5 ms, GPU busy ~15.5 ms). Its profile (hybrid-run164, `KYTY_CP_SAMPLER`) put
11.7 % of all samples under `ExecDrawIndirectMulti`, all of it in per-record `ExecDrawIndex` calls: program lookup,
binding resolution and recording for every record, on the command thread (the sequencer only prepares draws ahead
that it publishes itself).

New counter (`KYTY_CP_OP_STATS=1`, "IndirectMulti 10s" every 10 s: packets, records and CP time per path; costs
nothing when off), hybrid-run165: in steady gameplay ~1,860 `DRAW_INDEX_INDIRECT_MULTI` packets per 10 s with
~145,000 records, half of them 2-4 records, half more than 64 (~155), in pairs. None used the draw-index SGPR and
none had GPU-written arguments: Kyty's native path (one prepared draw, one `vkCmdDrawIndexedIndirect`) was only
taken for GPU-owned records, so every packet went the CPU path. Its cost: 1.8 s of command-thread time per 10 s.

**Fix:** CPU-written records also take the native path. The command thread reads the count as the CPU path did
(a zero count draws nothing), and the renderer copies the records into the stream ring when it records the draw
(`DrawIndirectSource::cpu_snapshot`): no buffer-cache entry, no write protection, no argument barrier (that barrier
ended the rendering instance). `KYTY_NATIVE_INDIRECT=gpu` restores the old split. The same packets now cost the
command thread ~0.36 s per 10 s.

Same scene, alternating (smoke runs, `AFTER_MENU=90`, `spikes.py` over the last 60 s):

| | CPU path (167, 169) | native, cached args (168, 170, 171, 173) | native, stream snapshot (172, 174) |
|---|---:|---:|---:|
| median frame | 17.65 / 17.05 ms | 16.84-16.86 ms | 16.85 / 16.86 ms |
| p95 | 21.9 / 20.7 ms | 18.2-18.4 ms | 18.19 / 18.18 ms |
| p99 | 23.5 / 22.5 ms | 19.5-19.8 ms | 19.46 / 19.47 ms |
| frames over 22 ms | 4.6 % / 1.6 % | 0-1 | 0 / 6 |
| fps, last 60 s | 54.8 / 56.8 | 58.8-58.9 | 58.9 / 58.3 |

The scene now runs at the game's own ~60 fps pace (CP ~13.4 ms, GPU busy ~15.0 ms). Run 174's 4 frames over 50 ms
were the game submitting late, not Kyty. The image of these draws still needs the player's check.

## 2026-12-04 – The "slow page protection state" found: AnyPS5's VirtualQuery checks (AnyPS5 patch 0004)

The user reported heavy stutter in the frame-time graph after split waves. The game enters a gameplay scene by
itself from the main menu, so the smoke runs reproduce it (`work/scratch/label_ab.sh`, `AFTER_MENU=90`;
`work/scratch/spikes.py` splits each slow frame into game late / command thread / GPU tail). Two kinds:
- 50-180 ms hitches, ~20+ a minute: the game itself submitted late (up to 120 ms after the GPU went idle).
- 20-35 ms frames, 10-25 % of frames: command-thread frames; in the slow ones (`KYTY_CP_SLOW_FRAME_MS=25`)
  page protection was the largest excess (7.8 s over 949 frames, hybrid-run155).

Kyty's fault-cost log showed the old "slow level 2" state again (protect 225-430 us a call, faults 100-130 us), and
`KYTY_PROTECT_SLOW_US=2000` 2,222 single 4-8 KiB calls of 2-20 ms (median 7 ms) in 88 s. Ruled out this time:
thread priorities and spinning (all off, run156: unchanged), RAM and VRAM pressure (12.8 GB free, 5.9 of 8 GB VRAM,
run157), the standalone protect test (0.7 us median with the user at the PC). The slow calls are not busy:
`SlowProtect` now prints the thread's own cycles over the call against the TSC, and 977 slow calls were 0-1 %
on-CPU (run158): they wait for the process's address-space lock. The external sampler (run160) showed who holds it:
the game's `snd_stream_reader_thread` spent ~25 % of its time in `NtQueryVirtualMemory`, from AnyPS5's
`GuestWritable`/`GuestReadable` (libc `General.cpp`), the "is this guest pointer usable" check behind mutexes,
condition variables, file reads, event flags and more.

Why that is so expensive: VirtualQuery reports the whole run of pages with equal attributes after the address, and
Windows measures it by walking the page table under the address-space lock. `tools/vq_test.cpp`: in a committed and
touched 6 GiB view a query at its start takes 72 ms (private memory 44 ms), ~10 us per MiB of the run; the guest's
memory is multi-GiB views. Every page fault and VirtualProtect of the process queues behind each query, which is
also why the state built up over a run (3 -> 330 us a protect call within ~30 s of gameplay) and depended on the
scene, not on the PC.

**Fix (AnyPS5 patch 0004):** the Windows branch of `GuestReadable`, `GuestWritable`, `GuestCopyOut` and
`GuestCopyOutRows` asks `QueryWorkingSetEx` per page (16 pages in ~1.3 us, the page's exact protection) and only a
page that is not resident still goes to VirtualQuery. Same answers as before for every page. Same scene, before
(run155) / after (run162):

| | before | after |
|---|---:|---:|
| protect call (tightening) | 225-430 us | 9-13 us |
| protect calls over 2 ms | 2,222 | 8 |
| frames over 50 ms | ~60 | 4 |
| game-late time over the median, summed | 2,850 ms | 41 ms |
| CP slow-frame excess from protection | 7,833 ms | 56 ms |
| gameplay window fps / p95 frame (100-120 s) | 47.3 / 33.6-49.9 ms | 54.1 / 33.4 ms |

Re-sampled (run163): the sound thread no longer appears in memory calls; ~1 % of `NtQueryVirtualMemory` is left
across threads, and `NtReadVirtualMemory` from libwinpthread in `NCA::PumpThread` (4.7 % of that thread).

What is left in the slow frames is content: draw commits (`commit` 4.0 s, `disp.rebind` 1.1 s, `drawop` 0.9 s of
excess over 1,177 frames), the command thread's per-draw cost (A1/A2 in docs/big-gains-plan.md).

Also found on the way: the frame is a strict chain. The game submits frame N+1 0.09 ms after frame N's GPU work
completes (`work/scratch/frame_chain.py`, every frame, menu and match), so a frame costs command thread + GPU tail
(~15.5 + ~2 ms in the match). `KYTY_LABEL_MODE=record` alone does not change it (run154): the game waits for the
end-of-pipe interrupt, which Kyty raises at completion in every mode. Raising it when the command thread records it
would overlap the tail with the next frame; parked, not built.

## 2026-12-04 – Split waves on by default: match 36 -> 53 fps

The user played the same match scene once with `KYTY_WAVE64_WARPS=1` (hybrid-run152) and once with it off
(run153), launched by `work/scratch/match_ab.sh` (`GAMEPLAY_FOR=70`, pace log, GPU timing, op captures every
10 s). Last 60 s:

| | off (153) | on (152) |
|---|---:|---:|
| fps | 36.2 | 53.0 |
| game frame median / p95 | 24.4 / 43.8 ms | 17.4 / 24.8 ms |
| frames over 33.4 ms | 14.0 % | 1.2 % |
| GPU busy median / p95 | 21.7 / 32.2 ms | 15.3 / 23.9 ms |
| `cs:0x17052baf` a dispatch, median / p95 | 0.489 / 0.890 ms | 0.175 / 0.208 ms |

So the heavy shader was what kept the steady match on the GPU, as its latency-bound shape suggested: one wave
per workgroup, two guest lanes per host thread. `KYTY_WAVE64_WARPS=1` is now set in `tools/hybrid-env.cmd`.
The player checked the image with it on: it looked normal. One pair of runs only: repeat when the next change
is measured.

## 2026-12-04 – Stream copies measured: page-granular copies would save only ~1-2 ms

`KYTY_STREAM_COPY_PROBE=1` now also counts with the deferred copy (`KYTY_STREAM_COPY_DEFER`, on) and prints the
distinct pages per ~33 ms and the page copies a page-granular stream would make. Smoke scene (hybrid-run149/150,
~38 fps): ~2.9 million small stream copies per 10 s (~7,500 a frame, ~6 MB), from only ~840 distinct pages a
frame; 17 % of them repeat the same range within 8 ms (half the bytes). One copy per page per sync epoch (the
memo's present rule) would make 1.40 million copies (48 %) but move ~2.5x the bytes; per guest submission 0.70
million (24 %), about today's bytes, with the looser `KYTY_BDA_SYNC_PER_SUBMISSION` rule. The stream part of the
miss path is only ~4 % of busy CP samples (run141: deferral 14 %, relaxed dirty query 10 %, `IsShared` 8.5 %,
ring map 4 % of `ObtainBufferNow`), so the gain would be ~1-2 ms a frame: not built. Re-protecting those 840
pages a frame instead (any protection-based mirror) would cost ~17 ms of faults a frame at 20 us each.

## 2026-12-04 – Where a draw's 10 us go now (commit steps, smoke scene)

Diagnostics build (`work/scratch/build_kyty_diag.cmd`, swapped in for one run by `work/scratch/diag_steps.sh`,
release DLL put back after), `KYTY_CP_COMMIT_STATS=steps`, hybrid-run148, ~1,170 draws a frame. By draw-run
class: continuation 348/f at 5.2 us, new pipeline 401/f at 16.2 us, structure change 266/f at 13.1 us, new
instance 131/f at 20.4 us (the counters add ~10-30 ns a step). Summed over a frame the largest steps are buffer
bindings (`rbbindings`) ~2.5 ms, stage preparation (textures, samplers) ~1.7, image views ~1.0, run candidate
~0.8, vertex buffers ~0.75 ms; every other step is under 0.5 ms. No single step is worth a rework of its own.
The Vulkan recorder thread (`KYTY_CP_RECORDER=1`) and six draw-prep workers are already on.

Dispatches (`KYTY_DISPATCH_PROGRAM_STATS`, run141): cost grows with the program's buffer count, ~0.4-0.6 us a
buffer binding (`85a341ea` 15 buffers 7.2 us, `e21b1ab3` 18 buffers 10.3 us, `6aff9a78` 16 buffers + 4 images
11.9 us, `8e625f40` 6 buffers 4.3 us). So per-binding resolution is the common factor of both draws and
dispatches: the A1 mirror (docs/big-gains-plan.md) is the lever, not another step-level shortcut.

## 2026-12-04 – Split waves (KYTY_WAVE64_WARPS=1) for the heavy shader: safe, to be measured in a match

`cs:0x17052baf` is latency-bound: 18 one-wave workgroups, each run by 32 host threads that do two guest lanes
apiece, so every instruction is done twice in series. `KYTY_WAVE64_WARPS=1` (EmK530's, already in Kyty, off by
default, global) runs a one-wave wave64 workgroup as 64 host threads, one lane each; cross-lane operations swap
halves through workgroup memory. Offline (same dispatch key as above): function instructions 172,742 -> 92,387,
module 966,364 -> 511,112 words, valid; 31 of 131 branches stay half-local, 107 blocks synchronize the halves.

The shader does not run in the smoke scene (none of 24 GPU op captures of hybrid-run143/144 has it), so its own
time can only be measured in the user's match. What was checked here:
- Menu A/B alternating (hybrid-run143/145 on, 144/146 off, last 50 s): GPU busy median 10.75 / 11.03 against
  10.94 / 10.96 ms, frame median 33.1 ms all four (capped): neutral for the ~20 other programs it converts
  (`KYTY_WAVE64_WARPS_LOG=1` lists them, e.g. `b90542dc`, `f7c13e41`, `f5783d3c`, `8e625f40`).
- Full test program with `KYTY_WAVE64_WARPS=1 KYTY_TEST_SKIP_SPIRV_TEXT=1`: the same 87 passes and the same
  old `TextureMinLodAfterSamplerClamp` failure as without; `--wave-reductions-only`, `--movrel-only`,
  `--dpp-only`, `--thread-dimensions-only` pass. `--wave32-clusters-only` stops at `LdsWaitcntBarrierScope`,
  a SPIR-V shape check (no execution barrier for an LDS wait) that split waves break on purpose: the wave spans
  two host subgroups, so the exchange needs one.

To measure in the match: start `play-hybrid.cmd` (or `profile-hybrid.cmd b`) from a prompt with
`set KYTY_WAVE64_WARPS=1` and once without, same scene; the first start with it recompiles every shader.

## 2026-12-04 – Ring buffers and hot pages: a dead end

The match's write faults come from per-frame rings the game rewrites every 2-4 frames (fault map, hybrid-run136:
the `0x1085…` blocks fault in exactly 99 of 398 frames, `0x1386…/0x1387…` every 2nd, `0x213…` about every 2.6th),
each costing a fault, an unprotect and a re-protect. Kyty's hot pages (never protected, compared against a shadow
at every upload) only take a page that faults in 3 consecutive frames, so none of these qualify. Making every
faulting page hot (`KYTY_HOT_PAGE_FRAMES=1`, no fault-ahead, `KYTY_HOT_PAGE_QUIET_FRAMES=1000`,
`KYTY_HOT_PAGE_CHECK_LIMIT=0`; hybrid-run140 against run136) took faults from 21 to 4 a frame and protection
calls from 35 to 12, but 39.7 -> 29 fps: hot pages are compared at every binding that covers them, 30,000 page
visits a frame, 99.8 % unchanged (the game rewrites the same bytes). With the default quiet demotion (run139)
the pages fall back to tracking within 16 frames for that reason and fault again (135 faults a frame).
Protection is not worth more work for now: in the user's own heavy match (profile-b, slow state) the fault map
puts all of it at ~2 ms a frame (CP 0.5, upload worker 0.7, faults 0.8 on game threads).

New diagnostic: a "Kyty hot pages" line with `KYTY_FAULT_COST_LOG` (pages promoted, refused, and why they left
hot tracking: swept, quiet, settled, GPU upload, unaware read, written, untracked; upload visits and unchanged).

## 2026-12-04 – Morph dispatches batched into one (A3), and the slow page-protection state

**Dispatch batching (Kyty patch 0001, `KYTY_DISPATCH_BATCH=1` with `KYTY_DISPATCH_BATCH_SHADER=e2dac2006a9b042f`,
on in `hybrid-env.cmd`).** The morph shader reads A (per-mesh constants, a CPU ring), BITS (~3 MiB packed
deltas), TBL (per-mesh table), C (a 16-byte constant stepping by 0x10) and F (flags), and only does atomic adds
into OUT (per character). Its dispatches are therefore order-independent. Back-to-back dispatches with the same
BITS and OUT are collected (A, TBL, C and F as per-job windows into resolved buffers; ~33 per batch) and recorded
as one dispatch of our own kernel `gpu_morph_batch.comp`, which finds its job by binary search over the
workgroup prefix and decodes exactly as the guest shader does (bit-field reads across dword boundaries, the 5th
channel when `F[0] & 1`). Any other op, a starved resolver, a stream end or a different shader flushes the batch
first. `dispatchBatch.cpp` checks the program's resource layout once (6 buffers, one written atomic, A/BITS/TBL at
user SGPRs 0/4/8) and every V# per dispatch; anything else takes the normal path.

Evidence:
- Verify mode (`KYTY_DISPATCH_BATCH=2`, hybrid-run115): the guest shader writes OUT, our kernel writes a copy, a
  deferred compare: 41,477 batches (~1.4 million dispatches), 0 mismatches.
- Match A/B, alternating (hybrid-run117/119 off, 118/120 on, last 50 s): e2dac2 3.06/3.20 -> 0.40/0.38 us of
  command thread per dispatch; all dispatches 4.43/4.37 -> 3.62/3.57 us; the dispatch gap categories
  (`disp.rebind+emit+bind+other`) 7.9/9.8 -> 6.6/6.3 ms a frame. The frame period of that scene is capped
  (33 ms), so it does not move there; the gain is for the heavy scenes, where this shader runs 3,000-7,000
  times a frame.

**The second decoder, `cs:0xfc2b8b59a055c172`**, is the same program without the flag buffer: five buffers,
the table at s[12:13] holds OUT and C at +0 and +16, and the 5th channel is always decoded. The batcher now
takes a list of shaders (`KYTY_DISPATCH_BATCH_SHADER=e2dac2006a9b042f,fc2b8b59a055c172`), tells the two
layouts apart by their buffer count and passes `flag_always` to the kernel. Verify (hybrid-run126): 45,921
batches of both, 0 mismatches. Match A/B (hybrid-run127/129 morph only, 128/130 both): fc2b8b 3.0 -> 0.33 us
of command thread a dispatch, dispatch gaps 6.9 -> 6.1 ms a frame, command thread start-to-flip median
23.2 -> 21.8 ms.

**GPU side (the user's wide shot, profile-g, op profiler):** compute is 20-59 ms of the 33-70 ms op total of
heavy frames, and the morph shader alone 25.7 ms a frame (4,948 dispatches). The op profiler stamps every
op, which removes the overlap of these tiny dispatches, so the real share is smaller (the light-scene A/B
moved GPU busy by only -0.2-0.4 ms), but batching removes it at the root either way.

**Slow page protection is a state of the PC, not of a shader.** `cs:0xe2b0a639` cost ~2-2.9 ms a dispatch in
hybrid-run107-110 and 28 us in run113-120, with batching on or off. In runs 100-112, and in both of the user's
heavy captures (profile-b, profile-g), Kyty's write tracking goes to "slow level 2": the ~15-37 tightening
protection calls a frame take 200-450 us each instead of 3-15 us, and write faults 100-200 us instead of 20 us.
Kyty's 1 ms startup benchmark is fast in all of them, the hypervisor is absent, so the slowness appears only
under the running game. In profile-g that is ~8 ms a frame of protection calls on the command thread plus
3-6 ms a frame of faults on game threads; the dispatches that write the CPU ring (`747e32` 767 us,
`e2b0a6` 2.3 ms, `f5783d` 288 us each) add ~6 ms a frame more there. What was ruled out, on this PC with the
user away (every run in the fast state):
- Kyty's address-space lock: `KYTY_PROTECT_SLOW_US=100` (hybrid-run121) puts 210 ms in the host call and 15
  ms in the lock wait; `KYTY_PROTECT_SHARED_LOCK=1` (run122) changes nothing.
- Memory pressure: 13 GiB taken by `tools/mem_pressure.cpp` (2.3 GiB free, run123): protect 11 -> 19 us, faults
  22 -> 56 us. Real but far from 300 us.
- Another process reading the game's working set: `tools/ws_query.cpp` (QueryWorkingSet of 2.38 million
  pages, 200 ms each, every second) and Task Manager (run124): no change.
- Kyty's slow-PC simulation (`KYTY_SIM_PROTECT_US=300`, run125) is far harsher than the real state (7 fps,
  135 no-access calls a frame), so it cannot stand in for it.
The slow runs (100-112, 14:00-16:21 UTC, and the user's own captures) all happened while the user was at the
PC; every run after they left (16:51 UTC on) was fast. Something the user's session does (an app, an overlay,
display or power state) makes every VirtualProtect ~30x slower. To find it: play with
`KYTY_FAULT_COST_LOG=10` and watch the `Kyty fault cost: last 10 s` lines while closing apps one by one.
Independently of the cause, could the hot ring buffers simply stop being protected? Not by sharing them:
`KYTY_SHARED_BUFFERS_MAX_KB` now takes up to 65536, and in the match the only big candidate is the 61 MiB
buffer at 0x13d45bc000. Shared (hybrid-run132 against run131 at 256 KiB, last 50 s): GPU busy median 10.9 ->
41.7 ms a frame, 38.2 -> 20.8 fps, faults per frame unchanged (18-20), because the GPU then reads it across
PCIe. The default stays 256 KiB; the 3-17 MiB rings of the user's heavy match need another home (device-local
memory with announced writes), not host memory.

## 2026-12-04 – Dispatch continuation: the morph shader's flood, first cut (-19 % per dispatch)

What a run of `cs:0xe2dac2006a9b042f` dispatches looks like (`KYTY_DISPATCH_TRACE`, menu run101): 98.6 % follow
the previous one with nothing in between (no barrier), and in 84 % only buffer 0 changes, a 16-byte constant
whose address steps by 0x10 through a ring the game writes. The other bindings (constants, ~16 KiB target data,
a 3 MiB static block, the written output) are the same. Kyty still resolved all six every time: about 3.6 us of
command thread per dispatch, 57 % of it in `RebindBuffers` (`ObtainBuffer` 67 % of that).

Fix (Kyty patch 0001, `KYTY_DISPATCH_RUN`, on in `hybrid-env.cmd`): a direct dispatch of the same program and
pipeline right after another one, in the same command buffer and tick with the overlap chain still open, takes the
earlier one's resolved bindings (range, buffer, descriptor, offset) for every binding whose V# is unchanged and
whose range's tracker signature has not moved. A written binding with a bounded write-range proof also needs the
same user data, SRT and workgroups. Kyty's sync epoch advanced at every dispatch packet, which made two dispatches
never comparable, so `SyncEpoch` now also counts advances excluding direct dispatches
(`CurrentExceptDispatches`). A dispatch packet neither waits on memory nor writes it from the command processor,
so it orders no CPU write.

Evidence:
- Verify mode (`KYTY_DISPATCH_RUN=2`, hybrid-run112): 4.0 million taken bindings compared with a normal
  resolution, 0 mismatches. 2.9 million of them are the previous dispatch's stream copy of a small CPU-written
  range made in the same tick (allowed: the ring keeps it, and unfaulted writes race both dispatches).
- Menu A/B, alternating (hybrid-run107/109 off, 108/110 on, last 60 s): e2dac2 3.63/3.57 -> 2.90/2.97 us a
  dispatch, `fc2b8b` 3.3 -> 2.9 us, `disp.rebind` 2.64/2.57 -> 2.32/2.34 ms a frame. The menu frame period is
  unchanged (vsync-bound, median 16.9 ms).
- In the match capture that shader runs 3,000+ times a heavy frame, so this is about 1.5-3 ms of command thread
  per heavy frame.

Why only 19 %: 59 % of eligible dispatches continue, taking 3.4 bindings and resolving 2.9. What is still resolved
is real per-dispatch work: the moving constant (a new stream copy), and written outputs whose write-range proof
depends on per-dispatch user data (each dispatch writes another slice: 1.6 million "other user data" in
run112). The next step for this shader is merging a run into one dispatch (a per-workgroup table of the moving
constant and slice), which would also cut GPU time.

## 2026-12-04 – What actually makes heavy scenes slow (the match capture, ranked)

Source: the user's match `work/scratch/profile-b-20261204-081724-408` (391 s, mode b: CP sampler on, so command-thread
times are a little high). New tools: `tools/heavy_frames.py <run> [window-s]` (per-window fps and the phase split
of each frame: game submit interval, command-thread translation, GPU tail, GPU busy; and which phase was longest
in frames over 40 ms) and `tools/cpslow_sum.py <stdout.log>` (what the `CpSlow` frames spent their extra time on).
The worst 10 s windows of this capture are 22-26 fps (p95 frames 83 ms); the heaviest section is ~210-330 s.

**How a frame is built.** The game's submit interval follows the command thread: in steady sections the frame is
command-thread translation + GPU tail (e.g. 80-250 s: game 22 ms = CP 15.5 + tail 6.3, GPU busy 19), in the heavy
section the command thread alone (250-270 s: game 31-36 ms, CP 30-34, tail 0.3-0.9). Game code runs alongside.

1. **Heavy scenes are command-thread bound, and the growth is dispatches.** Per command-thread frame (`CpGaps`),
   light against heavy section: draws ~1,300 both; compute dispatches ~2,000 -> 3,700-10,700; dispatch work
   (`disp.*`) 4.5 -> 8-21 ms; draw commit 8 -> 12-17 ms (5.9 -> 9.6-10.3 us a draw, probably because dispatches
   between draws break the cheap continuation runs; to confirm with `KYTY_CP_COMMIT_STATS=steps` in a heavy scene).
   `DispatchPrograms`: `cs:0xe2dac2006a9b042f` goes from ~15,000 to 35,000-76,000 dispatches a second (6-7
   workgroups each, 6 buffers, a full rebind every time: "0 % same resources"), 1.0-2.3 s of command thread per
   10 s; `cs:0x8e625f40…` ~8,000/s at 3.8 us; `cs:0x747e3213…` ~100/s at 250-420 us; `cs:0xe2b0a639…` ~40/s at
   500-850 us.
2. **The GPU is over budget too** (busy 19-21 ms a frame in steady play). GPU op captures (flips 3065-6286; none in
   the heavy section): compute is 55-63 % of GPU time. `cs:0x17052baf522a6f1b` alone is 5.9 ms a frame (12
   dispatches x 0.49 ms, 18 workgroups each: latency of one wave, not throughput; its SPIR-V is ~966,000 words from
   5,824 guest words), then `cs:0xe2dac2…` 1.5-2.7 ms, `cs:0x6aff9a78…` 1.4-2.3 ms.
3. **Spikes are mostly the game being late.** Of 775 frames over 40 ms, the game interval was the longest phase in
   506 (median 53 ms), the command thread in 253. `CpSlow` extra time: idle (waiting for the game) is the largest
   part in 293 slow frames, commit in 203, rebind 139, protection 92. Game threads wait 3-4 ms per fault on
   GPU-written pages (`0x2496e0000`, `0x2494d0000`, `0x2496d0000`: the half-float blocks of the 2026-12-03 entry).

**Order of attack:** (1) per-dispatch and per-draw command-thread cost in heavy scenes (e2dac2's flood: batch or
fast-path same-program dispatch runs; why draw commit doubles there), (2) `cs:0x17052baf` on the GPU (indexed VGPRs
as a real array instead of switch chains), (3) the fault waits behind the spikes. The page-protection misses of
the entry below are the micro-cost tier.

## 2026-12-04 – Written bindings: the cost is ~2,700 new-address misses a second, not the shortcut

**Miss reasons** (new, in the always-printed `CommitEpochFast` summary: a second line `CommitEpochFast misses:`
with why a lookup missed and why a record was not kept). At the menu (`hybrid-run92`), 105,000 of 270,000
written bindings per 10 s missed the written-epoch shortcut: 71,000 because *any* range had left the
GPU-modified set anywhere (the global `m_gpu_range_removals` count, bumped by every readback), 28,000 another key
in the slot, 4,000 an empty slot.

**Change (kept): removals counted per 2 MiB granule** (`BufferCache::NoteGpuRangeRemoval` /
`GpuRemovalStamp`, bufferCache.h). A record is now invalidated only by a removal that may overlap its binding
(4,096 hashed granule counters; an alias or a binding over 128 MiB falls back to a miss or the global count).
`KYTY_WRITTEN_REMOVAL_STAMP=global` restores the old rule for before/after runs. Verify mode
(`ASTROHYBRID_COMMIT_EPOCH_FASTPATH=verify`, `hybrid-run93`): 757,000 accepted bindings checked against the full
path, 0 mismatches. Removal misses 71,000 -> ~700 per 10 s, shortcut hit rate 63 % -> 88 %.

**But no measurable gain.** Menu A/B alternating old/new (`hybrid-run94`-`97`): command-thread busy 20.6 / 19.7
against 19.8 / 19.6 ms a frame (noise). A 4x larger slot table changed other-key misses only 28,000 -> 25,000
(reverted: they are new addresses, not collisions). The diagnostics build
(`KYTY_BUFFER_LOOKUP_STATS=1`, outcome now split into `written` / `written-hit` / `written-texel`,
`hybrid-run100`) shows why:

| Written binding | Per second | Each | ms/s |
|---|---:|---:|---:|
| shortcut hit (`written-hit`) | 23,500 | 340 ns | 8 |
| formatted, no shortcut (`written-texel`) | 20,000 | 500 ns | 10 |
| full path (`written`) | 2,700 | 33-49 us | 89-138 |

The misses that removals caused were cheap (their ranges were already GPU-owned). The whole cost is ~2,700 a
second written bindings at addresses not seen before, each making pages GPU-owned through page-protection calls:
this is the ~3 ms `protect` bucket of each ~24.5 ms command-thread frame in `CpGaps` (3-5 calls a frame, ~1 ms
each: the slow single-page `VirtualProtect` of the entries below). **Next:** log those misses' addresses and sizes
(and `KYTY_PROTECT_SLOW_US`) to find which game buffers they are, then avoid or batch their protection.

Menu `CpGaps` per command-thread frame (~24.5 ms, `hybrid-run97`): commit 7.5, idle 5.1, protect 3.0-3.3,
draw ops 2.7, rebind 2.5-2.7 ms. Note the menu frame period is ~17 ms either way, so menu frame times cannot
show command-thread savings below a few ms; use `CpGaps` busy time or the diagnostics build's per-binding cost.

## 2026-12-04 – Match after the shader fixes: 38.7 fps; the command thread is now the limit

**Match** (`work/scratch/profile-b-20261204-081724-408`, user's play, both MOVREL switches on, last 60 s):
38.7 fps against 28.9 in `hybrid-run74-profile` (same mode b); game frame median / p95 25.2 / 37.7 ms against
29.6 / 61.1; frames over 33.4 ms 9.7 % against 36.3 %; GPU busy median / p95 16.2 / 26.9 ms against 19.3 / 44.7.
The heavy shader is **not** faster per dispatch (median 0.489 ms against 0.444, 72 samples), it ran 12 times a
frame instead of 24 (probably fewer simulation steps per frame at the higher frame rate), so the per-dispatch
claim of the select counts does not hold on NVIDIA: its compiler handled the select chains. An A/B with
`KYTY_MOVREL_READ_CASES=0` and `KYTY_MOVREL_WRITE_SWITCH=0` in the same scene would settle whether the switches
cost the 10 %. Frame split (`pace.csv`, `work/scratch/pace_phases.py`): command thread from frame start to flip
21.2 ms median (4.8 ms of it idle waiting for the game), GPU tail after it 1.2 ms. The command thread sets the
frame rate now.

**Where the command thread goes** (CP samples of the last minute): draws 36 %, dispatches 26 %, idle 19 %.
`RebindBuffers` 22 % (~5.7 ms a frame), of which `ObtainBuffer` 68 %. `DispatchPrograms`: about 1,700 dispatches
a frame, `cs:0xe2dac2006a9b042f` alone ~950 a frame at 3.2 us each (~3 ms): small dispatches in runs of 90-160
with no barrier between them, 6 buffers, decoding packed deltas and `BUFFER_ATOMIC_ADD`ing them into one output
(looks like morph targets: one dispatch per target and weight). Its GPU time is 1.7-2.7 ms a frame. Also
`cs:0x747e321321f41ae8` at ~300 us of command thread per dispatch and `cs:0xe2b0a639ae0b6a49` at ~430 us (2-3 a
frame each): unexplained.

**The menu has the same load** (`hybrid-run86`-`90`, smoke runs): ~1,350 draws and ~1,700 dispatches a frame,
26 ms command-thread frames, with `cs:0xe2dac2…` running. So binding work can be measured at the menu without a
player. `KYTY_BINDING_MEMO_STATS=1`: ~16,000 read bindings a frame, hits 56 % (stream 22, cached 34); misses
other-key 23 %, epoch 9, signature 6, guard 6; 40 % of the slow path ends in a stream copy.

**Tried, reverted: a 4-way set-associative read-binding memo** (64 Ki entries instead of 32 Ki direct-mapped).
Other-key misses fell 23 -> 15 %, but those lookups then missed on signature or guard (their ranges had changed
anyway: new CPU-written data each frame). Command-thread busy 20.2 / 20.7 ms (4-way, runs 87/89) against 19.8 /
19.75 (direct, runs 88/90). No gain; the memo's collisions are not the cost.

**Cost of each buffer binding** (`hybrid-run91`, menu, a diagnostics build made with `KYTY_CP_DIAGNOSTICS=ON`
in its own tree by `work/scratch/build_kyty_diag.cmd`, DLL `work/kyty-gpu-diag/`, then the release DLL put back;
`KYTY_BUFFER_LOOKUP_STATS=keys`). Bindings take 286 ms of every second of the command thread (~29 %):

| Outcome | Per second | Each | ms/s |
|---|---:|---:|---:|
| read miss, stream copy (small CPU-written range) | 229,000 | 535 ns | 122.6 |
| written binding | 45,000 | 2,426 ns | 109.6 |
| stream hit (copied earlier in this tick) | 124,000 | 131 ns | 16.3 |
| texel | 39,000 | 312 ns | 12.2 |
| cached hit / cross-epoch hit | 74,000 / 32,000 | 139 / 227 ns | 10.3 / 7.2 |

Other parts: `FindBuffers` 33 ms/s, shader tables 23, written-range proofs 12. Distinct read ranges a frame: 6,900
of 17,200 lookups, only 24 % seen in the previous frame: most bindings are new addresses every frame (the game's
CPU-written constant rings), so no memo can catch them; a stream copy costs ~535 ns of mostly cache misses (memo
slot, tracker signature, dirty snapshot, ring) for a few bytes of data. Written bindings: 63 % take the
written-epoch shortcut (`CommitEpochFast`), the rest re-synchronize and re-protect pages (~6 us each).
`CommitStats`: a draw that starts a run costs 13.9 us, a continuation 6.0 us; buffers are the largest part of both
(3.7 / 2.5 us). `cs:0x17052baf522a6f1b` also runs at the menu (~11 a frame), so its switches can be A/B'd there
with `KYTY_GPU_OP_PROFILE`.

**Slow `VirtualProtect` probe** (`tools/protect_section_test.cpp`): 4 GiB of private memory, a pagefile-backed
section view, or a section with a second alias view (AnyPS5/Kyty's layout), 0-10 threads touching other pages and
reading the protected ones: median 0.5-0.9 us a call, at most a few calls over 1 ms in 10 million. The game's
1-5 ms calls on single 4 KiB pages (`SlowProtect`, lock wait 0) are not reproduced by mapping type or thread load.

## 2026-12-04 – Indexed VGPR reads too (KYTY_MOVREL_READ_CASES)

With the writes fixed, the reads were the rest of `cs:0x17052baf522a6f1b`: 162 `V_MOVRELS_B32`, each an
`OpSwitch` on `M0 >> 4` into a chain of up to 16 compare + select. `KYTY_MOVREL_READ_CASES` (default on, `=0` off;
`spirvEmitterProgram.cpp` `EmitIndexedSelect`) makes each bucket of two or more values a second `OpSwitch` on
`M0 & 15` whose cases only branch, and a merge phi picks the register: two uniform branches a read. Exact.

Offline (`work/scratch/shader-17052baf/readcases-{0,1}.spvasm`, same dispatch key): `OpSelect` 44,142 -> 4,182,
integer compares 43,763 -> 4,127, module 1,039,372 -> 966,364 words, spirv-val valid. Together with the write switch
the shader went from 49,278 selects to 4,182. `--movrel-only` passes on and off, including the GPU readbacks of
out-of-range indices with known-zeros folding under the switch (`CodegenMoveRelValueSet` now pins read cases off,
since it counts selects). The full test program stops at `TextureMinLodAfterSamplerClamp` after 104 passing tests
with both switches on and with both off: an older failure, unrelated.

Only four programs get read cases at all (`KYTY_MOVREL_READ_CASES_LOG=1` prints them): `b90542dcd1436f20`,
`f7c13e41bbf5bd08`, `a0fbcda2387f356d` and the target. `KYTY_MOVREL_READ_CASES_SKIP=<hash>,...` leaves listed
programs on select chains. Both diagnostics cost nothing unset.

**Unexplained driver crash, watch for it.** The first two cold starts with this build (`hybrid-run80`, `-81`) died
5 s in, during shader precompile, inside NVIDIA's driver (`nvoglv64.dll+0x12d1b9`, read of 0x10, same address both
times). The next four cold starts (`hybrid-run82` to `-85`, 517 of 517 shaders compiled, menu reached) were clean,
with identical SPIR-V. If it comes back, set `KYTY_MOVREL_READ_CASES=0`, and bisect with the skip list above.

The other hot compute shaders of run 74 (`e2dac2…`, `8e625f…`, `6aff9a…`, `af6fd2…`, `9a088b…`, `2d8458…`) translate
at about 10x their guest size with no indexed registers (`work/scratch/hot/`): nothing pathological like this one.
Match timings of both switches are pending (handoff-movreld-switch.md has the commands).

**Next target, the command thread** (evidence only, nothing changed): `hybrid-run74-profile` CP samples
(`tools/cp_profile.py work/scratch/dll-shared-buffers-fix/kyty_gpu.dll .../cp/cp-sample-cp-0[4-8]*.txt`): draws 39 %
and dispatches 31 % of the thread, `RenderExecutor::RebindBuffers` 24 % inclusive, of which
`BufferCache::ObtainBuffer` 19 % (read-binding memo 29 % of it, `SynchronizeBuffer` 22 %, `TryDeferStreamCopy` 10 %,
written-epoch and dirty snapshots, `IsShared`). Gameplay runs about 1,000 compute dispatches a frame at 3-15 us
of command thread each (`DispatchPrograms`: `e2dac2…` 3.4 us, `8e625f…` 4.0 us, `6aff9a…` 10.3 us), about 5 ms a
frame, and every program reports 0 % same resources between consecutive dispatches, so a "same as last dispatch"
shortcut would not apply. The cost is per buffer binding: the structural fix is a cheaper binding path (resolve
a binding once per buffer and frame, not per dispatch), checked in gameplay.

## 2026-12-03 – Indexed VGPR writes in the heavy compute shader

Kyty now emits a two-level switch for groups of at least 16 indexed writes with the same
index, execution mask and value. A lane with EXEC clear takes the default path and retains its
registers. `KYTY_MOVREL_WRITE_SWITCH=0` restores the previous code generation for comparison.

For `cs:0x17052baf522a6f1b`, offline compilation of the 1080p dispatch key reduced
`OpSelect` from 49,278 to 44,142 and `OpLogicalAnd` from 5,750 to 572. The extra control
flow increased the module from 781,292 to 1,039,372 words. Both variants passed SPIR-V
validation. A wave64 readback on the GPU matched the reference for all 33 destination
registers and all 64 lanes with the switch on and off.

Smoke run `hybrid-run79` reached the main menu at 44 s and then logged
`ATT_SCREEN: Gameplay_ready`. The target shader from its cache also has 5,136 fewer
selects than the previous runtime version.

The previous build took 0.444 ms median and 0.490 ms p95 per dispatch across 84 samples
in `hybrid-run74-profile/gpuops/`. At 24 dispatches per frame, those captures spent
10.64–10.81 ms on this shader. The new build's match timings are pending.
See [the handoff](handoff-movreld-switch.md) for the corpus results and profile commands.

## 2026-12-03 - The big freezes are the walk-up lighting bake; Fastball's fix ported as game patches

**Where the remaining stutter is (`hybrid-run77-profile-a`, `profile-hybrid.cmd a`, shared buffers at 256 KiB).**
GPU work per frame is the same at 256 KiB as at 64 KiB (median 18.8 vs 18.6 ms, `hybrid-run74-profile`), so
sharing the half-float buffer costs the GPU nothing; 256 KiB can stay. In 376 of 477 frames over 50 ms the GPU was
starved (about 35 ms a frame): the CPU side is late. In 459 of them the game's main thread (tid 3) waited most of
the frame on a graphics end-of-pipe interrupt (`pace.csv.waits.csv`, filter -14). The long waits are spread from
30 to 850 ms, not at fixed values, so they are real late interrupts, not timeouts.

**The walk-up bake.** The frames of 200-500 ms hold 50-53 such waits each, one per pitch (124, 137, 176, 194,
208 s ...): Fastball's walk-up freeze (`refs/fastball/docs/walkup-freeze.md`), the forced lighting re-bake at
batter-up looping through ~50 bake steps with a GPU submit and wait after each. Ported as `walkup_light` in
`patches/01.018.000.toml` (8 entries, comments there):
- batter-up handler `GameStateBatterUp::Enter` 0x14f26c0: the request at 0x14f2d15 goes through a stub in int3
  padding (0x14f2471) that marks the lighting dirty and asks without force; the manager fetch after it
  (0x14f2d1a) goes through a stub (0x14f2481) that clears bake bit 9, so a new bake runs in the background;
- request 0x17ed160: its quick buffer switch, re-encoded in place, also bumps the lighting-version counter
  0x3377598 (as the bake runner's switch at 0x17fecc8 does), and its exits go through the stadium-props check
  and tail call at 0x17ed3b0.
PS5 offsets are Switch minus 0x1a0 (flags +0xb9c, buffer +0xb98, dirty +0xa8d); the four "mark dirty, no force"
callers (0xf120f5, 0x122e4ff, 0x14e6632, 0x14fe1f8) match Fastball's four. `tools/xrefs.py` (new) lists direct
callers of a function. Relinked; a smoke run with a pitch thrown (`hybrid-run78`) had no errors. Not measured in a
match yet. `walkup_leaders` (league leaders built twice at inning changes, ~90 ms on Switch) is not ported.

**Also seen, not explained yet:** frames of 200-400 ms with a single long -14 wait, often a second from a walk-up.

## 2026-12-03 - Side writes now reach the hybrid; shared buffers (guest memory as the Vulkan buffer); a crash bug of our own

**Side writes were off in the hybrid.** Kyty's `KYTY_READBACK_SIDE_WRITES` (default on) lets a write fault on a
GPU-owned page go ahead while the copy-back runs beside it, but only inside a `FaultCost::RetriedFaultScope`. The
hybrid's fault handler (`BridgeGuestAccessFault`, `src/hybrid/kytyGpuBridge.cpp`) never opened one, so every such
fault took the full drain. With the scope (`hybrid-run57`-`60`, gameplay): the command thread's drain wait went
from 4.7 to 0 ms a frame; the game side gained less (frame p99 99.7 -> 89 ms, frames over 50 ms 10% -> 7.2%, one
run each).

**Who writes the hot buffer.** `0x24d7e8000` is a 16 KiB Kyty buffer (`+0x4000`). A writer diagnostic (gated by
`ReadFaultDiag`, `NoteBufferContentWrite`) shows shaders writing `+0x770` (0x34 bytes) and `+0x550` (0x30 bytes)
several times a frame, while the game reads `+0x5f0`, `+0x3b8`, `+0x536`, `+0x37d` and stores at
`mlb26+0x1802892`: never the GPU's bytes, but the same 4 KiB page, about 4.7 faults a frame at 3-5 ms each.

**Shared buffers (`KYTY_SHARED_BUFFERS=1`, new, off in `hybrid-env.cmd`).** The console has one memory; the fix
from the core is to give such a buffer the same: its Vulkan memory is the guest memory itself, imported with
`VK_EXT_external_memory_host` (alignment 4096 on the RTX 3060 Ti). Its pages are never protected (a `shared` bit
per page in `PageManager`), GPU writes land in guest memory and are never GPU-owned, nothing is uploaded, and a
command-thread read waits only for the buffer's last GPU writer. Promotion happens at the garbage-collector point
after `KYTY_SHARED_BUFFERS_FAULTS` (32) faults in 120 frames, for buffers up to `KYTY_SHARED_BUFFERS_MAX_KB` (64)
that start and end on the import alignment and have no image in the same 1 MiB. Demotion (a bigger buffer over it,
an image nearby, deletion) waits for the GPU, marks the pages CPU-dirty and tracks them again. Imported pages are
never write-protected (Regaliant: device losses on NVIDIA).

**Two bugs found on the way.**
- The page-protection helper `Desired()` called itself instead of reading the page's watchers. Undefined
  behaviour: protections came out wrong for every page, shared buffers on or off. Runs 62, 63, 64 and 66 each died
  differently after the menu (shader `AddTid` V# fatal, bad depth state, device lost twice); runs with older DLLs
  (65, 67) and with the fix (68, 69, 70) survive. The stretched models seen in that period most likely came from
  this (GPU reading stale vertex data); to confirm with the fixed DLL.
- NVIDIA's Windows driver refuses to import pages that are not read-write (AnyPS5's host-import notes), and the
  promotion imported before unprotecting. Now the pages become read-write first and go back to tracking
  (CPU-dirty) if the import fails; the log names the refusing Vulkan step. `hybrid-run70`: the hot buffer
  `0x24d7e8000` and two others shared, one demoted again (a bigger buffer covered it), no errors at the menu.

**BootFlowConfig.** Since about 2026-12-04 00:00 UTC the game enters a new screen after the main menu
(`PM_Main_Alternate->BootFlowConfig`), apparently by date, not save data. With a working DLL it runs on.

**First match with shared buffers (`hybrid-run71-play`, played by the user, no pace log).** The hot buffer
was shared. Felt better but still stutters, in phases: steady for a while, then constant stutter. Fault cost per
60 s in play: 16-19 faults a frame at 530-640 us each (about 10 ms a frame), against 16-20 at 900-1,050 us
(15-20 ms) in runs 57-60. Each fault got cheaper; the count did not drop, so other pages fault now. Protection
calls still take 200-300 us each in play (1 us in the startup benchmark; the hypervisor is absent, so Kyty's
VBS hint does not apply). Large hot buffers are now named once ("larger than KYTY_SHARED_BUFFERS_MAX_KB"); at the
menu that is `0x13d45bc000` +0x3cf0000 (61 MiB, `hybrid-run72`).

**Profiled match with shared buffers (`hybrid-run74-profile`, `profile-hybrid.cmd b`, 8 min; `hybrid-run73-profile`
is a run cut short by a power failure).** The user felt no constant stutter. Game frame median / p95 / p99
22.8 / 44.8 / 71.9 ms, 3.7% over 50 ms (profiling on). Faults now cost 5.3 ms a frame across game threads,
almost all in one buffer: `0x2496a4000` +0x34000 (208 KiB, half-float arrays), read by game code at `+0x186b695`
and `+0x186b6cb`, about 4.7 ms a read fault on block `0x2496b0000` (a full readback). From 130 to 180 s that was
26-33 ms a frame on one game thread, yet frame times stayed good (p95 27-32 ms): that thread is usually off the
frame's critical path. The bad 10 s windows differ: 180-190 s GPU starved 16 ms a frame (the game late, faults
8 ms a frame), 460-470 s GPU-bound (29 ms of GPU work a frame); calm play has 19 ms of GPU work a frame. Hot
buffers over the 64 KiB limit: `0x2496a4000` (208 KiB), `0x2494d4000` (176 KiB), `0x13b7b88000` (256 KiB), and
1.6-61 MiB ones. `KYTY_SHARED_BUFFERS_MAX_KB=256` passed a menu smoke (`hybrid-run75`).

**Match at 256 KiB (`hybrid-run76-play`, no pace log).** `0x2496a4000` (208 KiB), `0x13b7b88000` (256 KiB) and
`0x2495b0000` (48 KiB) were shared. Fault time in play fell to 1.2-4.1 ms a frame (about 10 ms in
`hybrid-run71-play` at 64 KiB), but the user found the frame rate worse. The per-minute fps of the fault-cost
lines (39.7, 32.6, 33.0, 27.9, 27.3 in play) is not lower than run 71's (35.0, 23.8) and depends on the scene,
so it neither confirms nor rules that out. Suspect: a shared buffer lives in system RAM, so every GPU read of it
crosses PCIe; for a 16 KiB buffer that is nothing, for arrays many dispatches read it may cost GPU time. To
check with `profile-hybrid.cmd a` (pace log with GPU timing): calm play had 19 ms of GPU work a frame in
`hybrid-run74-profile`. The better fix for these arrays may be Kyty's eager readback (`KYTY_READBACK_EAGER`, on),
which should publish GPU-written pages before the game reads them but missed these (pages read up to 8 times a
frame, budget 4 copies per page and frame: to check).

**Next.** Gameplay A/B of `KYTY_SHARED_BUFFERS=1` against off (`GAMEPLAY_FOR=70`, `run_summary.py --last 60`):
faults on `0x24d7e8000` should go to zero; the half-float blocks at `0x2496a0000` are larger and stay tracked.
DLLs: `work/scratch/dll-shared-buffers-fix/`.

## 2026-12-03 - Play spikes are game threads waiting on one GPU-written page; three fault shortcuts tried, none kept

**Where the spikes come from.** In the play capture `profile-b-20261203-163907-059`, the command thread was idle for
30-75% of the slow frames in half of the 10 s windows: the game was late, not the translation. The fault map
(`KYTY_FAULT_MAP=1`) shows why. Game threads take 17-24 write faults a frame on GPU-owned pages, each waiting
400-700 us ("flush": the command thread submits, waits for the GPU, copies the page back, releases it), 10-16 ms a
frame across game threads. Over the capture (6,559 frames) 72 s went to faults, mostly in two places:

- Page `0x24d7e8000`: 10,665 faults, 3.7 ms each (40 s). Game code writes it 2-4 times a frame
  (`mlb26+0x1802892`, `mov dword [rcx+rdx+0x60], 0x3f800000`) and reads it (`+0x22d8531`, `+0x792d10`). The GPU
  writes the same bytes (true sharing). This is also the page of the menu's `SlowProtect` lines.
- Blocks `0x2496a0000`-`0x249710000`: half-float arrays the game reads (`+0x186b6xx`, `movzx` + half-to-float
  at `+0x1d86aa0`), 2-6 ms a fault but only in some frames: the 40+ ms spikes.

The command-thread-bound slow frames (160-180 s, wide shot) are ordinary heavy frames (translation spread over draw
and dispatch preparation, protection 5%), not stutter. `tools/run_summary.py` gives these numbers for any run.

**Tried, all opt-in and off** (Kyty patch 0001; DLL in `work/scratch/dll-write-fault-unowned/`):

| Switch | What it does | Result |
|---|---|---|
| `KYTY_FALSE_SHARING_WRITES=1` (Kyty's) | Releases a GPU-owned page on a write to CPU bytes without waiting | Menu frame p99 34 ms, but 5 verify conflicts (the C runtime's `memcpy` writes 0x430 bytes; the fault reports only the first, CPU-owned one), then a GPU device loss (`hybrid-run49`) |
| `KYTY_FALSE_SHARING_WRITES=stores` (new) | The same, only for decoded plain stores of the game's code (all bytes checked, new `DecodeGuestStore`), publication keeps bytes the CPU changed | Not exact: the game also reads the hot page, and those reads would see stale bytes. Gameplay (`hybrid-run51`) not better |
| `KYTY_WRITE_FAULT_UNOWNED=1` (new, exact) | The command thread performs the plain store into guest memory and, ordered after all recorded GPU work, into the buffer; the page stays GPU-owned and protected | Served ~100 stores/s, no errors. But the hot page then faults on every later access: 300 faults/s instead of 130, game-thread stall 18.5 ms/frame against 14-16 (`hybrid-run56`, gameplay). Rejected |
| `ASTROHYBRID_GUEST_LOAD_FAULTS=1` + `KYTY_READ_FAULT_UNOWNED=1` (Kyty's, exact) | Serves reads of CPU-owned bytes on GPU pages without waiting | Served ~30 reads/s, checked reads all equal (1,936 of 1,936 in runs 55 and 56); too few reads to matter here |

Menu A/B (`hybrid-run52/53/54`, all at the menu): no difference, game frame p99 37-38 ms either way.

**What follows.** This page is touched many times a frame, so one release per frame is the cheapest pattern; the
cost is that release's 3-5 ms wait. `ReadMemoryDrain` waits for the scheduler's current tick: everything recorded so
far, not the recording that last wrote the page. The KytyPS5-chenxiao07 notes report readbacks waiting only for the
last writer's timeline value (sync downloads 1.19 -> 0.29 ms/frame) and readiness checked only over the pages written
back. Next: find the hot page's GPU writer and wait only for it, or publish its bytes eagerly when that writer's
submit completes (`KYTY_READBACK_EAGER_WRITES` is on but does not cover this page: check why). For the half-float
reads, an eager copy-back of those pages after their writer.

**Smoke runs and gameplay.** The tutorial pitch does not start by itself at the menu; someone has to start it.
`GAMEPLAY_FOR=70 bash tools/hybrid_smoke.sh ...` waits for it and stops 70 s later, and
`py -3 -I tools/run_summary.py <run> --last 60` measures that minute.

## 2026-12-03 - Resident size alone did not reproduce the stalls. One protection call for backed writes

**Working-set probe.** `tools/protect_stall_test.cpp` commits and touches ordinary private pages, then times
20 s of `VirtualProtect` between `PAGE_NOACCESS` and `PAGE_READONLY` on a separate 4 KiB page. It reads the
probe when readable, outside the timed call, and checks the working set before and after. This PC has
31.93 GiB of RAM. The 12 GiB run started with 20.46 GiB of RAM and 15.78 GiB of commit headroom available,
and held 12.005 GiB resident. Per-call times and exact timestamps of the outliers are in
`work/scratch/protect-stall-test/`.

| Resident allocation | p50 (µs) | p99 (µs) | Max (ms) | Calls over 1 ms | Gap between those calls (s) |
|---|---:|---:|---:|---:|---|
| 0 GiB control | 0.70 | 1.30 | 0.234 | 0 | — |
| 1 GiB | 0.70 | 1.40 | 12.251 | 37 | Median 0.011, range 0.001–4.628 |
| 4 GiB | 0.70 | 1.30 | 1.465 | 1 | — |
| 8 GiB | 0.70 | 1.30 | 3.655 | 2 | 8.248 |
| 12 GiB | 0.70 | 1.90 | 16.798 | 13 | Median 0.012, range 0.002–5.380 |
| 12 GiB `VirtualLock` | 0.70 | 2.00 | 0.186 | 0 | — |
| 12 GiB `VirtualLock` repeat | 0.70 | 2.10 | 7.890 | 9 | Median 0.034, range 0.003–9.898 |
| 8 GiB native regular pages | 0.70 | 1.00 | 0.114 | 0 | — |
| 8 GiB native large pages | 0.70 | 1.00 | 1.165 | 1 | — |

The 1 and 12 GiB regular-page repeats had 8 and 5 outliers. The game-like 1.06–1.08 s pattern did not
reproduce, and stalls did not grow consistently with resident size. Equal hard working-set limits returned
87. Raising the lock quota and using `VirtualLock` succeeded, with outliers returning on the repeat. The
sandbox token lacked `SeLockMemoryPrivilege`, then the non-admin desktop token successfully allocated 8 GiB
with `MEM_LARGE_PAGES`. Those pages stayed outside its pageable working set, and the matched 8 GiB native
regular-page control already had zero calls over 1 ms. These results leave the cause of the game stalls open.
[Microsoft large-page documentation](https://learn.microsoft.com/en-us/windows/win32/memory/large-page-support)

**Play capture `profile-b-20261203-163907-059`.** Protection was the largest added cost in 320 of 741
`CpSlow` frames. In the 60–175 s section it led 167 of 350, with protection median / p95 of 11.38 / 38.19 ms
on slow frames and a typical-frame median of 1.65 ms. Slow CP frames with at least 10 ms in protection were
0.34 s apart at the median there. Grouping `SlowProtect` calls starting within 25 ms of one another gives a
0.09 s median between groups, with 133 of 851 gaps at 0.22–0.38 s and one at 0.95–1.15 s. The log prints
every 50th call after the first 5,000, so those spacing counts use the unthrottled section. Play shows dense
bursts and the roughly third-of-a-second spike cadence seen in the frame times.

`cp_profile.py` with `work/scratch/kyty_gpu.dll` resolved 34,305 samples in 18 slow-frame stack files.
`ProtectTransientTimed` covered 2,318 samples, with 1,315 on the `VirtualProtect` path and 994 on the address
space mutex wait. `SynchronizeBuffer` accounted for about 78% of those protection samples, with both
CPU-dirty upload tracking and the GPU-ownership transition visible. In 16 `Pipelines` reports, CP pipeline
waits summed to 156.6 ms, the longest was 3.7 ms, and the reports showed no known-key misses or shader
translations. These were warm caches during the captured stalls.

**Frame cap.** The play capture contains no `marker:fps-limit` row. Over the whole capture, present
median / p95 / p99 were 17.16 / 50.14 / 83.30 ms, and the 1 / 2 / 3 / 4+ vblank histogram was
3,370 / 2,639 / 477 / 201. From 60–180 s those figures were 33.15 / 50.24 / 83.53 ms and
1,477 / 1,894 / 263 / 153. Both are unsplit measurements. A separate 30-fps smoke (`hybrid-run47`) recorded
the marker at startup. Compared with the uncapped 43/45 smoke windows, the 1 / 2 / 3 vblank shares changed
from 39.6 / 43.2 / 7.8% to 0.7 / 88.0 / 3.7%. Its 35 s window measured 33.38 / 79.90 / 203.52 ms.
The cap stays selectable pending a marked play comparison.

**Combined tightening.** `KYTY_WRITTEN_UPLOAD_SINGLE_PROTECT=1` uses one `PAGE_NOACCESS` transition
before copying eligible small written buffers through the backing alias into reserved staging. The command
thread takes the access watcher under the existing tracker locks before adding the write watcher, which can
then be installed without a second host call. Guest writes before `PAGE_NOACCESS` reach the snapshot, and
later accesses fault and go through the existing command-thread readback path. The backing alias remains
readable throughout, and GPU mapping retirement runs on the command thread. This path covers the same GPU
pages the old path protected, with synchronous tightening and the same release paths. The memory-tracker
regression checks one host call, no-access during the copy, and write tracking after the GPU releases the page.

**Switch A/B.** `hybrid-run43/44/45/46` alternated off/on, uncapped with the sampler off. Each smoke reached
the menu and automatically entered the tutorial within the bounded smoke window. The 35 s windows therefore
include menu and tutorial work, with varying pitch timing. Both enabled runs logged the new path. Pooled
median protection calls per slow frame fell from 21 to 15 and mean protection time from 26.85 to 24.51 ms.
`CpSlow` fell from 277.7 to 264.0 per minute, and pooled present median / p95 / p99 from
33.16 / 83.13 / 149.96 to 33.13 / 67.19 / 133.60 ms. The shorter first-pitch slices varied across runs.
The new switch stays opt-in for play testing. The DLL and PDB are archived separately in
`work/scratch/dll-written-upload-single-protect/`, and patch 0001 reproduced all 58 modified files in a clean
worktree at the pinned base.

**Play checks.** Use `profile-hybrid.cmd b` in the same pitching and wide views with the write-protection
switch set to `0` and `1` on separate launches. Keep the cap setting the same for those runs and check the
slow-frame protection bill, texture and geometry updates, and readback waits. For pacing, use
`profile-hybrid.cmd a` with `ASTROHYBRID_FPS_LIMIT=unlimited` and press **Ctrl+F2** once with the game focused
after collecting time in a stable view. Confirm `marker:fps-limit 30 FPS` and compare the same view on either
side, including game speed and the 1 / 2 / 3 vblank counts.

## 2026-12-03 - Menu protection stalls recur on 4 KiB pages

**Boot check.** The installed diagnostic build reached `PM_Main_Alternate` at 35 s in `hybrid-run34` and
ran for another minute. `stdout.log` had 29 `SlowProtect` lines and 118 `CpSlow` lines including boot.

**What stalled.** In `hybrid-run34/35`, 51 of 66 calls over 1 ms covered just 4 KiB, and 31 hit the same page
at `0x24d7e8000`. That page alternated between read-only and no-access in the block from the earlier GPU
readback investigation. The host side took up to 10.17 ms for that page. The 1,892 KiB call in run 34 took
1.38 ms. Lock contention amplified the stalls. In run 34, a 4 KiB call at `0x1492689000` waited 7.37 ms for
`GuestAddressSpace::m_mutex` and took 0.006 ms after acquiring it. Run 35 still showed the repeating bursts
with direct child polling in place of `tasklist`. Kyty already groups host calls around pages whose watcher
permissions changed. Keeping a GPU-written page writable would bypass the readback that makes its bytes
current for the CPU.

**Kyty experiment.** `KYTY_PROTECT_SHARED_LOCK=1` takes `GuestAddressSpace::m_mutex` in shared mode for
transient protection on Windows. `PageManager` still serializes overlapping calls with its per-region host
lock, and map, unmap and guest `mprotect` take the address-space lock exclusively. The experiment adds no
protected pages and changes no protection modes. `CpSlow` now always includes the measured `protect` time
when the diagnostic is enabled, even when protection contributed little to the spike.

**Menu A/B.** `hybrid-run37/38/39/40` alternated off/on with the same launch settings, sampler off and cap
unset. RivaTuner and OBS Vulkan layers were disabled for these processes after run 36 logged a null call with
both overlays on the stack near shutdown. Each comparison uses the 50 s ending 5 s before the last complete
`pace.csv` record, with `CpSlow` and `SlowProtect` aligned to the same interval. All four completed the minute
at the menu.

| Run | Shared lock | `CpSlow` per minute | Protect per slow frame median / p95 (ms) | Present median / p95 / p99 (ms) |
|---|---|---:|---:|---:|
| 37 | Off | 12.0 | 16.82 / 18.40 | 33.18 / 33.71 / 49.96 |
| 38 | On | 13.2 | 9.95 / 16.56 | 33.16 / 33.68 / 49.66 |
| 39 | Off | 15.6 | 8.53 / 17.69 | 33.13 / 33.68 / 49.76 |
| 40 | On | 13.2 | 10.48 / 16.64 | 33.16 / 33.67 / 49.74 |

Across the two windows per setting, calls waiting at least 1 ms on `m_mutex` fell from 26 to zero. Mean
protection time per slow frame moved from 9.95 to 9.62 ms, and the slow-frame rate from 13.8 to 13.2 per
minute. Present median / p95 / p99 moved from 33.15 / 33.69 / 49.90 to 33.16 / 33.67 / 49.70 ms. Host
calls still took up to 15.82 ms with the switch on. **The switch stays off by default.**

**Quiet control.** `hybrid-run41/42` slept through the minute after menu detection to remove the runner's
polling during measurement. With the switch off/on, `CpSlow` was 10.8 / 4.8 per minute, and present p99 was
33.80 / 33.73 ms. The same page still produced bursts spaced about a second apart with both settings. These
bursts also occurred with both Vulkan layers disabled. The periodic cost is present inside the host calls,
and the reason Windows sometimes takes milliseconds on a single page is still open.

The virtual-memory allocation suite passed with the switch off and on. The refreshed Kyty patch reproduced
all 56 modified files byte for byte when applied to a clean worktree at the pinned AstroHybrid base.

**Play test.** Run `profile-hybrid.cmd b` twice, with `KYTY_PROTECT_SHARED_LOCK=0` and `1` set before launch.
Use the same pitching view and wide shots. Check `SlowProtect` lock and host times, `CpSlow` protection time,
and whether textures or geometry flicker on scene changes. In either run, start uncapped and press **Ctrl+F2**
once for the 30 fps cap. Check whether motion becomes more even at the same game speed and use the
`marker:fps-limit` in `pace.csv.waits.csv` to split the before and after. The DLL and matching PDB for these
tests are in `work/scratch/`.

## 2026-12-03 - Stutter: two causes; the spikes are page-protection calls on the command thread (open)

**Session analysed:** `profile-a-20261203-153207-674` (1080p, dispatch prep on, about 3 minutes of play).
Presented frame time: median 16.9 ms, p95 66, p99 100. Two separate things:

1. **Judder.** A frame takes about 24 ms (game cadence median 24.0 ms). Without a cap, presents snap to Kyty's
   virtual 60 Hz vblank, so frames are shown for 1 or 2 vblanks in turn (histogram: 1 vblank 3,435 frames, 2 vblanks
   1,707, 3 vblanks 486, 4 vblanks 175, 5+ about 110). Fix to try: a frame cap. Kyty's limiter
   (`ASTROHYBRID_FPS_LIMIT`, `videoOut.cpp` ~883-1130, fixed cadence with `ASTROHYBRID_FPS_PACING`) holds flips, the
   game waits on its flip events (waits.csv filter -13 on the main thread), and MLB steps its simulation by measured
   frame time (Fastball `docs/frame-rate.md`), so a 30 cap keeps game speed. New: `KYTY_FPS_LIMIT_HOTKEY=1` (now in
   `hybrid-env.cmd`) makes Ctrl+F2 turn a cap on mid-run (30, 35, ... 120, "No limit"); each change is written to
   `pace.csv.waits.csv` as `marker:fps-limit <label>`, so one run gives before/after. Not tested in play yet. The game
   does not call `sceVideoOutSetFlipRate`; its own 30 fps vsync-count variable (Fastball has it on Switch) is not
   found on PS5.
2. **Spikes of 50-110 ms** about every 12-13 frames in play. The cadence is the command thread: guest submit to
   flip reserve (`reserve - flipsub`) is 22-25 ms median, and 594 of 637 frames over 45 ms are that column (GPU tail
   2, game gap 41). The game submits a frame right after its previous one is done (it waits for its own frame's
   GPU signal), so command-thread time is the frame time.

**What the slow frames do** (`hybrid-run33`, menu only, new `KYTY_CP_SLOW_FRAME_MS=40`): the extra time is
`protect`: 28-67 ms in 23-38 calls in the slow frame, against 0.4-0.5 ms in about 31 calls in a typical one;
`disp.rebind` and `idle` add a little. The slow-frame stacks (`cp-slow-*.txt`, DLL in `work/scratch/dll-stutter`):
about 70 % of the protect samples sit inside `ZwProtectVirtualMemory` (VirtualProtect itself), about 27 % wait on
the SRW lock in `ProtectGuestHostMemory`. That lock is `GuestAddressSpace::m_mutex`
(`src/kernel/memoryAddressSpace.inc`, `ProtectTransient`): every protection change in the process, from the command
thread and from game threads' fault handlers, is serialized on it, and so are guest map/unmap calls. Callers of
the slow calls on the command thread: `BufferCache::SynchronizeBuffer` (from `ObtainBufferNow`,
`ObtainWrittenBufferNow`, `ObtainWrittenEpoch`) re-protecting a buffer after its upload, `TextureCache::RefreshImage`
from `FindTexture`/`RebindImages`/`ResolveTextureHeap`, and `ReadMemoryDrain` (`UnmarkRegionAsGpuModified`,
`MarkRegionAsCpuModified`).

What the protection is for: Kyty copies guest memory (buffers, textures) to the GPU and write-protects those pages,
so the game's next CPU write faults and tells Kyty that the GPU copy is stale. After re-uploading it protects the
pages again. A call over a large buffer or one that waits behind another thread's call costs milliseconds.

**Next step:** a play run with `profile-hybrid.cmd b` (now also sets `KYTY_CP_SLOW_FRAME_MS=40`,
`KYTY_PIPELINE_STATS=1` and `KYTY_PROTECT_SLOW_US=1000`). Then:
- `grep CpSlow stdout.log` gives the per-frame categories;
- `grep SlowProtect stdout.log` gives each call over 1 ms: size, address, thread, lock wait versus the call itself;
- `py -3 -I tools/cp_profile.py <the run's kyty_gpu.dll> cp/cp-slow-*.txt --focus Protect --raw-leaves` gives the
  stacks.
Mid-run, Ctrl+F2 tries the 30 cap. The likely fixes, chosen by those numbers:
- big calls: protect only the pages that changed, or skip re-protecting buffers the game rewrites every frame,
  for example by leaving them unprotected and uploading every frame;
- lock waits: a finer lock than one `m_mutex` for transient protection.
See also Kyty's `KYTY_READBACK_EAGER_*` and deferred re-protection in the preset.

New diagnostics, all off by default:
- `KYTY_CP_SLOW_FRAME_MS` (`cpGaps.cpp`, with `KYTY_CP_GAP_STATS`): "CpSlow" lines; with `KYTY_CP_SAMPLER`, also
  the `cp-slow-*.txt` files (`threadSampler.cpp`, frame marks from `graphicsRun.cpp`);
- `KYTY_PROTECT_SLOW_US` (`memoryAddressSpace.inc`);
- `PaceLog::NoteMarker`;
- `KYTY_FPS_LIMIT_HOTKEY` (`videoOut.cpp`).
They are in the Kyty queue (`engine/kyty-patches/0001`, refreshed; it applies cleanly). Built and installed in
`run-hybrid`; the `SlowProtect` build is not boot-checked yet.

## 2026-12-03 - Compute dispatches prepared ahead (`KYTY_DRAW_PREP_DISPATCH=1`); where the rest of a dispatch goes

**At 1080p** (`profile-a-20261203-152241-362`), the slowest 10 s windows of the command processor are 40-43 ms a
frame: dispatches about 16 ms (`disp.rebind` 7, program lookup 4.1, `disp.emit` 2.2, bind/other 2.7), commit 9-13,
draws 3-5, `protect` 4-5 ms in only 14-22 calls a frame. About 3,500 dispatches a frame in wide shots.

**Dispatch preparation.** `KYTY_DRAW_PREP_DISPATCH=1` (Kyty, off in its preset: Astro Bot has ~270 dispatches a
frame) lets the draw-prep workers do a dispatch's program lookup ahead, under a draw's certificate. Menu A/B with
CpGaps (`hybrid-run31` off, `hybrid-run32` on; the menu runs 1,500-3,500 dispatches a frame): 4.0 → 3.1 us of
command thread per dispatch, `prog.materialize` 1.3 → 0.2-0.4 ms a frame, 98 % of dispatches prepared (the rest:
backing changed), no verify differences. Whole-frame menu numbers are not comparable (the menu's background scene
changes; run 32 had 50-100 % more dispatches a frame). On in `tools/hybrid-env.cmd`. Play
(`profile-a-20261203-153207-674` against `profile-a-20261203-152241-362`, both 1080p, different sessions): in the
wide windows (6,500-7,900 dispatches a frame) 2.33-2.53 → 2.10 us per dispatch, about 1.5-2 ms of command thread a
frame; 98.9 % prepared, no fallbacks but changed backing. Session averages 33.9 → 35.0 fps (median 17.1 → 16.9 ms;
the p95 differs with the play, 50 → 66 ms).

**What the rest is** (CP sampler of `profile-b-20261203-145015-312` with that run's DLL, `work/scratch/dll-145015`;
`tools/cp_profile.py --raw-leaves` now names the kyty callers of system frames): `RebindBuffers` is half a dispatch.
In it, `ObtainBuffer` 62 % (read-binding memo 31 %, `SynchronizeBuffer` 30 %: a written range becoming GPU-owned
re-protects its pages through `ChangeState<Gpu, true>`), `ObtainWrittenBuffer` 15 %. About 18 % of a dispatch is
waiting in the system: `ParkingSpinLock` in `PageManager::ResyncHostProtection` (4.8 %), AnyPS5's guest-memory SRW
lock in `ProtectGuestHostMemory` (5.2 %), `VirtualProtect` itself (4.3 %), a region `TrackingSpinLock` in
`MemoryTracker::IsRangeGpuOwned` (2.4 %): the command thread queues behind game threads' fault handling on the same
locks.

## 2026-12-03 - The scene rendered at 3840x2160; first game patch renders it at 1920x1080 (settable)

**Found.** `KYTY_CP_PASS_STATS` showed the main scene pass (about 800-1,000 draws a frame) at 3840x2160. The GPU is busy
about half of every frame (`profile-a-20261203-150152-938`: 13.0 of 24.7 ms in fast frames, 29.2 of 55.7 ms in 45-70 ms
frames, 60.8 of 149 ms in the slowest), and the game waits for its own frame's GPU work, so GPU time is frame time.
The size comes from a table of nine (width, height) u32 pairs at `0x2d34270`, 1920x1080 to 3840x2160 (dynamic
resolution levels); all readers index it by level (`0x7719c0`, `0x7670be`, `0x7687f5`, `0x770967`, `0x770d21`,
`0x77101d`). Details in the comment of `patches/01.018.000.toml`.

**Patch.** `patches/01.018.000.toml` (the first game patch) sets every row to 1920x1080 as 18 named `u32` entries
(`render_size_N_width/height`). `tools/relink_hybrid.sh` applies it; the relinker writes `run-hybrid/mlb26.patches.toml`
with each value's position in `mlb26.exe`, so the planned in-game settings menu can change the size without
relinking. Boot check (`hybrid-run30`): the scene passes are 1920x1080; only the output and UI passes (3-4 draws) stay
3840x2160, the display buffer.

**Play result** (`profile-a-20261203-152241-362`, the user's session, light timeline mode, against
`profile-a-20261203-150152-938` at 3840x2160; different sessions, and the 4K one also had `KYTY_READ_FAULT_UNOWNED`
on): average 39.7 → 30.7 ms (25.2 → 32.6 fps), median 33.3 → 17.1 ms, p95 83.5 → 50.3 ms, p99 133 → 83 ms. GPU busy
per frame 13.0 → 9.0 ms in fast frames and 29.2 → 17.1 ms in 45-70 ms frames; frames of 70 ms or more 6.8 % → 1.6 %.
The slowest 10 s windows of the command processor fell from 60-111 to 36-43 ms a frame.

**CP side, for the next step** (`profile-b-20261203-145015-312`, CP sampler symbolized with that run's DLL rebuilt in
`work/scratch/dll-145015`): compute dispatches are 30 % of the command processor's samples, draws 24 %. One shader,
`cs:0xe2dac2006a9b042f`, runs ~80,000 times a second in wide shots (6 groups each, 6 buffers that change every time,
3.8 us of CP each, about 3 of every 10 s). Inside `DispatchDirect`: `RebindBuffers` 51 % (buffer lookups and
synchronization), `GetComputeProgram` 21.5 % (SRT materialization, permutation lookup), `CommitBindings` 5.6 %.

## 2026-12-03 - Serving reads of bytes the GPU does not own moves the wait instead of removing it

**Measured** (`profile-b-20261203-145015-312`, 200 s of play, watch with per-instruction totals): block
`0x024d7e0000` cost the main ('host') thread ~14 ms a frame. One read, `mlb26.exe+0x22d8531` at `+0x85f0`, took
20 s of 29 s watched (2,946 faults, ~6.8 ms each); `+0x792d10` at `+0x8536` 14–19 ms each. The GPU-written ranges of
that page are `+0x8550+0x30` (`e2b0a639`), `+0x8680/+0x8770/+0x8860` `+0x34` (`d50b05c7`) and `+0xe0` (`b052f3c8`),
`+0x87a8+0x80` (`fddefe7a`), `+0x87c0+0x10` (`4aefa94b`): those reads touch none of them. The store of 1.0f at
`+0x60` of each record (`0x1802892`, 4,277 faults, 7.3 s) is inside `b052f3c8`'s binding. `KYTY_READ_FAULT_PUBLISHED
=verify`: mostly equal, but 2-byte reads in `0x2496bxxxx` differ (up to 130 per 10 s), so serving published bytes
is not safe in general.

**Tried: `KYTY_READ_FAULT_UNOWNED=1`** (Kyty patch 0001, bufferCache.cpp, default off; needs
`ASTROHYBRID_GUEST_LOAD_FAULTS=1`). A plain-load read fault asks the CP whether its bytes are GPU-dirty
(`m_gpu_modified_ranges`, which is byte-exact), pending publication or side readback, under a GPU image, or exposed
to an unbounded writer; if not, it completes the load from the backing. `KYTY_READ_FAULT_UNOWNED_CHECK=<N>`
compares every Nth with the waited bytes. Result (`profile-a-20261203-150152-938`, 200 s): ~2,100 reads served,
155 checks equal, 0 different (the rule is exact). But the watched wait rose from 32 s to 39 s and the user saw
lower fps: `0x22d8531` fell 20 → 5.9 s, while `0x17ffd89` (`+0x837c`) appeared at 10.9 s, `0x792d1c`
(`+0x8538`) 0.0 → 4.5 s and the store `0x1802892` 7.3 → 12.8 s. Before, the first read's wait published the page
and left it readable, so later accesses in the frame did not fault; now the page stays no-access and the next
access that cannot be served (non-plain loads such as `0x17ffd89`, ~200 per 10 s "not a plain load", and the
store into GPU bytes) waits for the same GPU work. Served round trips also average 0.2–1.7 ms with 15–31 ms maxima
(the CP reaches a service-command boundary late). Left off.

**What would help instead:** the main thread needs this page's GPU result (or overwrites GPU bytes) every frame, so
someone waits for the writer; the wait is the latency from the game's submit to the GPU finishing that dispatch
on a CP-bound pipeline. Next candidates: whether `b052f3c8` really writes `+0x60` (if not, its written range is
too wide and `KYTY_FALSE_SHARING_WRITES` could release the store), and the CP's own per-frame cost (wide-shot
dispatch rebind/materialize/emit), which shortens that latency for every waiter.

## 2026-12-03 - Hyper-V off; the remaining fault cost is CPU and GPU writes sharing 4 KiB pages

**Hyper-V off** (user's change, `bcdedit /set hypervisorlaunchtype off`; `work/scratch/play-novbs`): protection
calls fell from 250–420 µs to 15–33 µs, gameplay windows 24.5–32.6 fps (60 s lines), "stable 30 in many scenes".

**Profile** (`profile-b-20261203-142433-249`, the user's run, mode b so fps numbers are depressed): submits are no
longer a cost (`flush` 0.03–0.12 ms/frame, 72–300 a frame). Per frame on the CP: wide-shot dispatch work
(`disp.rebind` 8–14.5 + `prog.materialize` 3.7–6.7 + `disp.emit` 3–5.5 ms); `protect` 2.6–6.9 ms (inflated by
mode b); in lighter windows `idle` 8–12 ms, the CP waiting for the game. Game threads: write faults 15–22 ms a frame
in several windows, 13–19 ms of it on one 64 KiB block, `0x024d7e0000`, ~3 faults a frame at 4.6–5.5 ms each
(`flush` = waiting for a readback of GPU-owned bytes). `KYTY_READBACK_EAGER_WRITES` did not remove it.

**Who writes it.** FaultMap's `kyty+` is relative to the main executable, i.e. the relinked game: ELF VA = offset
- 0x10000. The faulting stores are game code: `0x17F2892` `mov dword [rcx+rdx+0x60], 0x3F800000` (1.0f) and
`0x17F2ACC` `vmovups [rax+rcx+0x80], ymm0`, into a structure whose address comes from a handle table (hi16 << 32
| lo32). New switch `KYTY_GPU_WRITE_WATCH=<hex>[,…]` (Kyty patch 0001, faultCost.cpp, off by default) prints, per
watched 64 KiB block, each distinct GPU-ownership marking (path, range, last compute shader, call stack) and each
distinct CPU fault (instruction, offset, handler time), plus 10 s counts. First result at the menu
(`hybrid-run25`, `hybrid-run26`): compute shader `0xd50b05c7ca4baf94` (the 1 ms dispatch) binds a 52-byte written
range, `0x24d7e8860 + 0x34`, and the game writes other bytes of the same 4 KiB page (`+0x87d0`, `+0x88c0`, from
`mlb26.exe+0x1802892`). Kyty owns memory per 4 KiB page, so a CPU write to bytes the GPU never touches still
waits for the GPU. Gameplay confirmation: the next `profile-hybrid.cmd b` run with the watch on the eight slowest
blocks.

**Fix direction** (after that run): let a CPU write fault on a GPU-owned page whose GPU-written bytes it does not
overlap proceed without the readback wait (byte ranges are known: the written binding's range), or keep that
small written range out of page ownership. The hybrid bridge already links Kyty's x86 instruction decoder
(`Loader::X64InstructionEmulator`, used by `ASTROHYBRID_GUEST_LOAD_FAULTS`), which gives a store's exact bytes.

## 2026-12-03 - Game threads wait ~1 ms per write fault on GPU-written pages: eager write readbacks on

**First numbers with the tuning** (`work/scratch/play-tuned-1400`, the user's play session, no diagnostics; Kyty's
always-on 60 s `Kyty fault cost` line): gameplay windows at 24.0 and 19.0 fps (the untuned diagnostic capture
showed 8.6–18 fps per 10 s window; not a matched comparison). The same lines show 18–19 write faults a frame at
1,007–1,177 µs each in the handler, 17.9–22.7 ms a frame across game threads (untuned: 15–23 faults at
130–630 µs).

**Where a fault's time goes** (`profile-b-20261203-133716-702`, FaultMap): 15.1 write faults a frame, 295 µs each,
of which `flush` 252.6 µs. A write to a page the GPU wrote must first read the GPU's bytes back
(`MemoryTracker::InvalidateRegionOnWriteFault` → `BufferCache::ReadMemory`); the faulting thread queues that on the
command thread (`SendCommandSync`), which submits the writing recording and issues a side copy, then waits for the
copy. The command thread is the frame's bottleneck, so the wait grows with its load. The same pages fault again
1–7 frames later (`same page faulted again after`), and the two slowest blocks (`0x020b060000`,
`0x020ce60000`) cost 2.5–5 ms a fault.

**Change** (`tools/hybrid-env.cmd`): `KYTY_READBACK_EAGER_WRITES=1`, `KYTY_READBACK_EAGER_PAGES=256`, Astro Bot's
int22 setting. Write-faulted GPU-owned pages become hot like read-faulted ones; at each submit Kyty appends a copy
of the hot pages their recording wrote, and the next write finds the bytes published (or waits only for that copy,
not for the command thread). `hybrid-run23`: boots, menu at 34 s, no errors. To check in play: the `Kyty fault
cost` lines (faults a frame and µs in the handler) against `play-tuned-1400`.

Also from that line: Kyty measures this PC's tightening `VirtualProtect` at ~250–270 µs a call beyond its pages
("slow level 2") and names the cause: active VBS/Hyper-V (`VirtualizationBasedSecurityStatus=2`). Turning the
hypervisor off (`bcdedit /set hypervisorlaunchtype off`) is an OS choice for the user, not a port change.

## 2026-12-03 - The hybrid ran on Kyty's slow defaults: launchers now apply its preset and Astro Bot's tuning

**Wide-shot attribution** (`profile-b-20261203-133716-702`, the user's capture; `CpGaps`, CP samples windows
012–018, `gpuops`). Wall 83–95 ms per frame, CP-bound:
- `flush` 10.8–11.2 ms/frame from ~850 submits a frame (~13 µs each in `vkQueueSubmit`, win32u/nvoglv64).
  Cause: `MaybeFlushIdleGpu` submits every 8 draws/dispatches whenever the GPU is idle, and with a CP-bound frame
  it always is. `BufferFlush` was 13.6% of CP samples, three quarters of it from dispatches.
- `protect` 7–12.7 ms/frame from only 30–45 calls: 96% of the samples sit in the `NtProtectVirtualMemory` system
  call (`cp_profile.py --raw-leaves`), not a lock. Downgrades are the slow ones (`FaultMap`): read-only 290 µs a
  call, no-access 600–800 µs even for one page, read-write in the fault handler ~30 µs. That is the price of a
  cross-core TLB flush on this PC; only fewer downgrades help.
- `disp.rebind` 12 ms + `disp.emit` 7 ms: one game shader, `cs:0xe2dac2006a9b042f`, runs 2,000–4,000 times a frame
  back to back in the same command buffers (1–10 workgroups each, no barriers between them), ~8 µs of CP each;
  its share of GPU time in the capture (31%) is inflated by the per-op timestamps.

**The bigger finding.** Kyty's release ships `tools/u59-preset.json` (105 switches: CP recorder and sequencer,
draw reuse, program/pipeline caches, deferred re-protection on the upload worker, EOP batching, …) and its code
warns that a start without it runs on "built-in defaults, which are slower". Astro Bot's hybrid
(`refs/pcportastrobot/Run-AstroHybrid.bat`) applies it plus measured settings. MLB's launchers set only 3
switches; the stdout line `Kyty stability switches: KYTY_DEFER_PROTECTS=0 …` showed the defaults.

**Change.** `tools/hybrid-env.cmd` (copied into `run-hybrid/`, called by `play-hybrid.cmd`, `profile-hybrid.cmd`;
`hybrid_smoke.sh` reads the same lines): `KYTY_LABEL_MODE=split`, `KYTY_HANG_WATCHDOG=0`, then Astro Bot's
`KYTY_SUBMIT_MIN_INTERVAL_US=500`, `KYTY_GFX_SLICE_DRAWS=512`, CP/draw-prep priorities, `ASTROHYBRID_OPT_1/2=1`,
`ASTROHYBRID_COMMIT_EPOCH_FASTPATH=read`, `ASTROHYBRID_CACHE_TITLE_ID=PPSA30630` (persistent caches in
`run-hybrid/_PipelineCache`, derived from game shaders: never tracked), process priority above normal, then
`kyty-preset.cmd`, generated by `make_run_hybrid.py` from the preset. Each line keeps a value already set;
`FASTBALLX_KYTY_TUNING=0` gives the old defaults. Not taken from Astro Bot: `KYTY_DISPATCH_OVERLAP=0` (it would
put a barrier between MLB's thousands of small dispatches; set it if the GPU ever resets in a match).

**Result so far.** `hybrid-run20` (empty caches): boots, menu at 88 s, no new errors. `hybrid-run21` (warm
caches): menu at 35 s instead of ~53 s, stadium bake 6 s instead of 15 s; menu frames 40 ms wall with CP commit
8.5–10 ms, `flush` 0.04 ms/frame (81–87 submits). The user reached pitching in a tuned run: "overall FPS seems much
higher already". Still to take: matched `profile-hybrid.cmd a` timelines (pitching, wide) against
`FASTBALLX_KYTY_TUNING=0`. Side effects to watch: `KYTY_PIPELINE_SKIP` skips a draw up to 2 ms while its new
pipeline builds (brief pop-in on a first visit), `KYTY_TEXTURE_SPARSE_RESIDENCY=auto` is on for this 8 GB GPU,
`KYTY_CPU_RESERVE=cp` reserves logical CPUs 2–3 for the command thread.

**Next leads:** the no-access protections (~4–5 ms/frame wide, Kyty's read watchers on GPU-written pages); the
e2dac2 dispatch runs (per-dispatch rebind of the same buffers).

## 2026-12-03 - Compute dispatch flood: new reports, first menu numbers (`hybrid-run18`, `hybrid-run19`)

Two new switches (Kyty patch 0001, both off by default; `profile-hybrid.cmd b` sets them with
`KYTY_GPU_OP_PROFILE=20`, at most 8 captures into `gpuops\`):
- `KYTY_DISPATCH_PROGRAM_STATS=1` (renderCompute.cpp): every 10 s the direct dispatches per compute shader (hash
  as in the GPU op profiler's `cs:` keys), CP time each, workgroups, bindings, share repeating the same resources.
- `KYTY_TEXTURE_UPLOAD_STATS=1` (textureCache.cpp `UploadImage`): every 10 s uploads per guest range, and the
  textures uploaded more than once, with whether CPU or buffer writes made them dirty.

Menu (run 18/19, not the wide scene yet):
- 22,000 dispatches a second from ~41 shaders; one captured frame (`gpuops-1575.csv`) had 4,438 dispatches of
  3–10 µs GPU time each. The GPU is nearly idle; the cost is CP overhead per dispatch (5–25 µs).
- 1,489 of them are Kyty's own detile dispatches (`tiler.detile_image`, one per mip level, 797 of a single
  workgroup) for texture uploads during draw preparation. The game's top shader `cs:0xe2dac2006a9b042f`: 1,162 per
  frame, ~5 workgroups each, 8 µs CP each, issued in runs.
- Uploads: 582 per 10 s (1.2 GiB). Several render targets alias `0x1388420000` (256×512 fmt 7, 768×768,
  1920×1080 fmt 22 and fmt 13), each rebuilt ~6 times a second after buffer (compute) writes to that memory.
  The menu movie's R8 planes (2048×1024, 1024×512) are CPU-written ~2.4 times a second (expected).

Next: the same reports in the wide scene (`profile-hybrid.cmd b`), then decide between (a) batching or cheapening the
game's tiny dispatches and (b) avoiding rebuilds of aliased render-target memory.

## 2026-12-03 - Texture heap: crowd draws stop re-checking 1,024 textures (FPS up, user-confirmed)

**Cause** (Run B CP samples, `tools/cp_profile.py run-hybrid/kyty_gpu.dll <cp files> --focus PrepareTextureHeap
--focus CommitTextureHeap`; output in `work/scratch/cp-profile-pitching.txt` and `cp-profile-wide.txt`). The crowd
T# table has 1,024 usable textures. Every crowd/seat draw (~2,300 a second) visited all of them about four times:
validity check in prepare, LRU touch + bind mark, the same check in commit, and the layout transition plus a
1,024-entry descriptor comparison. Self time sat in `SlotVector<Image>::operator[]`, `TouchImage`, `try_get` and
`Image::Transit`, i.e. cache misses on 1,024 `Image` objects per pass. Prepare + commit were 13.1% + 12.2% of
CP samples pitching and 7.2% + 7.1% wide.

**Fix** (`engine/kyty-patches/0001`, textureHeap.cpp, image.h/.cpp, textureCache.cpp). A heap-only change counter,
`g_texture_heap_epoch`, advances only when an image some heap holds (`Image::texture_heap_member`) changes in a way
the validation reads: layout/access state (`Image::GetBarriers`), unregister/delete, replacement or expansion
(the three rebind-request sites, now regardless of binding), a depth association, CPU-dirty markings
(`NoteDirtySpan`, `MarkMaybeCpuDirty`, `MarkResidencyDirty`) and `MarkBufferModified`. After a full commit
that left every slot current, the heap stores the counter, the texture cache's GC tick and frame. While all three
hold, and no heap image is a target or storage image of the draw (`TextureHeapTargetConflict`, from
`m_bound_images`), the draw just binds the existing set. Kyty's own `ImageStateEpoch` could not serve: render
targets take a new content serial on nearly every draw. Residual (same as the old continuation-draw path): a
heap image replaced by a still-registered alias in the same draw that skipped the bind marks is caught by the next
GC tick or frame.

**Result.** Smoke/play session (`work/scratch/hybrid-run17/stderr-partial.log`, `KYTY_TEXTURE_HEAP_STATS=1`):
302,751 of 334,000 heap binds (90.6%) took the fast path, 909 resolutions, 10 sets written, no errors. The user
played it: FPS higher in both pitching and the wide view, crowd intact. Matched pace-log numbers (Run A, same
scenes) are still to take.

**Next lead (wide view):** ~37,000 compute dispatches a second (`DispatchOverlap`: 364–376k per 10 s), ~4,000 per
frame. `RenderExecutor::DispatchDirect` is 34% of wide CP samples: buffer rebinding 14% (`ObtainBuffer`, stream
reads), compute program lookup 6%, driver calls 6%. Find which programs issue them before changing anything.

## 2026-12-03 - Gameplay with `streamread` enabled

Both captures used `KYTY_CP_COMMIT=streamread`, confirmed by `KYTY_CP_COMMIT: parts 0x4` in stdout. The
launches set `DISABLE_VULKAN_OBS_CAPTURE=1` and `DISABLE_RTSS_LAYER=1`. Kyty's startup log confirmed the
OBS and RTSS hooks were absent. The earlier hooked launch at `work/scratch/profile-a-streamread-20261203-125017-022`
was excluded.

The timeline capture in `work/scratch/profile-a-streamread-20261203-125334-385` used pace logging and GPU
timestamps with both samplers and the attribution probes off. The player reported pitching around 12:54 and
the wide view around 12:56, so the scene windows below are approximate. The player said the wide view felt
about as slow as before.

| Timeline view and pace clock | Frames | Frame p50 / p95 (ms) | CP-to-ready p50 (ms) | GPU busy / starved p50 (ms) |
|---|---:|---:|---:|---:|
| Pitching, 75–104 s | 390 | 58.27 / 133.31 | 54.59 | 26.92 / 26.42 |
| Wide, 155–183 s | 282 | 99.59 / 133.39 | 92.35 | 22.59 / 65.06 |

The diagnostic capture in `work/scratch/profile-b-streamread-20261203-125728-903` added CP accounting,
`KYTY_STREAM_COPY_PROBE=1`, `KYTY_BINDING_MEMO_STATS=1` and the samplers. The built-in CP stack sampler
recorded windows 000–004 through about 50 s, then stopped after a stack-unwind fault (`0xc0000005`). The
game continued and exited normally. The two external 30 s samples, `threads-early-gameplay.txt` and
`threads-later-gameplay.txt`, and the buffer counters survived. The busiest thread used 23.2 s and 26.7 s
of CPU time in those samples. The camera for each diagnostic window is unconfirmed.

| Diagnostic window on pace clock | CP-to-ready p50 (ms) | GPU busy / starved p50 (ms) |
|---|---:|---:|
| Early gameplay, 110–139 s | 58.54 | 27.82 / 29.80 |
| Later gameplay, 197–226 s | 76.62 | 22.64 / 54.84 |

The GPU spent more time waiting for submissions in the later diagnostic window. Use `tools/pace_report.py`
with the archive directories and the pace-clock ranges above to reproduce the timings. A speedup estimate
still needs a matched `KYTY_CP_COMMIT=0` timeline capture with the same camera views and capture settings.

## 2026-12-03 - Compute dispatches drive the rise in wide-shot buffer rebinding

Evidence from `work/scratch/profile-b-20261203-120603-265`. `tools/pace_report.py` reproduces the comparison
with `--scene pitching 119 148 --scene wide 205 233`. Median CP-to-ready latency was 55.73 ms pitching and
108.35 ms wide. Median GPU busy time was 26.85 and 25.81 ms, respectively.

Summing `frames × wall ms/frame` across the `CpGaps` reports places two complete pitching windows at roughly
128–148 s and two wide windows at 208–228 s. `disp.rebind` rose from 2.87–2.94 to 14.97–15.86 ms/frame in those
windows. It includes compute image and local-memory bindings as well as buffers. Nearby `DispatchOverlap`
reports counted 149–164k direct dispatches per reporting window pitching and 371–376k wide. The two counters
use independent windows of about 10 s, so these counts show the change in workload volume.

The Run B CP stacks were symbolized with the profiled `kyty_gpu.dll` and its PDB using `llvm-symbolizer
--relative-address`. Each stack line's count contributes to every matching path below. The denominator is all
CP samples in the indicated windows, and nested rows can overlap.

| Path in the sample | Pitching, windows 012–013 (17,876) | Wide, windows 021–022 (18,335) |
|---|---:|---:|
| `RebindBuffers` | 2,158 (12.07%) | 3,238 (17.66%) |
| ↳ `DispatchDirect` (compute) | 1,377 (7.70%) | 2,594 (14.15%) |
| ↳ `ExecutePreparedDraw` (graphics) | 781 (4.37%) | 644 (3.51%) |
| `ObtainReadBindingMemo` entering `ObtainBufferNow` | 682 (3.82%) | 1,218 (6.64%) |
| Stream copy in `GuestBackingStore::TryReadBacking` | 380 (2.13%) | 816 (4.45%) |
| ↳ Locked `TryTransferBacking` | 260 (1.45%) | 652 (3.56%) |
| `SynchronizeBuffer` | 466 (2.61%) | 451 (2.46%) |

Compute accounted for 239 of the 380 stream-read samples pitching and 683 of the 816 wide. `RebindBuffers`
gets each shader buffer through `NativeStorageBuffer`. After a read memo miss, `ObtainBufferNow` can reserve
space in the stream ring for a read of up to 16 KiB whose tracked pages are CPU-dirty and GPU-clean. The
baseline backing read only tries its lock-free mapping cache for reads up to 256 bytes. The fallback takes
the backing mapping lock, validates the range, then looks up its mappings again to copy the bytes. That
fallback explains the biggest identified increase within the read path. The samples cannot tell how much
comes from more reads, larger reads, lookup work, or lock contention. Texture-heap preparation is a separate
pitching lead (13.13% pitching, 7.20% wide).

The existing `KYTY_CP_COMMIT=streamread` is available in this DLL for a single-variable gameplay test.
It copies fresh bytes from the backing alias, which stays mapped for the store's lifetime, into the same
stream reservation. Only the address translation is cached. The cached mapping must cover the full range.
Kyty checks its generation after copying and repeats the read under the mapping lock on a miss or a racing
remap. The ring commits the reservation only after a successful read. The existing Vulkan buffer-range memo
test passed with `KYTY_CP_COMMIT=0` and `KYTY_CP_COMMIT=streamread`, including the check for fresh bytes
after a write between two stream reads. The eight backing-transfer tests passed too.

For paired timings, use `run-hybrid\profile-hybrid.cmd a` with `KYTY_CP_COMMIT=0` and then with
`KYTY_CP_COMMIT=streamread` on the same DLL. Repeat in alternating order. Use warmed shaders and the same
pitching and wide scenes with both samplers off and capture hooks closed. The variant should print
`KYTY_CP_COMMIT: parts 0x4` in stdout. Use the scene windows from the pace log to compare frame p50 and p95.
In a separate attribution capture, `KYTY_STREAM_COPY_PROBE=1` records attempted read counts, sizes and cycles, and
`KYTY_BINDING_MEMO_STATS=1` records memo outcomes. `KYTY_BUFFER_LOOKUP_STATS` is compiled out of the hybrid
build.

## 2026-12-03 - Run B: buffer rebinding rises in the wide view

Session `profile-b-20261203-120603-265` under `run-hybrid/logs/` (the launcher also archives it after exit).
The player's camera cues started two 30 s external samples, `threads-pitching.txt` at pace time ~118 s and
`threads-wide.txt` at ~204 s. The frame timeline uses trimmed windows within those samples.

| Run B window | Frames | p50 / p95 frame (ms) | CP latency p50 (ms) | GPU busy / starved p50 (ms) |
|---|---:|---:|---:|---:|
| Pitching, 119–148 s | 434 | 66.35 / 83.47 | 55.73 | 26.85 / 29.72 |
| Wide, 205–233 s | 253 | 116.34 / 117.05 | 108.35 | 25.81 / 83.05 |

The busiest thread, which predominantly ran Kyty code, used 23.8 of 30 s CPU in pitching and 27.5 s wide.
In symbolized CP stack windows 012–013 (17,876 samples) and 021–022 (18,335 samples), respectively,
`RebindBuffers` appeared in 12.1% and 17.7% of samples. `PrepareTextureHeap` appeared in 13.1% and 7.2%;
`CommitTextureHeap` in 12.2% and 7.1%; `VirtualMemory::Protect` in 1.7% and 1.0%. These inclusive percentages
can overlap and are not exclusive times; they rank leads, not expected savings. GPU execution barely changed
with the wide view, but the GPU spent much longer waiting for submissions. The capture still had graphics
hooks loaded, and both profilers were active, so don't compare its FPS with Run A. Start by splitting out the
wide-view buffer rebind work (backing-store reads, refresh/upload, and cache hits) before changing buffer
reuse or protection. Keep texture-heap cost as a separate pitching lead.

## 2026-12-03 - Kyty hybrid: first Run A points to CPU-side work

Evidence: `work/scratch/profile-a-20261203-114719-730`. The original pace log was created at 11:47:22.851
local time. The user noted the title screen at 11:48 and pitching plus wide shots from 11:49. The capture
does not identify the exact camera changes, so the gameplay windows below are labeled by pace, not by camera.

| Pace clock (s) | Window | Frames | p50 / p95 frame (ms) | GPU busy / starved p50 (ms) |
|---|---|---:|---:|---:|
| 60–105 | Approximate title screen | 641 | 66.75 / 83.46 | 19.84 / 45.13 |
| 120–140 | Faster mixed gameplay | 319 | 50.27 / 116.57 | 27.47 / 24.12 |
| 180–190 | Slow gameplay | 64 | 133.41 / 244.76 | 38.19 / 92.45 |
| 240–250 | Slow gameplay | 77 | 116.49 / 166.61 | 25.72 / 83.48 |

In both slow windows the GPU spent much more time waiting for submissions than executing work. In the
heavier 10-second CP log windows, draw commits averaged 48–55 ms/frame and protection outside commits
another 10–15 ms/frame. Those stdout windows are not individually aligned to the table. The recorded
`donewait_us` is zero in these slices; this does not rule out other kinds of waits. RTSS and an OBS
capture hook were still injected, so this is a useful diagnostic capture, not a clean before/after baseline.
Next: capture separate camera windows with the overlay/capture hooks absent, then use Run B to attribute
the draw-commit and protection costs. No engine changes were made.

## 2026-12-03 - Kyty hybrid: FPS profiling ready for the first scene-matched run

`run-hybrid/profile-hybrid.cmd a|b` creates a separate log directory per session and archives it after exit.
`tools/pace_report.py` reports frame-time percentiles, flip/submit timing, GPU activity and per-thread waits
for selected scene windows. Both launcher modes and archive creation were checked with a stub executable, not
the game. The report passed its tests and read 35 one-minute fault-cost windows from
`work/scratch/hybrid-user2/stdout.log`: p50 5.72 and p95 19.66 ms/frame for the approximate combined
handler/protect/unprotect cost. These are percentiles of window averages across mixed scenes, can include
overlap, and do not show time on the critical path. No optimization or gameplay FPS result yet.

## 2026-12-03 — Kyty hybrid: crowd and seats missing → bindless texture heap (`work/scratch/hybrid-user2`)

The fly-ball fix held in the user's test. The crowd and the stadium seats were not drawn at all. Their pixel
shaders (`0xcf88ed5aa7622975`, `0x08c919116f8d9bb3`, dumps in `work/scratch/shaderdump`) pick the texture per
wave: a flat vertex attribute holds a packed 16-bit texture index, `V_READFIRSTLANE` takes one lane's, and
`S_BUFFER_LOAD_DWORDX8` reads T# number `key` from a table through the V# at `s[28:31]` (sampler at `s28+96`).
The table has 1,024 entries and more than 255 distinct T#s: a bindless texture heap. Kyty only knew indirect
tables keyed by a material record (it enumerates every T# a draw can reach into its own binding, at most 64), so
it skipped both shaders, and every crowd and seat draw with them.

Kyty now has a real texture heap (`refs/kyty-int21`, `KYTY_TEXTURE_HEAP`, default on, `=0` off):

- Recompiler: such a read (no material record behind the key) becomes a whole-table indirect image
  (`IndirectDescriptor::WholeTable`). The SPIR-V samples `heap[min(key, 1023)]` from descriptor set 1, binding 0,
  an array of 1,024 sampled images (non-uniform indexing). The image's own specialization is fixed (2D, float,
  no conversion), so every heap slot is a self-contained view with its T#'s swizzle.
- Renderer (`pipeline/textureHeap.cpp`): a pipeline whose program samples a heap gets a layout with set 1.
  MLB writes the table anew every frame at another address with the same T#s, so heaps are found by the XXH3
  digest of the table bytes (hashed in place each draw), not by address. A new heap's usable 2D T#s are resolved
  through the texture cache like any binding, and again when an image is replaced or due for a refresh. The
  commit transitions the images, writes a new set only when a view or layout changed, and binds it as set 1;
  replaced sets are freed once the GPU is done with them. Unusable entries (not a 2D float format, invalid) and
  empty slots hold a null texture.
- `stderr` prints the first heap once (`TextureHeap: first heap, T# table at …, N usable 2D textures`);
  `KYTY_TEXTURE_HEAP_STATS=1` prints counters every 2,000 binds.

Smoke runs: run 15 (heaps keyed by address) reached the tutorial game, pitches thrown, no error, but wrote
30,170 sets in 260,000 binds (a new table address every frame). Run 16 (keyed by content): 280,000 binds,
3 distinct tables, 9 sets written, 334 resolutions, no error, gameplay reached. About 2,300 heap binds a second
in the game; each hashes the 32 KiB table, checks and transitions its 1,024 images. The user confirmed in the
game that the crowd and the seats show. The per-draw cost is not measured yet (`docs/fps-measurement-plan.md`).

The recompiler change invalidates the program cache: the first start after it recompiles every shader once.

## 2026-12-03 — Kyty hybrid: tutorial game at 20–25 FPS, crash on a fly ball (`work/scratch/hybrid-user1`)

The user's run went past the menu into the automatic tutorial game and pitched at 20–25 FPS, then ended on a fly
ball. Two separate things were in the logs:

- **A false FATAL report at 45 s.** Kyty's hang watchdog fired on a 6 s shader compile at the menu and walked every
  thread's stack (`hangWatchdog.cpp` `Unwind`, `RtlVirtualUnwind` inside `__try`). A walk through a guest frame
  read `0x2000000008`; AnyPS5's vectored `ReportCrash` sees every access violation before any `__except` and
  printed FATAL (`ntdll!RtlpUnwindPrologue`, watchdog thread 12832, its frame ~0x34000 bytes of arrays), but
  Kyty's `__except` caught the fault and the game ran nine more minutes. `play-hybrid.cmd` now sets
  `KYTY_HANG_WATCHDOG=0`. Side effect to remember: after such a report AnyPS5's `reported` flag is set, so a
  later real fault on another thread sleeps instead of reporting.
- **The real crash** is a Kyty assertion at the end of `anyps5.log`: `image.cpp:752` in
  `Image::CopyImageWithBuffer`, the fallback of `TextureCache::CopyImage`. Two views of the same memory with
  different bytes per texel block (or one block-compressed) reached it; it copies texel for texel and exits on
  such a pair. Fix in `refs/kyty-int21` `textureCache.cpp`: such copies (`CopiesTexelForTexel` false) move the
  source's pixels into guest memory (`MaterializeOwnedBytes`) and mark the destination buffer-modified, so its
  next refresh reads them back in its own layout; `SyncAliasFromOwner` takes its existing partial-owner path for
  them. The first 8 such copies print `TextureCache: … goes through guest memory` with both formats. Smoke run 9
  (`work/scratch/hybrid-run9`) reaches the menu with the new `kyty_gpu.dll`; the fly ball itself needs the user.

## 2026-12-03 — Kyty hybrid: bake in 15 s, main menu at 53 s (hybrid runs 3–8)

**Setup.** `run-hybrid/`: the same eboot relinked with `--frame-red-zone` (`work/scratch/tools/relink_hybrid.sh`),
AnyPS5 for CPU and system services, Kyty int21 (`kyty_gpu.dll`) for AGC/VideoOut through forwarder shims, patch
0002 (`APS5_GPU_ENGINE=kyty`). Run 8 (`KYTY_LABEL_MODE=split`): Lineup intro 38 s, `PM_Main_Alternate` 53 s, so
the bake takes **15 s** (AnyPS5's renderer: ~3 min, run 44). The picture stands still during it (Kyty watchdog:
no flip or submission for 15 s at 37–52 s), then the menu comes.

**Crash fixed: Windows exception frames over the System V red zone.** Runs 3–7 crashed ~10–30 s after the
Lineup intro at `0x2174b1d` (crowd render job `0x2174940`, "Crowd Render CPU" in `0x214a0b0`), reading
`[0 + idx*4]`. The job keeps the counts-array pointer at `[rsp-0x30]`, below RSP. Its output arrays live in
GPU-visible direct memory that Kyty write-protects, so its stores fault into Kyty's handler, and Windows writes
the exception frame below RSP, over that slot. Same registers in every run; the frame variables (run 7,
`APS5_CRASH_STACK_BYTES=0x2000`) held a valid pointer. `--frame-red-zone` fixes it (run 8). AnyPS5's own renderer
avoids faults on guest stores, which is why `run/` never showed it; any future write-protection there would.

**Ruled out.** Label timing (`KYTY_LABEL_MODE=split`, run 4: same crash); file reads refused with
ERROR_NOACCESS into protected pages (staged-read fallback, run 5: never triggered, dropped). The stadium block is
mapped twice on purpose: phys `0x2c4a00000` at `0x1680000000` and at the reserved slot `0x1080000000` (run 6).

## 2026-12-02 — "Lineup intro" = the stadium's first lighting bake, run blocking (runs 25–44)

**What it is.** The same lighting manager as Fastball's walk-up freeze (`refs/fastball/docs/walkup-freeze.md`),
found in the 01.018.000 eboot by its flag values: the bake flags live at `+0xb9c` (Switch `+0xd3c`).
- `0x17ed1xx..0x17ed3e6` is the bake request (Switch `f_70012d1e04`): quick buffer swap through `+0xb98`, force flag
  in `r14b`, `mov dword [rbx+0xb9c], 0xef01` at `0x17ed3a0` (blocking bake); `0xec01` (background bake) at
  `0x17ed4f6` and `0x17ed5cd`.
- The runner (Switch `f_70012e0150`): at `0x17fe78a` `cmp dword [rbx+0x288], 0 ; jne ; or byte [rbx+0xb9d], 2`
  sets bit 9 for a scene's first bake (same `+0x288` as on Switch), and `0x17fed80` `test byte [r14+0xb9d], 2 ;
  jne 0x17fe3e2` loops back through every step in one frame.
- Each step is one heavy graphics submission (run 24: serials 1890/1892/1894/1896, 4–10 s of GPU each). The work is
  compute shader `0x14ad03de00`: 8 outer × 2 × 16 inner iterations per thread (constant buffer `+0x10` = 8,
  `+0x18` = 16, read from the captured request, run 41), ~870 small dispatches per step.

**Ruled out as the main cost** (lineup dispatches per 10 s, normal ≈ 1,800–2,200):
- PCIe: run 39 (`APS5_DIAG_SCRATCH_WRITES=14ad03de00`, every written region in VRAM scratch, no copies) ≈ 2,000–2,300;
  run 40 (`APS5_DIAG_SCRATCH_READS=1` too) ≈ 1,400–2,300. Regaliant's VRAM "homes" cannot help.
- Exact float emulation: run 43 (`APS5_FAST_F32=1`) ≈ 900–3,500 (noisy, no clear gain).
- Overlap: the title puts `CS_PARTIAL_FLUSH` + `ACQUIRE_MEM` and draws after every ~14 dispatches (run 36,
  `APS5_TRACE_OVERLAP_PROGRAM`); patch-0002 work already runs those 13–14 together.
- Nsight GPU Trace (MCP `nsight`) hangs on collection with this process (twice); counters need the driver's
  "allow all users" setting.

**It ends (run 44, ~6 min run).** Presents stop at 28 s; after ~20 ten-second dispatch reports (≈ 3 min of
bake) the game enters `PM_Main_Alternate` and `BootFlowConfig`, then aborts on a new problem:
`AGC graphics: alpha-to-coverage into a component-swapped or packed MRT0 target is unsupported`
(`[videoout] presentation failed`, std::runtime_error, SIGABRT). A pad event (buttons 0x8000) was logged at 34 s.

**Left:** the translated shader itself is ~20–40× slower than the PS5 per step (2.6k guest instructions → 184k
SPIR-V words, 255 registers, ~1 warp per SM for a 21-group dispatch).

## 2026-12-02 — "Lineup intro" freeze: hundreds of serialized slow dispatches (open, cause found)

**Cause (runs 20–24).** Not a hang: the GPU is crawling through batches of compute shader `0x14ad03de00`.
- `APS5_PROFILE_GPU=1` (run 21): from ~35 s the GPU spends 5.6 of every 10 s in `0x14ad03de00` (~1000 dispatches,
  ~4–5.5 ms each), plus ~3.7 s in `staging-in`/`staging-out` copies (~20 GiB each way per 10 s, ~9 MiB per dispatch,
  at PCIe speed). Zero presents. The main thread sits in DrawSync waiting for those submissions.
- `APS5_DUMP_SUBMITS` (run 24, decoded by hand): the batches are serials 1890/1892/1894/1896 at 44/52/62/66 s with
  624/816/528/816 dispatches of the shader. Between two of them there is **only a `SET_SH_REG` of 14 user-data
  registers**: the title leaves them unordered so the hardware runs them side by side. One batch is ~16k
  workgroups (mean 21 per dispatch, 192 dispatches of one group).
- AnyPS5 records a leading and trailing barrier around every dispatch on the graphics queue, so they run one at a
  time. Its dispatch overlap (`80ff4017ee`) only runs on compute rings (`submission.queue != 0` in
  `PacketExecution.cpp`), and even there it refuses address-based/BDA builds and dispatches writing ranges the run
  already writes. This shader is both (it reads its SRT through `s12/s13` and writes the same big buffers every
  dispatch), so enabling the gate on queue 0 alone would not join it. The disjointness rule exists because each
  dispatch copies its whole staged window back.
- One wave is slow too: the inner loops run 16 iterations (constant buffer +0x18, all dispatches) and the outer one
  ≤ 8, ~93k guest instructions per wave in ~5 ms (~100 cycles per guest instruction; estimated 25–30× a PS5).
  `APS5_PIPELINE_STATS=1` (run 23): 255 registers, 312 KB binary, no spills (the `Local Memory Size` of every NVIDIA
  compute pipeline reads 2^36 + spill bytes; this one has 0). The SPIR-V is 184k words, mostly exec-mask selects.
  Shape suggests a runtime texture block encoder (outer loop of mips 8…1, inner 4x4 = 16 texels).
- Ruled out: compile stalls (warm NVIDIA cache: 2–5 ms per big pipeline, run 20), the staging shadow budget
  (`APS5_STAGING_SHADOW_MAX_MIB=1536` cut refusals 5767 → 57 but not the time, run 22), loop bounds.

**Fix direction.** Run a title-unordered stretch of dispatches as one overlap run on the graphics queue too, staging
each guest region once for the run and copying it back once at its end, so disjointness is the title's promise
(as on the hardware) rather than something the driver must prove. Estimated batch time ~0.5 s instead of ~5.4 s.
Making one wave faster needs a GPU profiler (Nsight Graphics) first.

### Earlier findings (runs 6–19)

**Symptom.** About 25–36 s after launch the picture freezes for good (the user sees it too). Earlier loading looks
slow on a first run because every shader is compiled then; a second run reads them from `run/shader_cache`
(run 5: 839 cache hits, 0 misses) and that part is fast.

**Measured.**
- Presents stop (run 6/8 `videoout.jsonl`: last present ~frame 1100–1500), GPU utilization goes to **100 % and
  stays there**, the process CPU drops to ~0.4 core (run 8 `load.txt`). So it is a GPU job that never finishes,
  not a CPU deadlock or file loading.
- Thread dump during the freeze (run 7 `stacks.txt`, cdb non-invasive): `qworker 0x0` waits in the NVIDIA Vulkan
  driver for GPU work; every game thread is parked on a condition; only `NCA::PumpThread` runs.
- The game log's last screen line is `ATT_SCREEN: Lineup intro.`
- Ordered dispatch log (run 9, `APS5_TRACE_DISPATCH_IO=1 APS5_LOG_SYNC=1`): the last submission (2340) is 255
  dispatches of compute shader **`0x14ad03de00`**, a shader used nowhere before that submission. Sizes vary
  (1–101 groups); it samples a 1024x512 f170 and a 256x256 f175 texture and a 1024x1024 f69 surface that reads as
  all zero (`nz=0.00`).
- Its IR (run 10, `ir_final.txt`, `spirv-0-14ad03de00.spv`, `shader_14ad03de00.req`) has no atomics, an outer loop
  (pc 0xb14–0x2300, `for i < N`, N = constant buffer word at +0x10) and two inner loops (pc 0x1794–0x1e4c and
  0x1e58–0x22e8). In the dispatches checked (run 11, `APS5_TRACE_DISPATCH_IO=2`) N is 8, 6, 5, 4, 3, 2: sane.

- Skipping `0x14ad03de00` and 17 other new shaders (run 13, `APS5_SKIP_SHADER_FILE`) moved the stall: the queue
  worker then sat for minutes in NVIDIA's compiler (`nvgpucomp64`) under `CreateComputePipeline` (run 18) on a
  cold driver cache. With the cache warm that compile takes milliseconds (run 20).

## 2026-12-02 — fixed

- **Missing `FRONTEND/` in `run/app0`** → nlohmann JSON `abort()` while loading `FRONTEND/Equipment/MlbEquipment.json`
  (run 1). `tools/make_run.py` now junctions every top-level dump folder it does not copy or rebuild.
- **Texture view past MAX_MIP** → AnyPS5 refused a 1x1 R32G32B32A32_UINT 2D-array T# viewing level 9 of a 1-level
  surface and the process aborted (run 2/3). Patch `engine/anyps5-patches/0001-fix-agc-mip-view-past-max-mip.patch`:
  a view whose levels all have the size of the surface's last level reads that level; errors now print the T# words.
  KytyPS5 binds such views as null.

## Tools added

- `tools/apply_patches.sh` applies the AnyPS5 patch queue in order, skipping patches already applied.
- `tools/symbolize_cdb.py` names AnyPS5 library frames of a cdb dump through the export table and `nm`. Only global
  symbols exist, so a frame inside a static function can get a wrong neighbour name: treat its output as a hint.
- Freeze toolkit: `APS5_VIDEOOUT_TELEMETRY_DIR` (present timeline), `APS5_TRACE_WAITS=1`, `APS5_TRACE_SUMMARY_EVERY`,
  `APS5_TRACE_DISPATCH_IO=1|2` with `APS5_LOG_SYNC=1`, `APS5_DUMP_IR`/`APS5_DUMP_SPIRV`/`APS5_DUMP_SHADERS=<hex>` (IR
  only on a compile: move `run/shader_cache` aside for that run), and
  `cdb -y C:\fbx\run\libs -pv -p <pid> -c "~*kn 40;q"` for thread stacks.
- `ANYPS5_LOG_FILE` appends: delete the old log before a run.
- GPU cost: `APS5_PROFILE_GPU=1` prints `[gputime]` every 10 s (GPU ms by guest program and by command class);
  `APS5_PROFILE_DRAW=1` adds driver phase times, `[buffers] staging` (shadow refusals) and pipeline build times;
  `APS5_PIPELINE_STATS=1` prints NVIDIA's registers/binary size per pipeline (changes the pipeline cache key).
- `APS5_DUMP_SUBMITS=<dir>` saves every PM4 submission (`index.txt` + `submission_N.bin`); type-3 headers decode
  as opcode `(h>>8)&0xff`, length `((h>>16)&0x3fff)+2`. Compute programs are set by `SET_SH_REG_INDIRECT` (0x63),
  so find a shader's dispatches by their user-data registers (`SET_SH_REG` offset 0x240+).
- `tools/symbolize_cdb.py` maps `lib!NID+off` through the Export Address Table (objdump's name-table number is the
  hint, not an address). `agc_compute_pipeline_replay` builds, but needs the `unpatched/` libraries and refuses to
  run without `ANYPS5_ENABLE_SPIRV_TOOLS=ON`.
