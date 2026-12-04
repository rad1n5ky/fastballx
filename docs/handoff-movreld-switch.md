# Handoff: the heavy compute shader (V_MOVRELD write switch), 2026-12-03

## Why

After the walk-up fix, the next biggest frame cost is the GPU (about 19 ms of work per gameplay frame, the GPU busy
almost the whole frame). The GPU op captures of `work/scratch/hybrid-run74-profile/gpuops/` (current build, 1080p)
show one compute shader, **`cs:0x17052baf522a6f1b`**, at about **10.7 ms per frame**: 24 dispatches a frame, each
18 workgroups of 64 threads (one wave64), about 0.44 ms each, chained with a tiny shader `cs:0xc453f32c96863e8b`
and barriers between them. It takes 20-30 % of every gameplay capture.

## Cause (found)

- Extracted from the program cache without a run: `py -3 -I tools/progcache.py extract 17052baf522a6f1b
  work/scratch/shader-17052baf` (new tool, reads `run-hybrid/_PipelineCache/PPSA30630.programs.bin`). 5,824 guest
  words become 800,483 SPIR-V words.
- Offline recompile with Kyty's corpus tool (static key of the dispatch: `KYTY_CORPUS_CS="64,1,1,1,0,14,1,0,0,14"`):
  `work/kyty-build/shader_recompiler_compute_tests.exe --corpus-spirv-stats mlb_cs_17052baf522a6f1b.bin out.spvasm`
  (add `KYTY_CORPUS_DUMP_IR=1 KYTY_DUMP_STDOUT=1` for the guest disassembly; saved as
  `work/scratch/shader-17052baf/guest.rdna2.txt`).
- The shader keeps small `float3` arrays in VGPRs (`v0..`, `v24..`, `v72..`, index `M0 = i*3`) and uses 162
  `V_MOVRELS_B32` (reads) and 21 `V_MOVRELD_B32` (writes), mostly inside waterfall loops (one pass per distinct
  per-lane index, up to ~16).
- `Translator::V_MOVRELD_B32` (`refs/kyty-int21/src/graphics/shader/recompiler/frontend/translate/Control.cpp`)
  emits, per write, `select(exec && M0 == k, value, v[base+k])` for **every register up to the program's highest
  VGPR** (132 links for base v24). The read and write chains together dominate the IR. Reads
  are already turned into an `OpSwitch` on `M0/16` + up to 16 selects by `KYTY_MOVREL_SWITCH`; writes were not.
- Only 36 warps run on the whole GPU, so time = how fast one wave runs (instruction count), not occupancy.

## Implemented write switch

New codegen switch `KYTY_MOVREL_WRITE_SWITCH` (default on, `=0` off), in `refs/kyty-int21`:

- `src/graphics/shader/recompiler/CodegenOptions.h` / `.cpp`: field `movrel_write_switch` + env read.
- `CodegenFingerprint.cpp` includes the write switch when both MOVREL switches are enabled.
  The 112-byte size assertion passes. The changed codegen version triggers a cold shader cache on first use.
- `backend/spirv/spirvEmitterInternal.h`: state `indexed_write_groups`, `indexed_write_members`,
  `indexed_write_skipped`.
- `backend/spirv/spirvEmitterProgram.cpp`:
  - `IndexedWriteLink`, `IndexCompareOf`, `IndexedWriteLinkOf`, `FindIndexedWrites` (before
    `FindIndexedSelects`, which calls it at its end): groups write links per block in program order by
    (exec, index, value); a link joins an open group only if its `old` operand is defined before the group's first
    link and its constant is new to the group; groups of 16+ links convert.
  - `EmitIndexedWrite` (before `EmitDirectInstruction`): at the first link emits
    `switch(index>>4) { case b: switch(exec ? index&15 : 16) { case k: r_k = value } }` with inner-merge
    and outer-merge phis (all phis first, then `ctx.Define` of every link), and skips the other links and their
    unused conditions/compares.
  - `EmitDirectInstruction`: calls `EmitIndexedWrite` for `SelectU32`, `LogicalAnd`, `IEqual32`.

## Verification

The offline corpus run produced the following counts for the same shader and dispatch key.
Both modules passed Vulkan 1.2 SPIR-V validation. Disassemblies are in
`work/scratch/shader-17052baf/movreld-{off,on}.spvasm`.

| SPIR-V measure | Switch off | Switch on |
|---|---:|---:|
| Selects | 49,278 | 44,142 |
| Integer equality tests | 45,518 | 40,340 |
| Logical ANDs | 5,750 | 572 |
| Switches | 324 | 720 |
| Phi instructions | 6,020 | 16,376 |
| Function instructions | 148,298 | 156,290 |
| Module words | 781,292 | 1,039,372 |

The switch eliminates most of the write predicate chains. The read chains still contribute tens
of thousands of selects. The extra branches and phi inputs increased module size by 33%.

`shader_recompiler_compute_tests --movrel-only` passed both the existing relative-move cases and
a wave64 GPU readback with the write switch on and off. It checks every lane of 33 registers
at offsets 0, 15, 16, 32, 33 and 255. The shader CFG, scalar provenance and program-cache
tests passed. The rebuilt DLL is installed in `run-hybrid/`, and the refreshed Kyty patch
applies to a clean checkout of the pinned base.

Smoke run `work/scratch/hybrid-run79/` reached the main menu at 44 s, logged
`ATT_SCREEN: Gameplay_ready` and ran until the planned stop 60 s after the menu.
The target shader extracted from that run's program cache has 720 switches and 44,108
selects, versus 324 and 49,244 in the previous runtime cache. Both runtime and corpus
comparisons show exactly 5,136 fewer selects.

## Remaining gameplay measurements

1. Play the same 1080p tutorial pitching scene with `run-hybrid\profile-hybrid.cmd b`. Compare
   per-dispatch `delta_ns` for `cs:0x17052baf522a6f1b`. Run 74 has 84 samples across four
   captures, with median 0.444 ms and p95 0.490 ms. Three captures contain all 24 dispatches.
2. Repeat the scene with `run-hybrid\profile-hybrid.cmd a` for GPU busy time per frame
   (run 77 median 18.8 ms) and median/p95 frame times. Each launcher archives its session in
   `work/scratch/profile-*` on exit. For a same-build control, set
   `KYTY_MOVREL_WRITE_SWITCH=0` before launching and allow the shader cache to warm in both runs.

## Next ideas after this

- Reads: done 2026-12-04, `KYTY_MOVREL_READ_CASES` (see the port-notes entry of that date): selects of the
  shader 44,142 -> 4,182.
- `KYTY_WAVE64_WARPS=1` (off by default, global): runs a one-wave wave64 workgroup as two 32-wide warps, one lane
  per thread instead of two; could halve this shader again. A/B it separately (it changes the codegen fingerprint).
- Then the command thread (~17 ms of work per frame: draw commit 7 ms, `disp.rebind` 2.4, `protect` 2.1).
