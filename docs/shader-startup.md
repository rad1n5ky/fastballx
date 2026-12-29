# Compiling shaders before the game starts

Goal: no compile freeze in play. The game waits at start behind a progress display until everything known is ready.
Asked for by the user on 2026-12-23. Kyty patch 0043; switches in [kyty-switches.md](kyty-switches.md).

## What is prepared

At start Kyty replays two records of earlier runs on this PC (`run-hybrid/_PipelineCache/`):

- **Shader journal** (`<title>.shaders.journal`): the inputs of every shader permutation. Translated again or loaded from
  the program cache; compute shaders also get their pipeline.
- **Pipeline journal** (`<title>.pipelines.journal`): the state of every graphics pipeline. Rebuilt and held for the first
  draw (`KYTY_PIPELINE_HOLD`).

Until 0043 this ran in the background of the running game and left three gaps:

1. **Three quarters of the recorded pipelines were not rebuilt.** The player's journal has 4,121 records but only 1,288
   different shader sets. Of those, 309 were found, 975 were recorded with an older binding layout (every change to how our
   translator lays out a shader's data makes a new one), 4 lack a shader. Now a pipeline is rebuilt with the layout of
   today's shaders (`KYTY_PIPELINE_JOURNAL_RETARGET`), and records that lead to the same pipeline are built once:
   1,844 pipelines instead of 475.
2. **Grouped compute variants** (`CompileBatched`) were in no record: 21 were translated during a menu run, and cloth took
   ~840 ms on every start plus ~7 s in the driver the first time, on the command thread. Now they are recorded and built
   at start. One that was never recorded is built in the background, and its dispatches run one by one until it is ready
   (`KYTY_DISPATCH_GROUP_ASYNC`): grouping only makes them cheaper, so nothing has to wait.
3. **Nothing waited**, and nothing showed progress.

## The driver cache needs refreshing

`<title>.bin` (Vulkan's pipeline cache) only grows. The player's had reached 438 MB, of which the current build uses
106 MB; the rest are pipelines of older builds. Files over 512 MB are thrown away at the next start. When most of the file is stale, the
step leaves a note, and the next start fills a new one from nothing behind the progress display.

## What vodka does (`refs/vodka`, read 2026-12-23)

The GTA 6 layer has 25,904 shaders and ~84,000 pipelines, so this is one of its largest parts
(`crates/larp-gpu/src/pipeline/make.rs`, `drivercache.rs`, `apps/larp/src/translate/prepare.rs`).

| Idea | Use here |
|---|---|
| Hold the game at start until the queue is empty, with "Preparing shaders" / "Compiling shaders", a bar and "made / of" | **Yes** |
| A pipeline the game asks for while others are still queued goes to the front | **Not needed** while the game is held: nothing is queued once it runs |
| A stall report when the queue stops moving | **Yes**: the start must never hang on one shader. After a time without progress the game goes on |
| A journal of the compile in progress. One that crashed the driver is skipped at the next start | **No**: a driver fault while a recorded pipeline is built already costs that pipeline, not the session (`JournalReplay::BuildSafely`) |
| One throwaway pipeline, different at every launch, compiled at start: NVIDIA's driver loads its own cache at the first pipeline it has never seen, which froze play for 4-12 s | **Not needed**: measured, the first pipeline on an empty cache takes 1 ms here (Vulkan; theirs is DirectX) |
| Translate every shader found in the game's files before the first run ("full" mode) | **Later, for first-time players.** Translating needs the formats of the bound resources, which the files alone do not give; a list made from recorded runs does (`KYTY_PIPELINE_LIST`) |
| Keep each translated shader whose output a new build does not change | **Not needed**: our 1,088 take 2 s together |
| Release prepared pipelines and reload them from disk at the first draw, to save memory (11.7 GB there) | **Not needed** at our ~2,000 |

## Open: first-time players

A new player has no records, so the step has nothing to do on their first start. `KYTY_PIPELINE_LIST` reads a list of
hashes and states without game code, made from recorded runs. To check first: whether this game's shaders can be found by
it (it looks in the executable; they may be in the asset files). The list has no grouped variants yet.

On AMD cards, what no record holds is built side by side since Kyty 0100, as soon as draw preparation sees it coming
(`KYTY_PIPELINE_AHEAD`, port notes 2026-12-29). A first launch on an RX 9070 XT still stands still for 34 s in all, 23 of
them at pipelines, so a list helps there too.
