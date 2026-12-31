# DLSS and FSR

NVIDIA DLSS (310, its transformer models), DLAA (DLSS at the full size) and AMD FSR (3.1 and 4) build each picture out of
the last ones. They smooth edges, and they let the game draw its scene smaller, which takes work off the graphics card.
Settings menu (F1), tab Graphics: *Upscaler*, *Mode*, *Sharpness* and *FSR version*. Every change counts from the next
frame, without a restart. Off is the default. Frame generation has its own part below.

Code: `refs/kyty-int21/src/graphics/host_gpu/renderer/upscaler.h` (the way through a frame), `upscalerDlss.cpp`,
`upscalerFsr.cpp`, `shaders/gpu_upscaler_inputs.comp`, `presentation/settingsMenu.cpp`. Switches:
[kyty-switches.md](kyty-switches.md), "DLSS and FSR".

## The game's frame

1. The scene is drawn into `1483fc0000` (RGBA16F, 4 samples) with the depth `1488ab0000` (D32S8), 1920x1080.
2. The samples are resolved into `1482fd0000`.
3. The composite, a 3-vertex draw (vs `41de2411bd6ca55a`, ps `977ed489738383c7`), reads the resolved scene, its glow, a
   blurred copy for depth of field and the HUD, and writes the finished 8-bit picture.

With depth of field (close-ups, walk-ups) there are four more passes between 2 and 3 and another composite:

- ps `ecde4b0cf3a628ab`: the focus map (R32F, 1920x1080), from the scene's depth: -1 in front of the sharp range, 1 behind;
- ps `53c0d64afb792103`: a half-size copy of the scene (960x544) with that map; `297591cac42b8f1a` and `52e3c0868f1e9801` blur it;
- ps `5d8f98845b3cb3ff`: the composite, which also reads the map and the blurred copy.

The upscaler works between 2 and what follows: before the half-size copy when there is one, else at the composite. Everything
after it reads the upscaler's picture where it would read the scene. So the HUD and glow are never upscaled: text stays sharp
at every quality, and the upscaler gets the scene before the HUD is on it.

Nothing is recognised by an address or a shader hash. The composite is a draw of at most 4 vertices into an 8 or 10-bit
picture that reads what the frame's draws with a depth were resolved into.

## Per frame

- **Jitter.** Every draw into the scene's depth gets its viewport moved by a part of a pixel (Halton 2 and 3, 8 x ratio²
  places, 16 to 72). When no composite follows for four frames (a screen without a scene), the movement stops.
- **Camera.** The scene's draws bind one block of 1,040 bytes with the view-projection first. The one most draws used is
  the scene's. It is read at the draws, before the game can write the next frame's.
