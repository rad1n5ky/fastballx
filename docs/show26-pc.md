# show26-pc compared with FastballX (2026-12-15)

[show26-pc](https://github.com/ChronoRixun/show26-pc) by ChronoRixun is another Windows port of the same game and
version (`PPSA30630`, 01.018.000). Release 0.1.14 is stable, 0.1.15-beta.6 came out on 2026-12-15, and the first
release was on 2026-12-01. It plays Exhibition, Road to the Show, Franchise and the single-player Diamond Dynasty
modes, using a local server that answers in place of the publisher's online services.

Local checkouts (not tracked, untrusted code, read only):

- `refs/show26-pc` (commit `b6ff991`): only the setup and play scripts (`tools/`), the Diamond Dynasty server
  (`server/`) and the runtime patch manifests (`anykyty/patches/`). There is no runtime code.
- `refs/anykyty` (simnJS/AnyPS5, branch `AnyKyty`, commit `f9abd747eb`, blobless clone): the public runtime.
  The Show 26 changes live on a branch called "AnyKyty-26", which is published only in the release asset
  `show26-source-<version>.zip` (320 MB). We have not downloaded it.

## How it is built

| | FastballX | show26-pc |
|---|---|---|
| CPU side | AnyPS5 `fc294cb` plus our queue; the eboot is relinked | AnyKyty: AnyPS5 plus Kyty, maintained by simnJS; the eboot is relinked the same way |
| GPU side | Kyty as a separate `kyty_gpu.dll`, reached through three forwarder shims by NID | The Kyty core compiled into the runtime (a clang sub-build linked into the GCC build, no shims); AnyPS5's own GPU path removed |
| Kyty line | Jetsku int21 (tag of 2026-10-24) + AstroHybrid's 97 patches + our 14 | KytyPS5/KytyPS5 `main`, imported 2026-11-17 with comments stripped; later upstream fixes cherry-picked one by one (`docs/dev/THIRD_PARTY_KYTY.md`) |
| Licence | GPL-2.0 (Kyty) | GPL-2.0 (AnyKyty), MIT for the scripts and server. Code can move between the two Kyty lines |
| Render size | Game patch: the render-size table set to 1920x1080 | The same table patch with 1080p, 900p or 720p, plus FSR 1 (EASU + RCAS) at present when the window is larger |
| Online | Out of scope | Local HTTPS server (`server/olserver.py`, `dd_*.py`), loopback-only networking (`APS5_NET_LOOPBACK_*`) |
| Tested on | RTX 3060 Ti 8 GB | RTX 5070 (the maintainer's PC), plus player reports from 6 GB cards |

AnyKyty's Kyty has these features; ours does not have them in the same form (`docs/dev/ANYKYTY_SETTINGS.md` and the
`KYTY_*` table in `THIRD_PARTY_KYTY.md`):

- The GPU work runs as up to five threads (`KYTY_GPU_PIPELINE`): command processor, execute, record, resolve and
  host copy. Each is pinned to its own core, chosen among the cores that share the largest L3.
- Early flips: a flip is handed back to the game once its presentation copy is submitted.
- Up to 8 suspend points in flight (`KYTY_SUSPEND_POINT_DEPTH`).
- Labels on GPU-written pages are written through a GPU mirror, with no drain first.
- Draw templates keyed by a draw's registers (`KYTY_DRAW_TEMPLATES=2`), and grouped draw-buffer copies.
- A cache of resolved bindless texture tables.
- Writes back only the bytes the GPU changed (`KYTY_COMPARE_WRITE_BACK`), and reads tiled images back through
  VRAM (`KYTY_TILE_VIA_VRAM`).
- Async pipeline builds and `VK_EXT_graphics_pipeline_library`.
- An always-on per-flip frame profile in `_FrameProfile/<date>/frames.jsonl`.
- In-run A/B tests (`KYTY_AB`).

Ours has work they do not: draw-prep workers, image sets, worker probes, the wide-dispatch rule for wave64 splits,
EOP-ahead, the F12 capture, and our own measured tuning.

## Show 26 runtime changes (from their release notes; source only in the source ZIP)

| Switch (version) | What it does, as they describe it | Measured by them |
|---|---|---|
| `KYTY_READBACK_WRITE_FOLLOWERS` (0.1.13, on) | Fewer long pauses when the game reads data back from the GPU | Field fps +7-10 % on an RTX 5070, also with a simulated 6 GB limit |
| `KYTY_READBACK_COPY_QUEUE_FIX` (0.1.14, on) | A CPU read of GPU-written data waits only for that work instead of flushing everything first | About halves the main wait behind the freeze right after the pitch |
| `KYTY_SHADOW_SCALE=2` (0.1.14, automatic at 7 GiB of VRAM or less) | The two largest shadow maps are drawn at half size | About 200 MB less VRAM; shadows slightly softer |
| `KYTY_HITCH_LOG` (0.1.14, on) | A `[kyty-hitch]` line for each frame over 100 ms, saying what it waited on | - |
| `KYTY_FAULT_PARSER_BARRIERS` (0.1.15 beta, off) | Another way to find which pages to read back from the GPU | For missing or flickering graphics |
| `KYTY_READBACK_STORAGE_SHADER_HASHES` (0.1.5) | Reads back the storage images of 8 compute programs (hashes in `tools/uniform_cache26.py`, `COMPRESSOR_HASHES`). The game draws a created uniform, compresses it with its own GPU compute shaders and saves it from the CPU to `download0/ARENAUNIFORMS/*/GENERATEDUNIFORM.BIN`. Without the readback the saved file is blank and the uniform renders smeared | Fixes issue #2 |
| (0.1.10-0.1.11) | Smaller upload buffer (~450 MB less) and less reserved VRAM on cards up to ~6.5 GB; buffers moved back to VRAM after an overflow | - |
| (0.1.15 beta.5) | Fixed: the game closed at Great American Ball Park (Cincinnati) | Cause not stated |

Their game patches use the same TOML format as ours. `show26-online-cache-budget.toml` limits the online cache's ZIP
MD5 checks to 16 per update (online only). The `show26-h2h-*.toml` patches are for head-to-head over loopback (out of
scope). Their Kyty shader patch `k01-msaa-sample-zero.patch` makes `image_sample` on a 2D MSAA image read sample 0.
Their recompiler stopped on that case. Ours has no such failure path, and our logs show no MSAA errors.

They publish no frame rates for MLB. Their known limits say 6 GB cards "can still slow down on the field".

## Running their build on our dump (2026-12-15)

Release v0.1.14 (`show26-pc-0.1.14.zip`, SHA-256 `3184cbbd…6f56`, as published) is extracted to
`C:\Users\Ariel Osvaldo\show26-0.1.14`, outside this repo. Its `source/AnyKyty-26.tar.gz` (the runtime source of that
build) was unpacked to `work/scratch/show26-src/`, without `third-party-sources` (deleted 2026-12-23 for disk space; it is in
the release asset named above). Their setup pins one console dump. Ours
differs in four places:

- `eboot.bin`: `9ca9427f…` against `ccdda27a…`; unwrapped with their own tool, `5a14845c…` against `9a5adad3…`.
  All 22 of their patch sites hold the expected bytes in our ELF, so it is the same build at the same addresses,
  with a few bytes changed (probably by the backport tool).
- `sce_module/libc.prx` differs: their setup switches to the runtime's built-in libc ("libc-free"). Our hybrid
  relinks the dump's libc instead.
- `ampr_emu.index` differs: their setup accepts that.
- `sce_sys/playgo-chunk.dat` is missing from our dump.

Three edits in the local copy only, each marked "FastballX local test edit": `tools/prepare26.py` (our eboot hashes;
a missing playgo file is skipped) and `server/prepare_guest.py` (an executable outside their pinned list is
accepted, but the trust-bundle bytes are still checked). Their timing output: a `[kyty-frames]` line in
`game\logs\a-game.log` every 10 s (presents, frames over 50 ms, worst frame); `[kyty-hitch]` lines for slow frames
(`KYTY_HITCH_LOG_MS`, minimum 20 ms); and `anyps5-report.json` at exit (average fps and p50/p90/p99 frame times).
This build predates AnyKyty's per-frame profile (`frames.jsonl`).

Result (2026-12-15, the player's own play at 1080p, no diagnostics, fps from the title bar): about 51 fps in the
pitching view and about 20 fps in the wide shot, with many stutters. Our hybrid does about 42 fps in the same wide
shot (`work/scratch/mirror-wide-*`). This was no controlled A/B: no pace log, and possibly an early run with the
shader cache still filling. The gap is large enough to settle the question: we keep our Kyty line and take only
single features from theirs (the list below).

## What we can take, biggest first

1. **Unattended gameplay runs.** Our pinned AnyPS5 already has `APS5_PAD_INPUT_FILE`, with
   `engine/anyps5/tools/pad_input.py` to send presses (`pad_input.py <file> cross --hold-ms 600`). Our logs print the
   same `uiEngine: Entering screen: [from->to (state)]` lines their script waits on. `prewarm26.py`'s
   `field_route` drives the game from the title screen to Exhibition, picks the teams and stadium, gets through the
   lineups to `Scorebar`, then presses cross every 2.5 s, so pitches keep coming. Ported into
   `tools/hybrid_smoke.sh` (`GAMEPLAY_FOR`), it lets an agent take same-scene gameplay and wide-shot A/B runs without
   the player. Today a gameplay run needs the player at the keyboard. Their route also gets through the first-run
   `BootFlowConfig` screens.
2. **A direct speed comparison.** Done (see "Running their build on our dump"): theirs ran at about 20 fps in the
   wide shot against about 42 for ours, so we keep our GPU core.
3. **The freeze after the pitch** (our FINDINGS entry "Gameplay spikes"). Checked, nothing to take. Their
   `KYTY_READBACK_COPY_QUEUE_FIX` makes a read wait only for the batch that wrote the data, then copies it back on a
   transfer queue. Before that, their path flushed the open batch and waited for all of it. Our side copies have
   always waited only for the producing recording, and our 2026-12-11 measurements show the waited batch holds only
   the writer. Our remaining ~12 ms is the writer shader's own GPU time (`9a088ba4`).
   `KYTY_READBACK_WRITE_FOLLOWERS` batches copies of pages from earlier write faults into later readbacks. It belongs
   to their transfer-queue path, and our write faults cost ~0.3 ms each.
4. **Half-size shadow maps.** First bound the gain: measure the GPU time of our shadow passes in a gameplay
   `KYTY_CAPTURE_GPU_OPS` capture. It pays only where the GPU is the limit, and it costs some image quality.
5. **FSR 1 at present, and 900p/720p render rows.** Their present path is in the public tree
   (`refs/anykyty/core/kyty/graphics/presentation/window/swapchain.cpp`, `UpscaleMode.hpp`). It belongs in the
   settings menu (PLAN.md), not in the speed work at 1080p.
6. **Created-uniform readback.** Only matters for created uniforms. Check that our build does not save a blank
   `GENERATEDUNIFORM.BIN` (their `is_blank_uniform` check describes the file layout).
7. **A hitch line in the log**, for player reports. Our F12 capture already covers the agent's side.
