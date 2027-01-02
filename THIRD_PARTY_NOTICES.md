# Third-party notices

FastballX is licensed under the GNU General Public License, version 2 ([LICENSE](LICENSE)). It is built on the work below.
No part of MLB The Show 26 is in this repository or in a release.

## In this repository

| What | From | Licence |
|---|---|---|
| `engine/anyps5-patches/` | changes to [AnyPS5](https://github.com/boykopovar/AnyPS5) | GPL-2.0, as AnyPS5 |
| `engine/kyty-patches/` | changes to [KytyPS5](https://github.com/Jetsku/KytyPS5) (int21) with the AstroHybrid series of [pcportastrobot](https://github.com/imnotsharingmyname/pcportastrobot) | GPL-2.0, as KytyPS5; the original Kyty by InoriRus is MIT |
| DLSS and FSR in `engine/kyty-patches/` (`upscaler*.cpp`, `gpu_upscaler_inputs.comp`) | after [Fastball](https://github.com/sam110411/fastball)'s `vk_dlaa.c`, `vk_ffx.c` and `fsr_mask.comp`; the part that talks to NVIDIA NGX and the motion shader after [TotK Recomp](https://github.com/valentderah/totk-pc-recomp)'s `vk_dlaa.c` and `dlaa_mv.comp` | MIT, both below |
| `3rdparty/ffx/` in `engine/kyty-patches/` | the API headers of AMD's [FSR SDK 2.4.0](https://github.com/GPUOpen-LibrariesAndSDKs/FidelityFX-SDK), unmodified, Copyright (C) 2026 Advanced Micro Devices, Inc. | MIT, in each header; the SDK's licence beside them |
| `gpu_upscaler_sharpen.comp` in `engine/kyty-patches/` | after RCAS in AMD's FidelityFX FSR 1 (`ffx_fsr1.h`), Copyright (c) 2021 Advanced Micro Devices, Inc. | MIT, the text below |
| `3rdparty/streamline/` in `engine/kyty-patches/` | the API headers of NVIDIA's [Streamline](https://github.com/NVIDIA-RTX/Streamline) 2.14.16, unmodified, Copyright (c) NVIDIA CORPORATION | MIT, `3rdparty/streamline/LICENSE.txt` |
| parts of `installer/` (finding files, updating, making a release) | after [Fastball](https://github.com/sam110411/fastball)'s setup | MIT, below |
| `tools/button_icons/fastball_draw.py` and the look of the Xbox button icons | [Fastball](https://github.com/sam110411/fastball)'s `tools/make_prompts.py` | MIT, `tools/button_icons/LICENSE-fastball.txt` |
| the look of `launcher/` | after the in-game menu of this project, inspired by VODKA | own code |

The files under `engine/` are differences: the projects themselves are fetched from their own repositories by
`tools/apply_patches.sh` and `tools/setup_kyty.sh`.

## In a release

A release adds programs built from those projects and their dependencies. The full text of each licence is in the
release's `licenses/` folder.

| Program | Holds |
|---|---|
| `engine/tools/relinker.exe`, `engine/tools/unwrap_self.py`, `engine/runtime/libs/*` | AnyPS5 with our patches, and of its dependencies: cairo, curl, FFmpeg, FidelityFX FSR, fontconfig, FreeType, glslang, HarfBuzz, ICU, jxrlib, LibAtrac9, libfvad, libjpeg-turbo, libpng, libpsl, LibreSSL, libusb, libwpe, libxml2, libyuv, Mbed TLS, mimalloc, nghttp2, Ogg, Opus, pixman, QuickJS-ng, SDL 2, SPIRV-Headers, SPIRV-Tools, SQLite, stb, Tracy, vgmstream, Vorbis, Vulkan-Headers, Vulkan Memory Allocator, ZArchive, zlib, Zstandard |
| `engine/runtime/libs/libgcc_s_seh-1.dll`, `libstdc++-6.dll`, `libwinpthread-1.dll` | the GCC runtime (GPL-3.0 with the GCC Runtime Library Exception) and winpthreads (MIT and BSD), from [WinLibs](https://winlibs.com) |
| `engine/runtime/kyty_gpu.dll` | KytyPS5 with the AstroHybrid series and our patches, and of its dependencies: cpuinfo, Dear ImGui, FFmpeg, fmt, LibAtrac9, magic_enum, nlohmann/json, SDL 3, spdlog, SPIRV-Headers, SPIRV-Tools, stb, Tracy, Vulkan-Headers, Vulkan Memory Allocator, winpthreads, xxHash |
| `FastballX.exe` | Dear ImGui (MIT), nlohmann/json (MIT) |
| `engine/server/` | [Fastball](https://github.com/sam110411/fastball)'s Diamond Dynasty server (MIT), which builds on the server of [show26-pc](https://github.com/ChronoRixun/show26-pc) (MIT): `licenses/Server-*.txt` |
| `engine/python/PIL/` | [Pillow](https://python-pillow.github.io) (MIT-CMU): `licenses/Pillow.txt` |
| `engine/python/` | the embeddable package of [Python](https://www.python.org), unchanged (Python Software Foundation License) |

The files `*.prx` in a release are AnyPS5's own libraries, written from scratch and named like the console's so that the
game finds them. None is a file of the console or of the game.

NVIDIA's `nvngx_dlss.dll` and `nvngx_dlssg.dll` (NVIDIA RTX SDKs licence), its Streamline (`sl.*.dll`, `NvLowLatencyVk.dll`) and
AMD's `amd_fidelityfx_*_vk.dll` (the FSR SDK's licence) are in neither the repository nor a release. The setup downloads them from NVIDIA's and AMD's own
repositories into the player's folder (`installer/upscalers.py`), and the game loads them only when the player turns DLSS or FSR on.

The complete source of the GPL and LGPL programs in a release, as they were built, is `FastballX-<version>-source.zip` beside
it on the same page.

## AstroHybrid

The notice of the AstroHybrid project is kept in the release as `licenses/AstroHybrid-NOTICE.txt`. FastballX contains the
AstroHybrid patch series by [imnotsharingmyname](https://github.com/imnotsharingmyname/pcportastrobot), with changes.

## Fastball, TotK Recomp and FidelityFX FSR 1 (MIT)

Fastball: Copyright (c) 2026 samuel\
TotK Recomp: Copyright (c) 2026 Valiantsin Dzerakh\
FidelityFX FSR 1: Copyright (c) 2021 Advanced Micro Devices, Inc. All rights reserved.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation
files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy,
modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
