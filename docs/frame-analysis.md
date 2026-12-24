# Where a heavy frame goes, and which rework is worth building

2026-12-23. The whole port, CPU and GPU, measured on the player's December 22 captures and on the two recorded
close-ups (`rec-20261222-121106`, two batters; `-121127`, one batter). GPU detail comes from Nsight GPU Traces,
which run at the 1410 MHz base clock: their milliseconds are ~1.4 x the game's, the shares hold.

## How a frame flows

1. The game (its own code, native) builds ~54 command submissions and hands them over in one burst.
2. The command thread (CP) translates them in order: registers, programs, resources, one Vulkan command per draw or
   dispatch. Helpers prepare draws ahead (draw-prep workers), read packets ahead (sequencer) and record (recorder).
3. The GPU runs the result on one queue. With `KYTY_EOP_AHEAD` the game starts its next frame while the GPU still
   works, so a frame lasts as long as the slowest of the three: game, CP or GPU.

## The two walls

| Scene | Frame | CP | GPU | Limit |
|---|---:|---:|---:|---|
| Close-ups, batter between pitches (cap-20261222-121137) | 19.3 ms | 8.4 busy, 10.9 idle | 17.6 | GPU |
| Wide shots, many players (cap-20261222-012753, before the PGO retrain) | 26+ | 26 | 15.4 | CP |

No single fix covers both. The console draws the same scenes in 16.7 ms at up to 4K, so on the GPU side resolution
is not the reason: going from 4K to 1080p in December only cut heavy frames from 29.2 to 17.1 ms, which leaves ~13 ms
that do not depend on it (geometry, compute, memory, synchronization).

## GPU: what holds it up

Share of the GPU's busy time by what limits it (two batters):

| Limit | Share | Main users |
|---|---:|---|
| Shader arithmetic | 42 % | crowd, skin, hair shading |
| L2 cache | 19.5 % | hair simulation (73 % of its time), table updates |
| Nothing above 20 %: waiting | 18 % | cloth (24 dependent steps), ends of small jobs |
| Geometry | 11 % | hair (three passes of ~5 M triangles), crowd |
| Video memory | 7 % | |

22 % of the busy time the shader cores hold fewer than 4 of 64 possible warps each.

## The root cause found: shaders reached memory word by word

The PS5's compiler emits "read this 16-byte record" as one instruction. The translator turned each one into up to
four separate 4-byte accesses, each with its own address calculation, range check and branch. NVIDIA's caches serve
requests, not bytes, and writes go through to L2 one by one. That is why memory-heavy shaders sat on L2 although they
move little data.

`KYTY_WIDE_ACCESS` (Kyty 0038) keeps records whole: one check, then one 16-byte access, 8-byte pairs, or a pair and a
single word for 12-byte records. 94 % of the recordings' record accesses take such a shape; the others keep the old
path. Frame: **26.6 -> 24.5 ms and 22.6 -> 20.8 ms** (release build, alternating replays). Hair simulation 7.4 -> 6.3,
crowd draws 2.6 -> 2.1 ms.

## Ranked: what is left

| # | Rework | Measured ceiling | Helps | State |
|---|---|---|---|---|
| 1 | **Constants through the GPU's constant path.** Table mode reads each shader constant through a 64-bit pointer with its own check: 1,299 loads in the skin shader, 1,608 in the hair shader. On the PS5 a constant is read once per wave. | -1.0 to -1.2 ms on top of 0038, wide shot -1.1 ms | all | **done** 2026-12-23: `KYTY_TABLE_BUFFERS=0`; the tables no longer save command-thread time |
| 2 | **Commits on several threads behind the CP** (`parallel-commit.md`, step 3.3) | model 24.5 -> ~15 ms; ~1.5-2 ms realistic with what was built so far | wide shots | groundwork built; the synchronous versions were slower |
| 3 | **Cost of switching pipelines on small draws:** ~400 draws a frame of ~75 triangles cost ~5 µs each, half that when the pipeline stays | ~1-2 ms | all | cause not known |
| 4 | **Cloth's 24 dependent steps** | ~2.8-3.5 ms if hidden behind other work | close-ups | the compute-queue version lost the device; needs input tracking first |
| 4b | **Shared memory each cloth group reserves** (40 KB: too few groups run at once) | -0.6 ms | two-batter close-up | **done** 2026-12-23: 25 KB, frame 22.71 -> 22.17 ms (Kyty 0042). The hair programs ask for none (the driver spills 5.4 KB there); not their limit |
| 4c | **The hair simulation's scattered small writes** | -0.7 ms (edited by hand) | close-ups | **done** 2026-12-23: gathered and written side by side, 23.37 -> 22.78 and 20.09 -> 19.74 ms (Kyty 0046) |
| 4d | **Shading hair that does not show** (8.7 M vertices for ~20,000 pixels) | -2.35 / -1.5 ms (the draws left out) | close-ups | **done** 2026-12-23: only the triangles that show, 22.80 -> 21.44 and 19.67 -> 18.99 ms (Kyty 0047) |
| 4e | **The fixed vertex path of hair strips** (2 x 8 M triangles, most of them too thin or hidden) | ~1 ms guessed | close-ups | **done** 2026-12-23: mesh programs that leave out what touches no sample, 21.40 -> 20.80 and 18.85 -> 18.39 ms (Kyty 0050) |
| 5 | **Hazard index of the dispatch groups** (FINDINGS) | ~1.3 ms CP | wide shots | **done** 2026-12-23: bucket index, flat GPU-write times and other hidden overheads, CP 15.5 -> 14.0 ms (Kyty 0040) |
| 5b | **Morph jobs as runs** (~5,350 a frame, each its own command) | ~1.25 ms CP | wide shots | **done** 2026-12-23: one command per run, CP 14.2 -> 13.3 ms (Kyty 0041) |