- **Motion.** From the depth, where each pixel's surface was in last frame's picture, by the camera alone. Then what moves by
  itself gets its own over it ([below](#the-players-own-motion)).
- **Mask** (FSR only; DLSS's models find it themselves). Where the surface's depth fits nothing that was there last frame,
  something moved by itself, and FSR is told to trust the new frame there. This is what stopped the trails behind
  runners in Fastball. Until 2026-12-30 it compared last frame's w for each one of this frame's (about 1) with a distance
  (about 300), so everything counted as moved and FSR shook: 1.7 of 255 from frame to frame in a still view, 0.16 since (DLSS
  0.11-0.16; `work/scratch/fl2`, `fl3`). `KYTY_UPSCALER_SHOW=mask` must be black but for the edges of what moves.
- **History** starts new after a camera cut (more than 10° or 10 % of the focal length), another size, or 250 ms without
  a frame.
- **Size.** The engine has a render scale of its own and a byte that makes it build its targets again
  (`KYTY_GUEST_RENDER_SCALE`). It is written only after the chosen upscaler has run once, so whatever fails leaves
  the full picture. Quality is 1280x720, Balanced 1120x630, Performance 960x540, Ultra performance 640x360 for 1920x1080.
- **Depth of field.** With a smaller scene the game made its blur smaller too: at 640x360 the blur worked on 320x180
  pixels (blocks), was four times too wide, and every player had a stair for an outline. Now the images of those passes and the
  steps of the blur stay those of 1920x1080 (game patches `dof_*`), the blur reads the upscaled picture, and
  `gpu_upscaler_focus.comp` makes the focus map again at full size from all samples of the scene's depth.
- **Memory.** An upscaler takes a few hundred MiB that the texture cache does not know of, and a full card moves images into the
  PC's memory: 9 s at 23 fps after a change of mode on the 8 GB card. So the old size is freed before the new one is
  made, none is made for a size the scene is about to leave (`WaitForSlot`), and the caches plan with less while one is on
  (`GetTotalMemoryBudget`). For those few frames the game's own picture stands.
- **The field** (grass, dirt, chalk) is drawn into layers of its own first and read by the pixel's place on the screen: one
  184x104 larger than the scene (RGBA16F) and two of 3840x2160 (RGBA8 snorm, R16F) that say where dirt and chalk lie. They
  move with the jitter too (`LayerJitter`). **Open:** at Ultra performance (640x360) the far chalk lines are stairs all the
  same, in the same places whatever the jitter does; from Quality on they are clean.
- **Sharpness.** NVIDIA took the sharpening out of DLSS with 2.5.1 and asks for a pass after it. `gpu_upscaler_sharpen.comp` is
  AMD's RCAS, which FSR has built in, so one slider means the same for both. It runs before the scoreboard is drawn on.
- **The crowd** picks its detail from the scene's width; the game patch `crowd_detail_*` divides it by the render scale.
- **Textures** get the detail the output size needs: log2(scene / output), and one level more for FSR, as AMD asks.

## What Fastball taught, and what is different here

| Fastball | Here |
|---|---|
| Switching needed a restart of the game | Live: the libraries start at the first frame that wants them, images are freed when the last frame using them is done |
| FSR 4 leaves an alpha other than 1, which darkened pictures | The composite reads alpha as 1 |
| FSR left trails behind players: motion from the camera alone | The mask from the start, and the players' own motion |
| The picture shook on screens the upscaler does not run on | The jitter stops by itself |
| A missing file or an old driver left a setting that did nothing | Such a choice cannot be made, and the menu says why; while one runs the menu shows what it does |

New here, and worth knowing before changing something:

- **Red and blue.** The game stores its scene with red and blue exchanged and its texture descriptor puts them back.
  The picture that stands in for the scene must be read through the same order (`ReadView`).
- **The size in the shader.** The composite computes its coordinates from the size in the scene's descriptor, which is
  in its user data. With a smaller scene the output's size is written there.
- **64 GiB of addresses.** For one of DLSS's extensions NVIDIA's driver places 48 GiB below 1 TiB while the device is made, and
  a PS5 game's address space fills everything there. The host keeps a range below `0xe000000000` that the game never gets
  and frees it right before (`HoldAddresses`). Without it the game does not start.
- **The render scale's address** is the unwrapped eboot's plus 0x400000 in the running game (`mlb26.exe` lies at 0x3f0000).
- **Addresses at the time of a draw.** `PreparedBindings::buffer_sources` is empty until the buffers are looked up, after
  `PrepareBindings`; the camera is found through the draw's own descriptors.

## Frame generation

Settings menu, tab Graphics, *Frame generation*: AMD FSR (not on NVIDIA cards, see below) or NVIDIA DLSS. Code: `frameGenChoice.h` (the player's choice),
`fsr.cpp` (AMD's swapchain), `frameGen.cpp` (NVIDIA's Streamline), both from the AstroHybrid series. It works with the
upscaler off too: the pass that makes depth and motion then runs for it alone.

- **What it gets:** the depth and motion above, the camera, and the frame without the scoreboard. For that the composite is
  drawn once more with an empty HUD image (`UpscalerDrawWithoutHud`), so the scoreboard is never interpolated.
- **FSR** goes on and off in the running game; the swapchain is made again. **Off on NVIDIA cards:** the picture can
  freeze for good there, inside the driver's present ([port-notes](port-notes.md), 2026-12-30). Elsewhere it gets its frames on an even beat of
  60 a second, whatever the limit, and presents in mailbox.
- **DLSS** needs Streamline before Vulkan starts, so choosing it counts from the next start; then it goes on and off live. A
  start with it that does not reach a picture switches it off for the next one.
- **Off by itself** on screens without a 3D scene and for the first frame after a camera cut.
- **Cards.** NVIDIA offers it for RTX 40 and 50. RTX 20 and 30, and more than 2x on RTX 40, need the MFG Unlocker by dashdogy
  (MIT, github.com/dashdogy/MFG-Unlocker). It is not ours, not shipped and not downloaded: the player puts
  `MFGUnlocker.dll` into `mfg-unlocker\` beside the game and turns on *MFG Unlocker*. It is loaded before Streamline, needs
  Windows' hardware-accelerated GPU scheduling, and opens its own menu at its first start (Backspace). Version 1.8.2 knows
  the Streamline 2.14.16 that the setup downloads; another Streamline has to be checked against its source first. On an RTX
  3060 Ti 2x works (600 frames of the game, 1,200 shown). It says 6x but refuses more than 2x on RTX 20 and 30 in Vulkan games:
  every frame failed and the window showed old ones over and over, so the menu stops at 2x there. A generator that
  refuses its work for half a second is switched off until the next start.

## The players' own motion

Kyty 0103, `playerMotion.h`, `KYTY_UPSCALER_PLAYERS`. NVIDIA's and AMD's guides ask for the motion of every moving object, and name
objects without it as a cause of ghosts. Engines keep last frame's vertices for it (Unreal's skin cache) and compute both positions in
the vertex program. This game keeps none, so the scene's draws do it:

1. The vertex program of a moving piece also stores the clip position it just computed, 16 bytes a vertex. The variant is made from its
   finished SPIR-V on another thread (`HiddenVertexProgram::StorePosition`); until it is there the draw is an ordinary one. The position is
   declared invariant, so the picture does not change.
2. Before the upscaler, one pass draws the same lists of indices from this frame's and last frame's positions into an RGBA16F image of the
   scene's size with a depth of its own: motion in pixels without the jitter, and the view depth then and now.
3. `gpu_upscaler_inputs.comp` takes that motion where the piece is what the scene's depth shows, or up to 0.8 feet behind it: hair is
   drawn as strips by a program of its own and goes with the head this way.

**What moves** is found by what the draw is, not by a list of programs (`RenderExecutor::MovesByItself`): vertices made by the GPU (the game
skins bodies, faces and shirts in compute programs); a vertex program without constants of an object (bones place it: helmets, gloves,
shoes); or 128 bytes of object constants whose second half, the place in the world, is not last frame's (bats, masks, balls). The stadium
and the grass stay with the camera's.

**The same piece last frame.** The order of the draws changes every frame, and players share meshes. Programs, list of indices and textures
tell most apart; between equal ones the constants of the player they belong to do, which stay at one address.

**Not covered:** the frame in which the game changes a player's level of detail (no partner, the camera's motion for that frame); the
crowd; the flags on the roof (all alike); hair that sticks out past the head.

**Check:** `KYTY_UPSCALER_SHOW=mask`, with `KYTY_UPSCALER_PLAYERS` on and off. The mask lights up where the depth the motion leads to is not
the one that was there, so it proves the vectors: inside a moving player it is black with them, and only the ground an edge has just
uncovered stays lit. "Player motion 10s" in the log counts the pieces. Recordings taken in the cross-fade between two cameras
(20261226-112130) are no good for this: the game mixes the last shot over the picture.

## The libraries

`nvngx_dlss.dll`, `nvngx_dlssg.dll` and Streamline (`sl.*.dll`, `NvLowLatencyVk.dll`) are NVIDIA's, the three
`amd_fidelityfx_*_vk.dll` AMD's. They are never in the repository or in a release: the setup downloads them from their makers'
repositories, at a fixed version and checked by SHA-256 (`installer/upscalers.py`; Streamline's few files are read out of
its 263 MB zip without fetching the rest). Without them, or offline, the game runs as before. A developer gets them with

    py -3 -m installer.upscalers run-hybrid

DLSS needs a GeForce RTX card. FSR 3.1 runs on every card, FSR 4 on the ones AMD's library offers it for.
