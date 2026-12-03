# MLB The Show 26 (PS5) — technical reconnaissance

Date: 2026-12-02. Target: `PPSA30630` **01.018.000**. Tags: **[C]** confirmed from the files, **[I]** inferred,
**[H]** hypothesis.

## Reproducing

All outputs go to `work/` (git-ignored). Run Python with `-I`.

```
py -3 -I refs/AnyPS5/tools/unwrap_self.py PPSA30630/PPSA30630-app/eboot.bin work/elf/eboot.elf --verbose
    (same for sce_module/libc.prx and the three PS5/SCE_MODULE/*.PRX; AnyPS5 commit fc294cb, reviewed)
py -3 -I tools/expected.py --app PPSA30630/PPSA30630-app --elf work/elf --check tools/data/expected-01.018.000.json
.venv/Scripts/python -I tools/recon.py --anyps5 refs/AnyPS5 --nid-db work/nid/aerolib.csv --out work/recon \
    work/elf/eboot.elf work/elf/PS5/SCE_MODULE/LIBC.PRX work/elf/PS5/SCE_MODULE/LIBSCEJOBMANAGER.PRX \
    work/elf/PS5/SCE_MODULE/LIBSCENPCPPWEBAPI.PRX
py -3 -I tools/import_coverage.py --anyps5 refs/AnyPS5 --json work/coverage.json PPSA30630/PPSA30630-app/eboot.bin \
    PPSA30630/PPSA30630-app/PS5/SCE_MODULE/*.PRX
```

