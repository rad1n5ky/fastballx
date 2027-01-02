# FastballX: MLB The Show 26 for PS5, native on Windows

FastballX runs the PlayStation 5 version of **MLB The Show 26** (`PPSA30630`, update **01.018.000**) as a Windows
program. The game's own x86-64 code runs directly on the PC; its system libraries are reimplemented, and its graphics are
translated to Vulkan while it runs. It is not an emulator with a console inside, and it contains nothing of the game: you
bring your own copy.

> **Fan project.** Not affiliated with, endorsed by or connected to Sony Interactive Entertainment, San Diego Studio, MLB
> or Nintendo. This repository and its downloads hold no game code, game data, saves or keys. You need your own legally
> obtained copy of the game.

It is the sister of [Fastball](https://github.com/sam110411/fastball), the same idea for the Nintendo Switch version.

## Status

Early, and playable offline: Exhibition, Road to the Show, Franchise, the menus and local saves. On the development PC
(Ryzen 5 5600X, RTX 3060 Ti 8 GB) most scenes run at 60 fps; **specific busy match scenes do not hold 60 fps yet**, and that is what is
being worked on. Diamond Dynasty can be played against the CPU, from a small server on your own PC
([docs/diamond-dynasty.md](docs/diamond-dynasty.md)). Online play is out of scope: the port never contacts the game's servers.

It has been tested on that one PC. AMD and Intel graphics cards, and Intel processors, are expected to work and need
testers ([reporting a problem](#when-something-goes-wrong)).

## Playing it

You need:

- Your own **decrypted copy of the PS5 game with update 01.018.000**, in one folder (the one with `eboot.bin`, `CROSS`,
  `PS4`, `PS5`) on a disk of the PC. It is only read. It stays where it is and has to stay there: the game loads its data
  from it, which is why the install itself takes only about 1 GB.
- Windows 10 (1803) or 11, 64-bit; a processor with AVX2; a graphics card with Vulkan 1.3, 8 GB recommended; 16 GB of
  memory.

Then:

1. Download `FastballX-<version>-windows.zip` from [Releases](https://github.com/sam110411/fastballx/releases) and unpack
   it to a folder of its own on an NTFS disk (not Program Files).
2. Start **`FastballX.exe`**. It looks for the game on your disks, or you choose its folder. **Install** builds the game
   for your PC, in about a minute.
3. If you played the Switch version, it offers to bring your saves along (below).
4. **Play.** The first start compiles the graphics programs and is slower than later ones.

| In the game | |
|---|---|
| **F1**, or **both sticks pressed** (L3 + R3) | Settings menu: frame-rate limit, performance overlay, fullscreen, NVIDIA DLSS or AMD FSR (upscaling, frame generation), volume, vibration, button icons |
| F2 | Performance overlay |
| F11 | Fullscreen |

### Saves from the Switch version

FastballX finds the saves of MLB The Show 26 in Ryujinx, yuzu and its successors, and Fastball, shows what each one is
(Road to the Show, Franchise, ...) and converts the ones you pick. The Switch saves are not changed. A save that already
exists here is only replaced when you say so, and is copied to `backups` first. **Saves > Back up the PS5 saves** makes a zip
of all of them at any time.

### Updates

The launcher looks for a new version once a day and offers it; **Settings > Look for updates** turns that off. **Settings > Nightly
builds** offers the builds made between two versions as well: the newest changes first, tested less. Switched off again, it
offers the way back to the newest finished version.

### When something goes wrong

**Tools > Repair the game** builds it again and keeps saves and settings. **Tools > Make a report** writes a zip with the
logs and what the PC is, without your user name, saves or game files; attach it to an
[issue](https://github.com/sam110411/fastballx/issues). Nothing is ever uploaded by the program.

To uninstall, use **Tools > Remove the built game** first, then delete the folder. (The install holds links into your game
folder; that button takes the links away and leaves your copy alone.)

## How it works

- **[AnyPS5](https://github.com/boykopovar/AnyPS5)** converts the game's executable into a Windows one ("relinking") and
  supplies the PS5's system libraries. Our changes: [`engine/anyps5-patches`](engine/anyps5-patches).
- **[KytyPS5](https://github.com/Jetsku/KytyPS5)**'s graphics stack, joined to it with the AstroHybrid series of
  **[pcportastrobot](https://github.com/imnotsharingmyname/pcportastrobot)**, translates command buffers and shaders to
  Vulkan. Our changes: [`engine/kyty-patches`](engine/kyty-patches).
- **[`patches`](patches)**: small changes to the game's own code (render size, frame rates above 60), applied on the
  player's PC while it is built.
- **[`launcher`](launcher)** and **[`installer`](installer)**: the window above and the work behind it.

## For developers

[docs/building.md](docs/building.md) sets up a PC; [AGENTS.md](AGENTS.md) is the map of the project and its rules;
[docs/release.md](docs/release.md) makes the players' download. Contributions: [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits and licence

- **AnyPS5** by boykopovar and its contributors: the relinker and the system libraries.
- **Kyty** by InoriRus, **KytyPS5** and its **int21** line by their contributors: the graphics stack.
- **AstroHybrid / pcportastrobot** by [imnotsharingmyname](https://github.com/imnotsharingmyname/pcportastrobot): the
  design of joining the two, and the patch series this project is built on.
- **Fastball**: the setup's and updater's design, the save format, and most of what is known about the game's engine.
- **show26-pc**, another port of this game: findings, credited where they are used in `docs/`.
- **VODKA**: the look that inspired the in-game settings menu and the launcher (own code).

FastballX is free software under the **GNU General Public License, version 2** ([LICENSE](LICENSE)), as AnyPS5 and Kyty are.
Everything included from others: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). MLB The Show is a trademark of its
owners.
