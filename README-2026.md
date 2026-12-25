# Medievia IV — 2026 Build & Run Guide

This directory contains the leaked Medievia IV MUD source (a DikuMUD-derived
codebase from ~1996). It was written for SPARC-era GCC 2.x and does not build
or run unmodified on a modern toolchain. This document describes what had to
be changed, and how to build, run, and connect to the game today.

## TL;DR

```sh
docker build -t medievia .
docker run -d -p 4000:4000 --name medievia medievia
telnet localhost 4000
```

Boot takes roughly 2–4 minutes (the catacomb generator's analysis passes are
CPU-bound). The server logs `******* Medievia is Online and ready *******`
when it is up; connections made earlier just wait at the name prompt.

## Toolchain

Plain C89/K&R-era C built with `gcc` and `make`:

- `src/Makefile` builds every `.c` in `O_FILES` into the `medievia_online`
  binary. Links with `-lm -lcrypt`.
- Build profile macros come from `MYPROFILE` in the Makefile
  (`-DHASHTABLE -DMEDTHIEVIA` in this tree).
- On Debian/Ubuntu you need `gcc`, `make`, `libc6-dev`, and `libcrypt-dev`
  (the package that provides `libcrypt.so` / `crypt.h`).

The stock `O_FLAGS = -O3` no longer works with modern GCC, so the build is
invoked with an override:

```sh
make -C src medievia O_FLAGS="-O2 -std=gnu89 -fcommon -fno-strict-aliasing -w"
```

- `-std=gnu89` — the sources rely on K&R and C89 semantics.
- `-fcommon` — required since GCC 10 (multiple tentative definitions of the
  same global across translation units).
- `-fno-strict-aliasing` — 90s code does things modern aliasing analysis
  miscompiles.

## Layout and path requirements

The server is started from inside `src/`; all data paths are relative to it
(`../lib`, `../save`, `../board`, ...). After argument parsing the process
`chdir()`s into `../lib` ([db.h](src/db.h)).

The command log (`commands.log`) is opened relative to the working
directory, so the tree can live anywhere as long as `src/` is writable —
the first log write segfaults if the file cannot be opened. The Docker
image still installs the tree at `/home/medievia`.

The listener binds to `127.0.0.1` only. Set `MEDIEVIA_BIND` to an IPv4
address to change that; the Docker image sets it to `0.0.0.0` so published
ports can reach the server. Outside Docker, leave it unset.

Player saves go to `../save/<first letter>/<name>`; the Dockerfile creates
`save/a` through `save/z` (the shipped tree only contained `save/v`).

## What had to be changed (and why)

### 1. Raw multi-line string literals (19 files, ~520 lines)

The code relies on a GCC 2.x extension that allowed string literals to span
multiple source lines with embedded newlines, e.g. in `act_comm.c`:

```c
send_to_char("
\rSorry due to the abusive people in the world...
```