`.venv` holds Capstone 5.0.6. The NID name list is `aerolib.csv` from `zecoxao/sce_symbols` at commit `2883963`
(the one AnyPS5's `tools/nid_names.py` pins), saved as `work/nid/aerolib.csv`.

## 1. Files

| File | SELF | Unwrapped ELF | Notes |
|---|---|---|---|
| `eboot.bin` | 55,152,164 B, 11 records, no encrypted or compressed segment **[C]** | 55,086,216 B, `e_type 0xFE10` (ET_SCE_DYNEXEC), entry `0x80` **[C]** | Module name `MLBTheShowPS5_r` **[C]** |
| `sce_module/libc.prx` = `PS5/SCE_MODULE/LIBC.PRX` | identical files **[C]** | 1,964,090 B, `0xFE18` (ET_SCE_DYNAMIC) | Sony libc; exports `libc`, `libc_setjmp` |
| `PS5/SCE_MODULE/LIBSCEJOBMANAGER.PRX` | **[C]** | 114,422 B | exports `libSceJobManager` |
| `PS5/SCE_MODULE/LIBSCENPCPPWEBAPI.PRX` | **[C]** | 8,378,455 B | exports `libSceNpCppWebApi` (PSN web API, C++) |

SHA-256 of every input and output: `tools/data/expected-01.018.000.json`. The backport eboot and `fakelib/` are not
used.

## 2. Executable layout (eboot) **[C]**

| # | Type | VA | File size | Memory size | Notes |
|---|---|---|---|---|---|
| 0 | LOAD R-X | `0x0` | 40.3 MB | same | text |
| 1 | LOAD R | `0x2674000` | 8.8 MB | same | rodata, starts with `.eh_frame_hdr` (1.0 MB) |
| 3 | LOAD RW | `0x2ED8000` | 1.26 MB | 1.25 MB | RELRO data; contains the TLS image |
| 5 | TLS | `0x2ED8000` | 36 B | 3,248 B | align 16 |
| 6 | PROCPARAM | `0x300C690` | 96 B | | magic `ORBI`, 5 entries, SDK `0x12000038`; **every pointer null**: no custom libc or kernel memory parameters, so defaults apply |
| 7 | LOAD RW | `0x3010000` | 2.0 MB | 13.0 MB | data + bss |
| 8 | LOAD (flags 0) | `0x3C75800` | 2.6 MB | | dynamic-linking data (strtab, symtab, rela) |
| 10 | DYNAMIC | `0x3EFA128` | 3.5 KB | | |
| 11, 12, 13 | SCE comment, SCE version, NOTE | | | | version table 7.5 KB; NOTE left out by the container |

- `param.json` has **no memory sizes** (no flexible-memory or kernel fields), and `origin-param.json` is really a
  DDS image **[C]**. With null PROCPARAM pointers too, the game runs on the system default memory budget **[I]**.
- Relocations: 106,183 RELATIVE, 1,047 JUMP_SLOT, 526 R_X86_64_64, 24 GLOB_DAT **[C]**.
- `.eh_frame_hdr` lists **128,137 functions** (eboot), 5,020 (libc), 215 (JobManager), 45,382 (NpCppWebApi) **[C]**.
  Those ranges cover 97.4 % of the eboot's text; the rest is padding.

## 3. Imports and AnyPS5 coverage **[C]**

47 needed modules and 46 import libraries in the eboot; 1,073 imported symbols. Largest: libc 244 (served by the
bundled `libc.prx`), libSceAgc 211, libkernel 111, libSceAmpr 101, libSceAgcDriver 44, libSceNet 37, libScePosix 32,
libSceJson2 22, libSceNpWebApi2 22, libSceVideoOut 18, libSceAjm 17, libSceAudioOut2 17.

Across eboot + three modules, 985 imports go to system libraries (AnyPS5 commit `fc294cb`):

| Implemented | Partial (throws for some inputs) | Stub | Absent |
|---|---|---|---|
| 952 | 27 | 1 | 5 |

- The 5 "absent" are `__stack_chk_fail`, `__stack_chk_guard`, `__progname` (libkernel) and `abort`,
  `Need_sceLibcInternal` (libSceLibcInternal). They **are** in AnyPS5 (`libkernel/System/src/Process.cpp`,
  `libc/src/specifics/gcc/StackGuard.cpp`, `libSceLibcInternal/Export.cpp`), defined by a means the scanner does not
  recognise. Effective gaps: none **[I]** (confirm at relink: the relinker reports unresolved NIDs).
- Only stub: `sceAmprAmmSetPageTablePoolOccupancyNotificationThreshold`.
- Partial: Json2 value/object copies and parse, Ajm batches, sockets (libSceNet), Http2, `sceAmprAprCommandBufferReadFile`,
  `sceUserServiceGetEvent`, `sceKernelGetModuleInfoForUnwind`, `__tls_get_addr`. These matter if the game takes the
  unsupported branch; the run log will say.
- Not imported, compared with siblings: no libSceAvPlayer (movies are Bink, linked into the eboot: `Bink*` strings,
  `COULD NOT FIND BINK MOVIE`) **[I]**; no libSceAudio3d (MLB 24 on PS4 used it for songs); no libScePsml (no PS5
  ML upscaler); no libSceFios2 **[C]**.

## 4. CPU profile (Capstone over every `.eh_frame` function) **[C]**

| | eboot | libc | JobManager | NpCppWebApi |
|---|---|---|---|---|
| Instructions | 9,341,112 | 302,459 | 10,140 | 1,191,810 |
| `syscall` | **0** | **0** | **0** | **0** |
| SSE4A (AMD only) | 23 `insertq` (first at `0x82a7b`) | 0 | 0 | 0 |
| `int 0x41` / `int 0x42` / `int 0x45` | 2,754 / 30 / 0 | 1 / 0 / 164 | `int` ×1 | 0 |
| `cpuid` / `xgetbv` | 19 / 2 (`0x15cb0b7`…) | | | |
| VEX/AVX instructions (256-bit) | 980,564 (186,090) | 17,053 (2,876) | 222 (93) | 33,511 (1,306) |
| BMI1/BMI2/MOVBE/F16C | heavy: bextr 4,973, rorx 3,763, shlx 3,059, andn 1,717, mulx 1,333, movbe 1,068, vcvtph2ps 213 | | | |
| `fs:` (TLS) uses | 6,795 | 164 | 0 | 0 |

Consequences:

- **No raw syscalls**: every OS call goes through imports, which AnyPS5 handles cleanly.
- **SSE4A**: the dev PC's Ryzen 5 5600X runs `insertq` natively. Intel players need the relinker's `--to-intel`
  (23 sites, all `insertq`).
- **Host CPU needs AVX2, BMI1, BMI2, FMA, F16C, MOVBE** (compiled for Zen 2 without checks), as AnyPS5's docs say.
- `int 0x41`/`0x42` (2,784 sites) are the PS5 SDK's debug-break / assert traps **[I]**. They only fire on an assert
  or debug path, so a hit at run time points at a real problem. AnyPS5 must turn them into a logged event, not a
  crash. Check how it handles them when the first one fires **[H]**.
- The `cpuid` cluster at `0x15cb0b7` is a CPU-feature dispatcher (ISPC- or middleware-style) **[H]**. On the host it
  will see the real CPU, which may select different code paths than on PS5.

## 5. Strings **[C]**

83,384 printable strings (≥ 6 chars) in the eboot's non-text segments (`work/recon/eboot.elf.strings.txt`).
Keyword hits: `MLBPS3` 2,134 and `\src\` 2,179 (the same source tree as the Switch build, whose paths read
`MLBPS3/SRC`), `assert` 1,822, `.cpp` 1,062, `shader` 775, `agc` 586, `rtts` 422, `stadium` 351, `online` 295,
`uniform` 288, `patch` 270, `lua` 26, `bink` 24, `zlib` present.

The shared `MLBPS3\SRC` tree confirms Fastball's game-level findings apply here by function, though not by address
**[I]**. Source-path strings next to asserts give file and line anchors for naming functions (Phase 4, Phase 7).

## 6. Open questions for Phase 1–2

1. ~~Does the game load `PS5/SCE_MODULE/*.PRX` itself?~~ No direct load **[C]**: no module imports
   `sceKernelLoadStartModule`; the eboot imports `sceSysmoduleLoadModule` / `IsLoaded` / `UnloadModule`, and neither
   libSceJobManager nor libSceNpCppWebApi appears among its import libraries. It asks the system for those modules
   by ID, and AnyPS5 implements both. Only `sce_module/libc.prx` (DT_NEEDED) is converted **[I]** (confirm at boot).
2. Which file-system path does the game use first (WAD archives vs loose files; `BOOT/CONFIG_MAIN.TXT` switches)?
3. ~~What happens on `int 0x41`?~~ AnyPS5 does not resume it: the process ends and the crash report prints
   `guest assert/break (int 0x41)` (and `guest abort()` for `int 0x45`, libc's 164 sites) with the address
   (`libc/src/specifics/windows/CrashReport.cpp`, USAGE.md "crash report") **[C]**. A hit means a real failed assert:
   look up the address in the eboot and the assert string next to it.
4. Where is the engine's print/log function (Fastball found the Switch one)? Find it from the assert strings.
