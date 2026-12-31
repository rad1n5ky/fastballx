# FastballX 0.1.2

NVIDIA DLSS and AMD FSR, frame generation, a fix for RTX 50 cards, faster AMD cards, and nightly builds for those who want
them. **No game files are included**; you need your own decrypted copy of MLB The Show 26 for PS5 with update 01.018.000.

**DLSS and FSR** (settings menu, F1 in the game)

- NVIDIA DLSS on RTX cards, AMD FSR 3.1 on every card: from native size, for a smoother and steadier picture, down to Ultra
  Performance. Both have a sharpness slider. They switch while you play.
- Players, helmets, gloves and bats have their own motion, so they leave fewer ghosts when they move.
- DLSS frame generation shows two pictures for each one of the game. RTX 40 and 50 cards have it from NVIDIA. RTX 20 and 30 cards
  need the [MFG Unlocker](https://github.com/dashdogy/MFG-Unlocker) by dashdogy and Windows' "Hardware-accelerated GPU
  scheduling": put `MFGUnlocker.dll` into a folder `mfg-unlocker` beside the built game (`game`) and turn it on in the menu.
- The setup downloads the DLSS and FSR files from NVIDIA's and AMD's own pages. They are not in this download.

**NVIDIA RTX 50 cards**

- The game no longer stops at the title screen.

**AMD graphics cards**

- The uniform screens take the graphics card about a fifth of the time they did.
- The first start stands still for much less long: new graphics programs are built ahead, several at once.

**Launcher**

- **Nightly builds** (Settings, off by default): offers the builds made between two versions as well. They have the newest changes
  first and are tested less. Switched off again, the launcher offers the way back to the newest finished version.
- It no longer stops when its window is shrunk to nothing.

**Updating:** the launcher offers the update. It builds the game again afterwards, and the first start compiles all shaders
once. Saves and settings stay.

**Known**

- FSR frame generation cannot be chosen on NVIDIA cards for now: it could freeze the picture. On AMD and Intel cards it is untested.
- DLSS and FSR were tested on a GeForce RTX 3060 Ti only. FSR 4, which is for newer Radeon cards, and DLSS on RTX 40 and 50
  cards are untested. The RTX 50 fix was found on an RTX 5090 by switching off what caused the stop; this build itself has not run on
  one yet.
- At Ultra Performance, chalk lines far away show stairs.
- Busy match scenes do not hold 60 fps yet.

Reports from other hardware are very welcome.

Thanks to radinsky (rad1n5ky) for the RTX 50 fix, the AMD work and the launcher fix.

FastballX is built on [AnyPS5](https://github.com/boykopovar/AnyPS5), [KytyPS5](https://github.com/Jetsku/KytyPS5) and the
AstroHybrid series of [imnotsharingmyname/pcportastrobot](https://github.com/imnotsharingmyname/pcportastrobot). GPL-2.0;
the source as built is `FastballX-0.1.2-source.zip`.

Fan project, not affiliated with Sony Interactive Entertainment, San Diego Studio, MLB, NVIDIA or AMD.