Modern GCC rejects this. Every affected line was spliced with `\n\`
continuations, which preserves the exact output the original compiler
produced (newline kept in the string):

```c
send_to_char("\n\
\rSorry due to the abusive people in the world...\n\
```

Files: `act_comm.c`, `act_info.c`, `act_oth.c`, `act_wiz.c`, `act_wiz2.c`,
`catacomb.c`, `changes.c`, `death.c`, `editor.c`, `flying.c`, `formatn.c`,
`interp.c`, `limits.c`, `magic.c`, `main.c`, `nanny.c`, `pigeon.c`,
`room_act.c`, `spec_pro.c`, `utility.c`.

### 2. `utils.h` — `crypt()` declaration

The header re-declared `crypt()` K&R-style, conflicting with modern glibc.
On Linux it now includes `<crypt.h>` instead. This matters at runtime: with
no visible prototype, `crypt()` returns a truncated `int` pointer, and the
first password prompt segfaulted inside `strncpy`.

### 3. `main.c` — `inet_ntoa()` prototype and cast-lvalue

- The bogus `extern char *inet_ntoa(struct in_addr *in)` (wrong ABI — the
  real function takes `struct in_addr` by value) was removed and
  `<arpa/inet.h>` is included instead. With the wrong/no prototype the
  returned pointer was garbage and every incoming connection crashed the
  server in `new_descriptor()`.
- `(struct char_data *) vict_obj = ch;` (GCC 2.x cast-as-lvalue) became
  `vict_obj = ch;`.

### 4. `files.c` — `downtxt[]` buffer overflow

`down.txt` is 1142 bytes but `downtxt` was `char downtxt[1000]`.
`file_to_string()` only bounds-checks against `MAX_STRING_LENGTH` (8192), so
boot overwrote ~140 bytes of adjacent globals — including `mob_index_array`
(the ASCII `"tart soo"` from *"PLAYER TEST will start soon!"* turned up as
`mob_index[0].pos`), killing boot with `FREAD_STRING: EOF` at "Loading
mobile #0". `downtxt` and `wmfha` are now `MAX_STRING_LENGTH` (8192) bytes
—the bound `file_to_string()` actually checks—in `files.c` and the
`extern`s in `act_wiz.c`, `act_wiz2.c`, `nanny.c`, `online.c`.
`wmfhagreement.txt` is 1249 bytes against the old 1300-byte buffer.

### 5. `catacomb.c` — unbounded boot loops in `analyze_room4()`

Three rejection-sampling loops (placing P/M/R cave rooms) only incremented
their counter on a hit, so with an unlucky PRNG seed they spun at 100% CPU
indefinitely — observed as boot hanging forever at *"CATACOMB: Analyzing
Rooms Pass 4....Re-Morphing Tunnels"*. The rest of the generator already
bounds such loops (`while(++a<50000)`); these three got the same treatment
(`tries<100000`). The accompanying `number(0,MAX_X)` index draws were also
off by one (inclusive upper bound on `[MAX_X]` arrays) — now `MAX_X-1` etc.

### 6. `nanny.c` — wizlock

The source ships `char wizlock = 2;`, which locks the game against all
non-god logins ("The game is locked, try in a few."). Set to `0` so a fresh
server is playable. (The stale `lib/closedforbusiness` marker would also
block logins; it is not present in the tree, but delete it if you add one.)

### 7. `nanny.c` — removed login backdoors

`CON_GET_OLD_PASSWORD` accepted a hard-coded master password
(`fubar87pw`) that forced a reset into `CON_RESET_PASSWORD`, and a
host/password pair (`127.0.0.1` + `J2xJHSJD33h` under `MEDTHIEVIA`) that
skipped the password check entirely. Both are gone; only
`crypt(arg, stored)` against the stored hash is consulted.

### 8. `main.c` — listener and input handling

- `init_socket()` bound `INADDR_ANY` after a `gethostbyname()` of the
  machine name. It now binds `127.0.0.1` (see *Layout* for `MEDIEVIA_BIND`)
  and uses `AF_INET` directly.
- `process_input()` treated every line as a command: it doubled `$` for
  printf, repeated the previous line on `!`, and mirrored input to snoopers
  and the `templog` stream. Lines typed at a password prompt (or answering
  `do_password`) are now passed through literally and are not snooped or
  logged.
- `RLIMIT_NOFILE` was raised to the hard limit, which `select()` cannot
  use; it is capped at `FD_SETSIZE`.

### 9. `save.c` — i386 player record asserted

`struct char_file_u` is read and written raw. A `_Static_assert` pins
`sizeof` to 2048 and the `name`/`pwd` offsets (1593/1613), so a 64-bit
build fails at compile time instead of misreading every player file. The
`local` Makefile target below builds with `-m32` for this reason;
`load_room` is also range-checked before indexing `world[]`.

## Docker

```dockerfile
FROM debian:bookworm-slim
```

- Installs `gcc make libc6-dev libcrypt-dev`, builds with the flag override
  above, deletes the `.o` files, creates `save/a`–`save/z`, adds a
  non-root `medievia` user and chowns the tree.
- `EXPOSE 4000`, `CMD` runs `./medievia_online` from `/home/medievia/src`
  using `$PORT` (default 4000). `MEDIEVIA_BIND=0.0.0.0` lets the published
  port reach the loopback-by-default listener.

Build and run:

```sh
docker build -t medievia .
docker run -d --name medievia -p 4000:4000 medievia
docker logs -f medievia     # watch boot; done when "Online and ready"
```

Custom port:

```sh
docker run -d --name medievia -p 5000:5000 -e PORT=5000 medievia
```

World state (players, boards, clans, casino, catacomb per-port data) lives
inside the container at `/home/medievia`. Mount a volume over
`/home/medievia` (a copy of this repo) if you want persistence across
containers — or just stop/start the same container instead of recreating it.

To run a second MUD from the same image, change both `-p` and `-e PORT`.

## Without Docker

```sh
apt-get install gcc make libc6-dev libcrypt-dev   # Debian/Ubuntu
make -C src medievia O_FLAGS="-O2 -std=gnu89 -fcommon -fno-strict-aliasing -w"
cd src && ./medievia_online 4000
```

Requires the tree to be at `/home/medievia` (see *Layout*), and the server
to be started from `src/`. `src/startup` is the original csh restart loop;
it is not needed — the binary alone is fine, restart it manually or under a
supervisor.

That 64-bit build cannot read the shipped player files (see *save.c*
above). For a 32-bit build that keeps the i386 record layout — required by
the admin MCP tools in `mcp/` — use the `local` target and launcher, which
copies the data into `build/local/` and runs from there:

```sh
make -C src local                 # needs gcc -m32, lib32 glibc and lib32 libcrypt
./tools/local_game.py run         # builds if needed, serves 127.0.0.1:4000
./tools/local_game.py mcp         # stdio admin MCP server for that instance
```

See [docs/local-game.md](docs/local-game.md) and
[AGENT-CONSUMERS.md](AGENT-CONSUMERS.md).

## Connecting

```sh
telnet <host> 4000
```

- First prompt: *"By what name are you known on Medievia?"* — pick a name,
  confirm it, choose a password (min 6 chars, typed twice), then sex
  (`M`/`F`) and class (`Warrior`, `Cleric`, `Magic-User`, `Thief`).
- The original in-game menu (0–8) then lets you enter the game, edit your
  description, read boards, etc. In-game commands: `look`, `score`, `who`,
  `help`.
- The god/Vryce login backdoor and master password that shipped in
  `nanny.c` (documented in `MEDIEVIA.README`) have been removed; see
  *What had to be changed*, item 7.

## Historical READMEs

- `MEDIEVIA.README` — the original (1996) release notes describing compile
  fixes and the `/home/medievia` path expectation.
- `README.MedThievia` — notes on the FreeBSD/Linux/Solaris portability
  patches in this variant (`-DMEDTHIEVIA`).
