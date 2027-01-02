# Contributing to FastballX

Contributions are welcome. The open problem is speed in busy match scenes; [FINDINGS.md](FINDINGS.md) lists what is known,
with evidence, and what was tried and dropped. Reports from other graphics cards and processors help as much as code.

**Scope.** The PS5 version 01.018.000, offline: Exhibition, Road to the Show, Franchise, Diamond Dynasty against the CPU with
a server on the same PC, menus, local saves. Online play is out of scope, and the port never contacts the game's servers.

**Never in a commit, an issue or a release:** the game's files or anything made from them (executables, modules, relinked
or unpacked programs, shaders, assets, frame recordings, saves), keys, tokens. `tools/check_content.py` runs before every
commit (`tools\setup_dev.cmd` turns it on) and refuses them, as well as paths with somebody's user folder. Do not ask for or
link to copies of the game.

**Setting up:** [docs/building.md](docs/building.md). **The project's map and rules:** [AGENTS.md](AGENTS.md). In short:

- A change comes with its evidence: what was wrong, how it was found, before and after. For speed, the same scene on the same
  PC in alternating rounds ([docs/frame-replay.md](docs/frame-replay.md)), median and 95th percentile.
- Changes to AnyPS5 or Kyty are numbered patches in `engine/`, general enough to go upstream: no special case for this
  game inside their code.
- Changes to the game's own code are entries in `patches/`, with the bytes they expect and a comment that says why they are
  safe.
- Diagnostics cost nothing in normal play.

By contributing you agree that your work is distributed under the project's licence, GPL-2.0.
