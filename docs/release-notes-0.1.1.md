# FastballX 0.1.1

Fixes for AMD graphics cards, menus at their normal speed above 60 fps, and names can be typed again. **No game files are
included**; you need your own decrypted copy of MLB The Show 26 for PS5 with update 01.018.000.

**AMD graphics cards**

- The game no longer crashes within two minutes of its start.
- The picture no longer stands still for minutes the first time uniforms are chosen.

**All graphics cards**

- Holding a direction in a menu no longer runs through it too fast when the frame-rate limit is above 60.
- Editing a name no longer leaves the game waiting for ever: a text box opens to type it.
- Xbox button icons while a controller with Xbox labels is in use. The settings can pick a set by hand.
- "Compiling shaders" takes less time, and so do the pauses for new, large shaders.
- The game could overwrite a frame's data before all of it was copied for the graphics card. It no longer can. This may have
  been behind a rare graphics card hang in play; that is not proven.

**Updating from 0.1.0:** the launcher offers the update. It builds the game again afterwards, and the first start compiles all
shaders once. Saves and settings stay.

Known: busy match scenes do not hold 60 fps yet. The AMD fixes were tested by their author on a Radeon RX 9070 XT, everything
else on a GeForce RTX 3060 Ti. Reports from other hardware are very welcome.

Thanks to radinsky (rad1n5ky) for the AMD fixes, the faster shader translation and the frame data fix, and to 987G for the text
box and the button icons.

FastballX is built on [AnyPS5](https://github.com/boykopovar/AnyPS5), [KytyPS5](https://github.com/Jetsku/KytyPS5) and the
AstroHybrid series of [imnotsharingmyname/pcportastrobot](https://github.com/imnotsharingmyname/pcportastrobot). GPL-2.0;
the source as built is `FastballX-0.1.1-source.zip`.

Fan project, not affiliated with Sony Interactive Entertainment, San Diego Studio or MLB.
