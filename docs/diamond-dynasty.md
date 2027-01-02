# Diamond Dynasty without a connection

The game keeps Diamond Dynasty on SDS's servers. Here a small server on the player's own PC answers instead, on 127.0.0.1 only. SDS's
servers and PSN are never contacted, nothing a player has there appears here, and the other way round. It is off until the player sets it up
on the launcher's **Diamond Dynasty** page. Off, the game is signed out as before.

## The parts

| Part | What it does |
|---|---|
| `engine/server/` in a release, `refs/fastball-server` here | The server. It is Fastball's (`tools/packages`, `tools/equipment`), the same for both versions of the game, fetched at the commit of `engine/SERVER_BASE` by `tools/setup_server.sh`. Changes to it are made there |
| `installer/diamond.py` | The setup: card list, card pictures, equipment (all from theshow.com), then the server once as a check |
| `installer/online.py` | Starts the server with the game, puts its certificate into the built `mlb26.exe` in place of the game's list, and hands the switches to the engine |
| AnyPS5 0013 | A local account, and a network that ends at this PC (`core/libs/LoopbackNetwork.hpp` lists the switches). Off without its variables |
| `launcher/app.cpp`, "Diamond Dynasty" | The page: setup, switches, the player's name |

## Where things are

- `content/`: what came from theshow.com. An update or a new install leaves it alone.
- `game/profile/offline-packages/`: the club and everything earned, and the server's certificate and key, made on this PC.
- `game/download0/`: what the game "downloads" from the server: rosters, pictures. Made again when it is missing.
- `game/logs/packages-server.log`: every request.
- The player's copy of the game is only read: the server runs with `--read-only`.

## Settings

Lines of `game/settings.ini`, with the names of Fastball's `mlb.cfg`. The launcher's page writes them; the server reads them when the game
starts.

| Key | Without it | |
|---|---|---|
| `MLB_DIAMOND_DYNASTY` | off | `1`: the server starts with the game |
| `MLB_NICKNAME` | OfflinePlayer | 3 to 16 letters, digits, `-` or `_`, a letter first |
| `MLB_DD_UNLOCK_ALL_CARDS` | off | any card can go into a squad |
| `MLB_DD_UNLOCK_ALL_STADIUMS` | on | |
| `MLB_DD_UNLOCK_ALL_COSMETICS` | on | |
| `MLB_DD_MAX_STUBS` | off | |
| `MLB_DD_TRACE` | off | writes requests and answers to `game/profile/offline-packages/dd-trace`, for developers |

`FASTBALLX_SERVER=<folder>` takes the server from another folder and turns it on by itself.

## Your own squad in Mini Seasons

A season begins with the squad that the player has built in My Squad. SDS's game makes one of the best cards instead. That one is a press
away: Squad Options, Generate Best Squad, on the season's squad page; the same again brings the player's own back. What is changed on that
page is the season's alone. The setup page's line "Your optimal Mini Season Squad has been automatically created" is the game's own and
stays.

## What this version of the game lacks

01.018.000 is older than part of the content (Spooky, the postseason and what came after): about 90 menu pictures and three bats. The server
does not offer the bats. For the pictures one of the game's own stands in (`dd_spare.py`), unless `content/pictures` has the real one;
"Copy from Fastball" takes those from the Switch version's files, which have them.

## Tests

`py -3 -I tools/test_diamond.py` and `tools/test_online.py` need neither game nor network. The server's own tests are in Fastball,
`tools/packages/tests`; `test_ps5.py` is about this version.
