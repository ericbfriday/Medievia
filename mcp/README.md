# medievia-admin MCP server

A stdio [MCP](https://modelcontextprotocol.io) server, built on the official Python SDK, for
administering **this local checkout** of the legacy Medievia MUD. It reads and writes the configured
player files directly. It can also run scripted player ("bot") sessions against a copy of
the game running on this machine. It never contacts medievia.com or any other remote host.

## Install and run

For the [local game](../docs/local-game.md), start `./tools/local_game.py run`
from the repository root. Configure your client using [mcp.example.json](mcp.example.json),
replacing the checkout path with your own. The wrapper launches the stdio server via
`uv`, pins it to the game port and uses `build/local/save/` and `build/local/mcp/state/`.

For standalone administration, the following commands use the environment or
TOML defaults below. Without overrides they operate on the original saves.

```sh
cd mcp
uv sync                               # installs mcp + dev deps into mcp/.venv
uv run medievia-admin-mcp             # stdio server; normally launched by an MCP client
uv run pytest -q                      # isolated MCP suite
```

Standalone settings come from `config.example.toml` (via `MEDIEVIA_MCP_CONFIG`) or from env vars:

| Variable | Default |
|---|---|
| `MEDIEVIA_ROOT` | repository root (parent of `mcp/`) |
| `MEDIEVIA_SAVE_DIR` | `$ROOT/save` |
| `MEDIEVIA_STATE_DIR` | `$ROOT/mcp/state` (backups, credential files; git-ignored) |
| `MEDIEVIA_GAME_HOST` / `MEDIEVIA_GAME_PORT` | `127.0.0.1` / `4000` |
| `MEDIEVIA_ALLOWED_PORTS` | the game port (comma-separated list) |

## Tools

| Tool | What it does |
|---|---|
| `server_status` | Counts player files and backups, says whether the save dir is writable, checks whether the game port answers on loopback, and lists bot sessions. |
| `list_players`, `get_player` | Lists players and reads a decoded player record. The password hash is never returned. |
| `create_player` | Writes a new mortal player file (level 1–30, class 1–4, sex 0–2). Names that already exist, ignoring case, are refused. |
| `set_password` | Changes or resets a password. Only the 10 `pwd` bytes change; all other data, including the trailing object records, stays byte-identical. |
| `verify_password` | Checks a password against the stored hash. |
| `create_test_accounts` | Takes a backup first, then creates `<Prefix>aaa`, `<Prefix>aab`, … with random 8-character passwords. Credentials are persisted before each account is created to a `0600` file in the state dir and are returned inline only if `reveal_passwords=true`. |
| `backup_saves`, `list_backups` | Writes a timestamped `0600` tar.gz of `save/` (regular files only, no symlinks) and prunes to `max_backups`. |
| `restore_player` | Restores one player file from a backup. Takes a safety backup first and requires `confirm=true`. |
| `bot_connect`, `bot_send`, `bot_read`, `bot_transcript`, `bot_list`, `bot_disconnect` | Opens a telnet session to the local game, handles the name and password prompts from `main.c`/`nanny.c`, then sends one command line at a time. |

Every tool returns `{"ok": true, ...}`, or `{"ok": false, "error": "..."}` for refused or invalid input.
There is no shell, exec, or arbitrary-file tool.

## How it works with the game's formats

* **Player file**: `save/<first letter>/<Name>` holds one `struct char_file_u` (`src/mob.h`) followed by
  object records. `medievia_admin/pfile.py` reproduces the struct as compiled for the original
  32-bit i386 target (natural alignment, 4-byte `int`/`long`/`time_t`/pointer, `sizeof` = 2048).
  The tests check this layout against the real `save/v/Vryce`: name at 1593, pwd at 1613, and a
  byte-exact round trip. Object records are kept verbatim and never interpreted.
* **Credentials**: these match `nanny.c`, which does `strncpy(pwd, crypt(pw, name), 10)`. The server calls the
  system `crypt(3)` from `libcrypt` through ctypes, which is the same routine the game uses, purely so the
  hashes interoperate. Name and password rules also follow `nanny.c`: names are 2–13 letters with only
  the first letter uppercase; passwords are 6–10 characters.

## Safety properties

* **Loopback only**: the host must be a numeric IP literal that is loopback (`127.0.0.0/8`, `::1`,
  or IPv4-mapped loopback). Hostnames are refused, including `localhost`, so DNS or the hosts file
  cannot redirect a connection. The port must also be in `allowed_ports`.
* **Bounded I/O**: at most 8 sessions; each command is one printable line of at most 256 characters;
  each read returns at most 16 KiB and waits at most 10 s; each transcript keeps the last 64 KiB.
  Player files over 1 MiB are refused, and batches are capped at `max_batch`.
* **Redaction**: login passwords are replaced with `[REDACTED]` in returned output and in stored
  transcripts, including when the server echoes them back. Hashes are never returned.
* **Safe file operations**: paths come only from validated names, and `lstat` and `O_NOFOLLOW` refuse
  symlinks. Writes go to a temp file, are fsynced, and replace the original atomically. New account creation atomically refuses existing paths. Backup retention must be 1–1000. A `flock` on
  `save/.mcp-admin.lock` serialises the server's own writers. The backup dir cannot be inside `save/`.

## Limitations (read these)

* **Local integration** is tested against the real 32-bit game over stdio and loopback.
  The [local guide](../docs/local-game.md) covers the test and login prompts. After a successful
  `bot_connect`, send `n`, `""`, `""`, `1` separately to enter the world.
* **Edit files while the player is offline.** The running game rewrites a player's file whenever that
  player saves or quits, which would overwrite changes made here. The game does not take the
  server's lock.
* New characters get conservative test defaults: stats 13, 20 HP per level, no skills, `load_room` 0,
  and the title "the Tester". These are not the exact values from the game's character-creation menus.
  The game itself skips saving characters below level 2, so the default level is 2.
* Legacy DES `crypt` only uses the first 8 password characters, a property of the original game.
  Use disposable credentials. The local build removes the old master-password bypass.
* Immortal levels (31 and above) cannot be granted, and there are no delete, rename, or ban tools.

Batch credential files may contain an unused entry if account creation fails after credentials are persisted. They remain in the state directory for recovery.
