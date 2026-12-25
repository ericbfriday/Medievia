# Running the historical game locally

Run commands from the repository root. The game listens only on IPv4 loopback.
Use disposable passwords and a trusted machine. Anyone with local TCP access
can reach this legacy server. Keep the port private and avoid forwarding it.

## Start and stop

On x86-64 Linux you need GNU Make, Python 3, GCC with `-m32` support, the
32-bit C runtime and 32-bit libcrypt with legacy DES support. The tested Arch
system has `gcc`, `make`, `python`, `lib32-glibc`, and `lib32-libxcrypt`.
MCP and the integration test also use `uv`, Python 3.11+ and native libcrypt.

Run in the foreground and use Ctrl+C to stop after players have quit.

```sh
./tools/local_game.py run
```

For a background game under systemd, start a transient user service instead.
The unit is collected on stop and won't start automatically after reboot.

```sh
systemd-run --user --unit=medievia-local --collect --working-directory="$PWD" "$PWD/tools/local_game.py" run
systemctl --user status medievia-local
tail -n 15 build/local/game.log
ss -ltnp 'sport = :4000'
```

Wait for `Medievia is Online and ready` in the latest boot log. The historical
world includes exits to absent rooms. The loader logs and drops those exits.
Connect a MUD client to `127.0.0.1` on port `4000` or use the MCP client below.
Use `quit` and confirm with `y` before stopping the service.

```sh
systemctl --user stop medievia-local
```

## Administer the same game via MCP

Use the absolute path to `tools/local_game.py` with argument `mcp` as the
stdio server in your MCP client. See [example configuration](../mcp/mcp.example.json)
and the [MCP tool guide](../mcp/README.md). Run the game once before launching
the MCP server. For a different port, pass the same `--port NUMBER` to both
`run` and `mcp`. Ports 1220 and 7777 select incomplete legacy boot modes.

1. Call `server_status`. Confirm `game_listening` and check that `save_dir`
   ends in `build/local/save`.
2. Use `create_player` with a new name and a disposable password. Use the
   default level 2 or higher so the game saves on quit.
3. Call `bot_connect` with the name and password. A successful login reaches
   the `Title(y/n)?` question. Each `bot_send` needs the returned session ID.
4. Send `n` for monochrome, then two separate empty strings (`""`) for the
   title and message of the day, then `1` to enter. Try `look`, `score`, and `who`.
5. Send `quit`, read the inventory warning, then send `y` to confirm. Check for
   the farewell and closed socket, then call `bot_disconnect`. Disconnecting
   without quitting can leave the character in game. Only change passwords
   or restore saves while the character is offline.

## Files and verification

`make -C src local` builds `build/game/medievia`. The target compiles the
sources directly as 32-bit objects, uses the GNU89 dialect and checks the
i386 player record size (2,048 bytes) and offsets at compile time.
Legacy compiler warnings remain. The local login path checks each player's
password and removes the historical master-password and forced-reset bypasses.

The first launch copies runtime data, including `lib/` and `save/`, into
`build/local/`. Subsequent launches reuse it. The wrapper locks the directory,
sets the working directory for the game's relative paths, and creates the
port-specific catacomb flag needed by the wilderness allocator. Running the
binary directly from `src/` would modify the original data. The game log is
`build/local/game.log`. Backups and test credentials live in
`build/local/mcp/state/`. To start over, stop the game and MCP, then move
`build/local/` to a private backup location before restarting.

Run the existing suite and the real integration test with the locked dependencies.

```sh
uv run --project mcp --frozen pytest -q mcp/tests
uv run --project mcp --frozen pytest -q -c mcp/pyproject.toml tools/test_local_game.py
```

The second command builds the game, boots a fresh copy in a temporary
`build/medievia-test-*/` directory on a separate loopback port, and starts
MCP over stdio. It exercises account creation, login and gameplay, quitting
and reloading a save, offline password reset, old-password rejection, login
with the new password, byte-exact restoration and a batch account login.
It stops that instance and removes its data on exit. The tests cover the
local login and administration paths. Other gameplay systems remain unverified.