### What each part of a close-up can give at most (2026-12-23, after Kyty 0047)

One replay each with the part's programs left out (`KYTY_LEAVE_OUT`), against 21.45 ms (two batters) and 19.0 ms (one
batter). These are ceilings: the part is missing from the picture. 60 fps needs -4.8 and -2.3 ms.

| Part | Programs | Two batters | One batter |
|---|---|---|---|
| Hair, depth and colour | | 2.0 ms | 1.5 ms |
| Skin and field shading | `vs:0d15e3c8`, `vs:91478a4c` with `ps:3e3a3b17` | 1.8 ms | 1.9 ms |
| Crowd | `vs:7cb55c88`, `vs:0072a562` | 1.2 ms | 1.6 ms |
| Hair in the shadow map | `vs:fb5e5d39` | 1.2 ms | 0.9 ms |
| Character parts | `f36bde84`, `57450dfb`, `09908148` | 0.9 ms | 0.5 ms |
| Morphs | | 0.75 ms | 0 |
| ~100 small cull + 256x512 depth draw cycles | `05d38a22`, `e8ccd810`, `b48c8d3d` | 0.5 ms | 0.5 ms |
| Crowd in the shadow map | | 0.4 ms | 0.75 ms |
| Full-screen pass | `e80c8536` | 0.4 ms | 0.5 ms |
| Decals | | 0.35 ms | 0.5 ms |

- The small cycles looked like 2 ms in the per-operation times. Those count waiting that overlaps in a normal frame, so
  take a ceiling this way before building anything. In the wide shot they are up to 0.7 ms.
- Cloth, skinning and the hair simulation cannot be left out: what reads their results breaks or gets slower.
- The skin shader runs about once per pixel, so its cost is its arithmetic, not hidden shading.

### The frame as a whole (2026-12-24, after Kyty 0050)

GPU busy time of two batters with whole kinds of work left out:

| Left out | GPU busy |
|---|---:|
| nothing | 19.2 ms |
| pixel shading | 13.7 ms |
| all draws | 10.1-10.4 ms (~8 ms of it compute, the rest image uploads that only appear then) |
| everything | 0.3 ms |

- **Compute alone** (no draws): hair 4.0 ms, cloth 2.1, skinning 1.1. The longest chain of dispatches that truly depend
  on each other takes ~1.4 ms.
- **The shader cores are mostly idle during it.** Nsight: under 2 % of the warps in use for 19 % of the frame, under 10 %
  for 43 %; waiting for idle takes a third of the time. Clock, memory, power and PCIe are not the limit.
- **The next frame's preparation cannot run beside this frame's drawing** on the compute queue: nearly all it writes is
  memory the previous frame still reads until 0.8-0.92 of its time, and the cloth's collision grids need small draws in
  between, which that queue cannot do.
- **Packing the preparation tighter** (list scheduling with real dependencies): ~1.4 ms at best, complex.
- **Fewer submissions:** done, -0.9 to -1.7 ms (Kyty 0051, port notes).

## Measured and not worth building

- **Image creation flags and the driver's bounds checks:** no effect on the RTX 3060 Ti (FINDINGS "Dropped").
- **Relaxing the shaders' float rules:** at most 0.2 ms, and it breaks eyes, sleeves and hair (FINDINGS "Dropped").

- **The crowd as mesh programs:** same picture, 0.3 ms slower. Its own vertex program is the cost, ~6 M runs a frame,
  not the fixed path that held the hair back (FINDINGS "Dropped").
- **The "does this lane run" test in every vertex program:** removing it halves the branches and gives 0.1 ms in one
  scene, nothing in the others (FINDINGS "Dropped").
- **Hair on the asynchronous compute queue:** correct results, 18 of 115 ms of true overlap, and 0.5-1.0 ms *slower*
  (26.4-26.9 -> 27.1-27.9 ms). Hair waits on memory and so do the shadow draws it overlaps with; and each frame's
  first piece waits for the skinning on the graphics queue.
- Crowd depth pass, a GPU mirror for read bindings, plans for repeated draw groups, more
  draw-prep workers or shorter spins: see FINDINGS "Dropped" and `command-processor-rework.md`.
