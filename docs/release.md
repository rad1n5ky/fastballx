# The players' download

`FastballX-<version>-windows.zip` holds the launcher, the setup and the port's own programs, about 80 MB. The setup builds
the game on the player's PC from the player's copy. Nothing of the game is in it.

## What is in the folder

| Path | What |
|---|---|
| `FastballX.exe` | the launcher (`launcher/`) |
| `engine/installer/` | the setup (`installer/`): one command per job, one JSON object per line to the launcher |
| `engine/python/` | python.org's embeddable Python, pinned by hash |
| `engine/tools/` | AnyPS5's relinker and unpacker, `make_run.py` |
| `engine/runtime/` | `kyty_gpu.dll`, its host library, AnyPS5's libraries |
| `engine/data/` | known hashes, the game patches, the switches the game starts with |
| `licenses/`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `README.txt`, `VERSION` | |
| *made on the player's PC:* `game/` | the built game, links to the player's copy, saves (`_sd`), `settings.ini`, shader cache |
| *also:* `logs/`, `backups/`, `reports/`, `launcher.ini`, `.update/` | |

An install (`installer/steps.py`): checks the PC and the game folder, unpacks five program files, links the data folders
(NTFS junctions, never copies), relinks the program with `patches/01.018.000.toml`, writes `game/fastballx-install.json`.
About 12 s on the development PC, 1 GB. Processors without AMD's own instructions (Intel) get them converted
(`--to-intel`); `FASTBALLX_ANY_PROCESSOR=1` builds that form on an AMD PC, to test it.

Removing links needs care: a plain recursive delete can follow a junction into the player's copy. Only
`installer/files.py: remove_tree` deletes in `game/`.

The updater (`installer/update.py`) asks GitHub for the newest release once a day at most, unless the player turned that off
(Settings > Look for updates). It installs nothing by itself. It checks the download against the SHA-256 GitHub lists, and puts the old files back if anything fails. It expects the
repository `sam110411/fastballx` and the asset name above.

## Making one

1. Raise `VERSION`. Write `docs/release-notes-<version>.md`.
2. Build what changed: `tools/build_engine.sh`, `tools/build_kyty.cmd`, `tools\build_launcher.cmd`. The patch queues in
   `engine/` must match the two checkouts.
3. Commit, so the tree is clean, then:

   ```
   py -3 -I tools/make_release.py --source
   ```

   It writes `work/release/FastballX/`, the zip, and the source zip. It refuses the folder when a file looks like game data,
   equals a file of the game, holds a key or a user folder, is a program outside its list, or is refused by Windows' loader;
   then it runs the setup and the launcher from the folder.
4. Unpack the zip somewhere else and play it: `engine\python\python.exe -I -X utf8 -m installer install --game <folder>` in
   `engine\` or the launcher, then `py -3 -I tools/test_release_run.py <release folder>`, which starts the game, presses
   through to the main menu and closes it.

## Before publishing

- `py -3 -I tools/check_content.py --all`: nothing of the game, no key, no personal path in the tracked files.
- Both zips go on the release page: the programs are GPL-2.0, and `FastballX-<version>-source.zip` is their source as
  built.
- The release notes credit AstroHybrid (`imnotsharingmyname/pcportastrobot`): its notice asks for it.
- No picture or video with more of the game than a normal screenshot, and no link to copies of the game.
