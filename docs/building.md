# Building FastballX

For developers. Players take the download ([README](../README.md)); how that is made is in [release.md](release.md).

Nothing here depends on whose PC it is. The scripts reach the checkout through the junction **`C:\fbx`**, which leads to
wherever you cloned it: the build trees go over Windows' path length limit under longer folders, and the speed profile of
Kyty names functions by their source path. Commands are for Git Bash unless they start with `tools\`.

## 1. Tools

| Tool | Where it is looked for |
|---|---|
| Git for Windows (with Git Bash), CMake 4, Python 3.13 or newer (`py`) | PATH |
| Visual Studio 2022 or its Build Tools, "Desktop development with C++" | found by `vswhere`; else `FBX_VCVARS=<...>\vcvars64.bat` |
| LLVM (clang-cl, lld, llvm-lib) | `%ProgramFiles%\LLVM`; else `FBX_LLVM=<folder>` |
| glslang 16.6 | PATH, the Vulkan SDK, `toolchain\glslang*`, `%USERPROFILE%\tools\glslang*`; else `FBX_GLSLANG=<folder with glslang.exe>` |
| WinLibs GCC 15.2.0 r7 (UCRT, POSIX threads, SEH) | `toolchain\mingw64` |
| Ninja 1.13.2 | `toolchain\ninja` |

Disk space: about 8 GB for the checkouts, both build trees and the tools in `toolchain/`.

```
git clone https://github.com/sam110411/fastballx.git
cd fastballx
tools\setup_dev.cmd
```

`setup_dev.cmd` makes `C:\fbx`, turns the commit check on and lists what is missing. Run it again after installing
something or after moving the checkout. It needs no administrator rights and installs nothing.

## 2. The game

Your own decrypted copy of the game with update 01.018.000, reached as `PPSA30630\PPSA30630-app` in the checkout. A link is
enough, and the copy is never written to:

```
mkdir PPSA30630
mklink /J PPSA30630\PPSA30630-app "D:\your folder with eboot.bin"
```

(`mklink` is a command of `cmd`.) `py -3 -I tools/expected.py` compares the files the game is built from with the known
hashes of 01.018.000. Another console's dump can have other hashes and still be right: what decides is the relinker, which
compares the original bytes at every place it patches and refuses another version.

## 3. The two engines

```bash
# AnyPS5: the relinker and the system libraries
git clone --recursive https://github.com/boykopovar/AnyPS5.git engine/anyps5
git -C engine/anyps5 checkout "$(cat engine/ANYPS5_COMMIT)"
git -C engine/anyps5 submodule update --init --recursive
bash tools/apply_patches.sh          # engine/anyps5-patches
bash tools/build_engine.sh           # into build/

# Kyty: the graphics stack, kyty_gpu.dll
bash tools/setup_kyty.sh             # refs/kyty-int21: Kyty, the AstroHybrid series, engine/kyty-patches
git -C refs/kyty-int21 submodule update --init --recursive
cmd //c "tools\\build_kyty.cmd configure"
cmd //c "tools\\kyty_ninja.cmd -k 0"
cmd //c "tools\\build_kyty.cmd dll"  # into work/kyty-gpu/
```

`build_kyty.cmd` uses the speed profile `work/pgo/kyty.profdata` when there is one. It is not in the repository;
`tools/train_kyty_pgo.sh` makes it from your own recordings. Without it everything works, somewhat slower.

## 4. The game, for development

```bash
bash tools/relink_hybrid.sh          # run-hybrid/: mlb26.exe, app0 (links to your copy), libs
py -3 -I tools/make_run_hybrid.py    # Kyty's DLL and forwarders, the starters; again after each Kyty build
```

Then `run-hybrid\play-hybrid.cmd`, or `play-full.cmd` for the whole game. Logs are in `run-hybrid\logs`. What to use for
measuring, recording and debugging is in [AGENTS.md](../AGENTS.md) and [kyty-switches.md](kyty-switches.md).

## 5. The launcher and the setup

```
tools\build_launcher.cmd             work\launcher\FastballX.exe
py -3 -I tools\test_installer.py     the setup's tests, no game needed
work\launcher\FastballX.exe --tour <folder>   draws every screen with made-up data into pictures
```

`py -3 -I tools/make_release.py --no-zip` puts everything together in `work/release/FastballX`; start `FastballX.exe`
there.

## Before a commit

`tools/check_content.py --staged` runs by itself and refuses game data, keys, large binaries and personal paths. Changes in
`engine/anyps5` or `refs/kyty-int21` count only once they are in the patch queue (AGENTS.md, "Engine rules").
