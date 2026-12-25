# Agent runbook: build, run, and administer the local Medievia server

This document is for AI agents (or people) automating against **this checkout** of the
legacy Medievia MUD. It explains how to build the game, start it, and use the
`medievia-admin` MCP server to create accounts, reset passwords, back up saves, and run
scripted player sessions.

Read the rules below before running anything. The detailed background lives in
[docs/local-game.md](docs/local-game.md) and [mcp/README.md](mcp/README.md); this file is
the operating summary.

## Hard rules

- **Local only.** Nothing here contacts `medievia.com` or any remote host. The game binds to
  `127.0.0.1` only, and the MCP server refuses non-loopback targets (including the hostname
  `localhost`). Never add a public bind address, port forward, or remote target. (`MEDIEVIA_BIND`
  exists solely so the Docker image can publish a port; do not set it here.)
- **Never run the binary directly from `src/`.** Always go through `tools/local_game.py`, which
  copies the runtime data into `build/local/` and runs from there. Running the binary from
  the source tree would modify the original world files and saves.
- **Use disposable credentials.** Passwords use legacy DES `crypt` (only the first 8
  characters matter). Treat every password here as public.
- **Edit player files only while that player is offline.** The running game rewrites a
  player's file when the player saves or quits, overwriting any MCP change.
- Anyone with local TCP access can reach this legacy server. Keep it on a trusted machine.

## Quick start

Run everything from the repository root (`/home/efriday/Projects/Medievia` on this machine).

```sh
./tools/local_game.py run          # builds if needed, seeds build/local/ once, starts on 127.0.0.1:4000
./tools/local_game.py mcp          # stdio MCP server for that game (game must have run once)
```

Then, from an MCP client, call `server_status` and confirm `game_listening` is `true` and
`save_dir` ends in `build/local/save`.

## Prerequisites

x86-64 Linux with: GNU Make, GCC with `-m32` support, 32-bit glibc, 32-bit libcrypt with
legacy DES support (`lib32-glibc`, `lib32-libxcrypt` on Arch), Python 3, `uv`, and Python
3.11+ for the MCP server and tests. The game is a 32-bit i386 executable; the player-file
layout is asserted at compile time and requires that target.

## Build

`./tools/local_game.py run` builds automatically. To build without starting:

```sh
make -C src local                  # produces build/game/medievia
```

The `local` target compiles the sources directly as 32-bit objects, uses the GNU89
dialect, and asserts the 2,048-byte i386 player record layout (`src/save.c`). Legacy
compiler warnings are expected.

## Start, check, stop

Foreground:

```sh
./tools/local_game.py run                      # Ctrl+C to stop after players have quit
```

Background as a transient systemd user unit (does not survive reboot):

```sh
systemd-run --user --unit=medievia-local --collect --working-directory="$PWD" "$PWD/tools/local_game.py" run
systemctl --user status medievia-local
tail -n 15 build/local/game.log
ss -ltnp 'sport = :4000'
systemctl --user stop medievia-local
```

- Wait for `Online and ready` in `build/local/game.log` before connecting.
- The game listens on `127.0.0.1:4000` only. Connect a MUD client or `bot_connect` there.
- Use `--port NUMBER` on both `run` and `mcp` for a different port. Ports must be
  1025–65535; 1220 and 7777 are reserved for incomplete legacy boot modes and are refused.
- A second `run` against the same `build/local/` fails with `already in use` (the wrapper
  holds `build/local/game.lock`).
- First launch copies `board/`, `lib/`, `save/`, and the other runtime directories into
  `build/local/`. Later launches reuse that tree.
- To reset the world: stop the game and MCP, move `build/local/` aside, start again.

## Run the MCP server

The wrapper is the normal entry point. It requires the game to have run once (it checks
`build/local/.initialized`), then sets these variables and execs the stdio server:

| Variable | Value set by the wrapper |
|---|---|
| `MEDIEVIA_ROOT` | `build/local` |
| `MEDIEVIA_SAVE_DIR` | `build/local/save` |
| `MEDIEVIA_STATE_DIR` | `build/local/mcp/state` (backups, test-account credential files) |
| `MEDIEVIA_GAME_HOST` | `127.0.0.1` |
| `MEDIEVIA_GAME_PORT` / `MEDIEVIA_ALLOWED_PORTS` | the `--port` value (default 4000) |

Client configuration ([mcp/mcp.example.json](mcp/mcp.example.json)):

```json
{
  "mcpServers": {
    "medievia-admin": {
      "command": "/home/you/Projects/Medievia/tools/local_game.py",
      "args": ["mcp"]
    }
  }
}
```

Replace the path with the checkout location. Pass the same `--port` you gave `run`, e.g.
`"args": ["mcp", "--port", "4100"]`.

Standalone (talks to the original `save/` unless you override the environment):

```sh
cd mcp
uv sync                            # installs the server and dev deps into mcp/.venv
uv run medievia-admin-mcp          # stdio; normally launched by an MCP client
```

Configuration comes from `MEDIEVIA_MCP_CONFIG` (a TOML file, see
[mcp/config.example.toml](mcp/config.example.toml)) or the `MEDIEVIA_*` variables above.
The game host must be a numeric loopback literal (`127.0.0.1`); hostnames are refused.

## Use the MCP tools

Every tool returns `{"ok": true, ...}` on success or `{"ok": false, "error": "..."}` on
refused or invalid input. There is no shell, exec, or arbitrary-file tool.

| Tool | Arguments | Purpose |
|---|---|---|
| `server_status` | – | Save-dir stats, backup count, writability, whether the game port answers, active bot sessions. |
| `list_players` | `prefix=""`, `limit=100` | List player save files. |
| `get_player` | `name` | Decoded player record. The password hash is never returned. |
| `create_player` | `name`, `password`, `level=2`, `char_class=4`, `sex=1`, `load_room=0` | New mortal player file. Class 1 mage, 2 cleric, 3 thief, 4 warrior; sex 0/1/2; level 1–30. |
| `set_password` | `name`, `new_password` | Change only the 10 hash bytes; everything else stays byte-identical. |
| `verify_password` | `name`, `password` | `match: true/false`. |
| `create_test_accounts` | `prefix="Tester"`, `count=5`, `level=2`, `char_class=4`, `reveal_passwords=false` | Backup first, then create `<Prefix>aaa`, `<Prefix>aab`, … with random 8-character passwords. Returns `created`, `credentials_file`, `safety_backup`; inline `credentials` only if `reveal_passwords=true`. |
| `backup_saves` | `label=""` | Timestamped `0600` tar.gz of `save/`; prunes to `max_backups`. |
| `list_backups` | – | Available backups. |
| `restore_player` | `backup`, `name`, `confirm=false` | Restore one player file from a backup; safety backup first; needs `confirm=true`. |
| `bot_connect` | `name=""`, `password=""`, `port=0`, `host=""` | Open a telnet session to the local game and optionally log in. Returns `session`, `output`. Passwords are redacted from output and transcripts. |
| `bot_send` | `session`, `command`, `wait_seconds=1.0`, `until=""` | Send one line (max 256 printable chars) and return the response; stops early when `until` appears. Returns `output`, `closed`. |
| `bot_read` | `session`, `wait_seconds=1.0` | Read pending output without sending. |
| `bot_transcript` | `session`, `tail_bytes=8192` | Last 64 KiB of the redacted session transcript. |
| `bot_list` | – | Open bot sessions. |
| `bot_disconnect` | `session` | Close a session. |

Limits: at most 8 sessions, 16 KiB per read, 10 s max wait per read, `max_batch` accounts
per batch, `max_backups` retained backups.

### Account rules

- Names are 2–13 letters with only the first letter uppercase; existing names are refused
  case-insensitively. Passwords are 6–10 characters; legacy DES uses the first 8.
- **Create accounts at level 2 or higher.** The game does not save characters below level 2.
- New characters get test defaults (stats 13, title "the Tester", `load_room` 0). Immortal
  levels (31+) cannot be granted; there are no delete, rename, or ban tools.

### Scripted login recipe

`bot_connect` with a name and password stops at the first post-login question. A complete
first login looks like this (each `bot_send` uses the session ID from `bot_connect`, with
`until` set to the text to wait for):

| Step | Send | Wait for (`until`) |
|---|---|---|
| 1. `bot_connect(name, password)` | – | `Title(y/n)?` in the returned `output` |
| 2. | `n` | `Press [ENTER]` |
| 3. | `""` | `Press RETURN` |
| 4. | `""` | `Enter Medievia (play)` |
| 5. | `1` | `Welcome to the magical lands` |
| 6. | `look`, `score`, `who`, … | the command's output |
| 7. | `quit` | `Are you sure you want to quit?` |
| 8. | `y` | `Farewell Friend!` and `closed: true` |
| 9. | `bot_disconnect(session)` | – |

Always `quit` and confirm before disconnecting; dropping the socket without quitting can
leave the character in the world. Verify the save with `get_player` afterwards
(`load_room` 3099 is the Adventurers' Guild, `played_seconds` should have increased).

For a batch: `create_test_accounts(prefix, count)` then read `name password` lines from
`credentials_file` (mode `0600`) and log in with each.

## Verify the setup

```sh
uv run --project mcp --frozen pytest -q mcp/tests
uv run --project mcp --frozen pytest -q -c mcp/pyproject.toml tools/test_local_game.py
```

The first command runs the isolated MCP suite (59 tests). The second builds the game,
boots a fresh copy in a temporary `build/medievia-test-*/` on a separate loopback port,
and drives the real game over stdio MCP: account creation, login and commands, quit and
reload, offline password reset, old-password rejection, byte-exact restore, and a batch
login. It cleans up its instance on exit.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `mcp` exits with `start the game once before launching MCP` | `build/local/.initialized` is missing. Run `./tools/local_game.py run` once, then retry. |
| `run` exits with `already in use` | Another instance holds `build/local/game.lock`. Stop it (`systemctl --user stop medievia-local`) or find the `medievia` process. |
| `Refusing to use uninitialized directory` | `build/local/` exists without `.initialized` (an interrupted first copy). Move it aside and start again. |
| `game_listening` is `false` | The game is not up or uses another port. Check `ss -ltnp`, `build/local/game.log`, and that `run` and `mcp` share the same `--port`. |
| Connection refused from a client | Wait for `Online and ready` in the log; confirm the client targets `127.0.0.1:4000` on the same machine. |
| `non-loopback` or `not allowed` error | `MEDIEVIA_GAME_HOST` must be a numeric loopback literal and the port must be in `MEDIEVIA_ALLOWED_PORTS`. `localhost` is refused by design. |
| Password change "didn't take" | The player was online and the game rewrote the file on quit. Make edits while the player is offline. |
| Missing `uv` or Python 3.11+ | Install `uv`; the MCP server requires Python 3.11+. |
| 32-bit build or link errors | Install `gcc` multilib, `lib32-glibc`, and `lib32-libxcrypt` (DES support). |

## Optional: drive a real Mudlet client

Mudlet 5.1+ can expose its own MCP bridge (`mudlet --mcp-bridge`, "MCP server" enabled in
Mudlet's settings, listening on `127.0.0.1:11235` by default). Its `lua` tool runs Lua
inside an open profile, so an agent can drive a genuine client: `send("command")`,
`getLines()` to read the console, `reconnect()`. Create a profile pointing at
`127.0.0.1:4000` with TLS off. This is separate from `medievia-admin`; use it when you need
a real client's view of the game, and the admin MCP for accounts, saves, and headless bots.
