"""stdio MCP server exposing local Medievia admin tools (no shell, no remote network)."""
from __future__ import annotations

import os
import secrets
import string
from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP

from . import config as cfgmod, net, pfile
from .store import SaveStore, StoreError

ERRORS = (StoreError, pfile.PlayerFileError, net.NetError)


def build(cfg: cfgmod.Config | None = None) -> FastMCP:
    cfg = cfg or cfgmod.load()
    net.validate_target(cfg.game_host, cfg.game_port, cfg.allowed_ports)  # fail fast on bad config
    store = SaveStore(cfg.save_dir, cfg.backup_dir, cfg.max_backups)
    sessions = net.SessionManager(cfg.allowed_ports)

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            await sessions.close_all()

    mcp = FastMCP("medievia-admin", lifespan=lifespan, instructions=(
        "Admin tools for a LOCAL legacy Medievia checkout. Player-file edits should be made while the "
        "player is offline: the running game rewrites a player's file when that player saves or quits."))

    def guard(fn):
        import functools

        @functools.wraps(fn)
        async def wrapper(*a, **kw):
            try:
                return await fn(*a, **kw)
            except ERRORS as e:
                return {"ok": False, "error": str(e)}
        return wrapper

    @mcp.tool()
    @guard
    async def server_status() -> dict:
        """Save-dir stats, backup count, and whether the game port answers on loopback."""
        return {"ok": True, **store.status(), "game": f"{cfg.game_host}:{cfg.game_port}",
                "game_listening": await net.port_open(cfg.game_host, cfg.game_port),
                "bot_sessions": [s.info() for s in sessions.sessions.values()]}

    @mcp.tool()
    @guard
    async def list_players(prefix: str = "", limit: int = 100) -> dict:
        """List player save files, optionally filtered by name prefix."""
        return {"ok": True, "players": store.list_players(prefix, limit)}

    @mcp.tool()
    @guard
    async def get_player(name: str) -> dict:
        """Read a player's saved record (password hash is never returned)."""
        return {"ok": True, "player": store.get(name)}

    @mcp.tool()
    @guard
    async def create_player(name: str, password: str, level: int = 2, char_class: int = 4,
                            sex: int = 1, load_room: int = 0) -> dict:
        """Create a new mortal player file. class: 1 mage, 2 cleric, 3 thief, 4 warrior; sex 0/1/2.
        Level is 1-30 (immortal levels refused). Password 6-10 chars (legacy DES: only 8 significant)."""
        p = store.create(name, password, level=level, klass=char_class, sex=sex, load_room=load_room)
        return {"ok": True, "created": p}

    @mcp.tool()
    @guard
    async def set_password(name: str, new_password: str) -> dict:
        """Change/reset an existing player's password in place; all other data is preserved."""
        store.set_password(name, new_password)
        return {"ok": True, "name": name, "password": "updated"}

    @mcp.tool()
    @guard
    async def verify_password(name: str, password: str) -> dict:
        """Check a password against the stored legacy hash."""
        return {"ok": True, "name": name, "match": store.verify_password(name, password)}

    @mcp.tool()
    @guard
    async def create_test_accounts(prefix: str = "Tester", count: int = 5, level: int = 2,
                                   char_class: int = 4, reveal_passwords: bool = False) -> dict:
        """Batch-create test accounts named <Prefix><letters> with random passwords. Credentials are
        written to a 0600 file under the state dir; returned inline only if reveal_passwords=true."""
        if not 1 <= count <= cfg.max_batch:
            raise StoreError(f"count must be 1-{cfg.max_batch}")
        pfile.validate_name(prefix + "a")
        if len(prefix) > 9:
            raise StoreError("prefix too long (max 9 letters)")
        # Validate the entire template before creating any accounts.
        pfile.new_record(prefix + "aaa", "Validate1", level=level, klass=char_class)
        cfg.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        cred_path = cfg.state_dir / f"test-accounts-{secrets.token_hex(4)}.txt"
        fd = os.open(cred_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        backup = store.backup("pre-batch")["backup"]
        created, creds = [], []
        n = 0
        while len(created) < count and n < count * 30:
            suffix = "".join(string.ascii_lowercase[(n // 26 ** i) % 26] for i in (2, 1, 0))
            n += 1
            name = prefix[0].upper() + prefix[1:].lower() + suffix
            if store.exists(name):
                continue
            pw = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(8))
            # Persist recovery credentials before the account is written. A failed
            # create may leave an unused entry, but never an account without credentials.
            with open(cred_path, "a") as fh:
                fh.write(f"{name} {pw}\n")
                fh.flush()
                os.fsync(fh.fileno())
            store.create(name, pw, level=level, klass=char_class)
            created.append(name)
            creds.append(f"{name} {pw}")
        out = {"ok": True, "created": created, "credentials_file": str(cred_path), "safety_backup": backup}
        if reveal_passwords:
            out["credentials"] = creds
        return out

    @mcp.tool()
    @guard
    async def backup_saves(label: str = "") -> dict:
        """Snapshot the whole save directory to a timestamped tar.gz (old ones pruned)."""
        return {"ok": True, **store.backup(label)}

    @mcp.tool()
    @guard
    async def list_backups() -> dict:
        """List save-directory backups."""
        return {"ok": True, "backups": store.list_backups()}

    @mcp.tool()
    @guard
    async def restore_player(backup: str, name: str, confirm: bool = False) -> dict:
        """Restore one player file from a backup (takes a safety backup first). Requires confirm=true."""
        if not confirm:
            raise StoreError("pass confirm=true to overwrite the live player file")
        return {"ok": True, **store.restore_player(backup, name)}

    @mcp.tool()
    @guard
    async def bot_connect(name: str = "", password: str = "", port: int = 0, host: str = "") -> dict:
        """Open a telnet bot session to the LOCAL game (numeric loopback only) and optionally log in.
        The password is redacted from all returned text."""
        s, text = await sessions.open(host or cfg.game_host, port or cfg.game_port, name or None, password or None)
        return {"ok": True, "session": s.id, "output": text}

    @mcp.tool()
    @guard
    async def bot_send(session: str, command: str, wait_seconds: float = 1.0, until: str = "") -> dict:
        """Send one command line to a bot session and return the (bounded) response."""
        s = sessions.get(session)
        await s.send(command)
        return {"ok": True, "output": await s.read(wait_seconds, until or None), "closed": s.closed}

    @mcp.tool()
    @guard
    async def bot_read(session: str, wait_seconds: float = 1.0) -> dict:
        """Read pending output from a bot session without sending anything."""
        s = sessions.get(session)
        return {"ok": True, "output": await s.read(wait_seconds), "closed": s.closed}

    @mcp.tool()
    @guard
    async def bot_transcript(session: str, tail_bytes: int = 8192) -> dict:
        """Return the end of a session's redacted transcript (max 64 KiB retained)."""
        s = sessions.get(session)
        tail = bytes(s.transcript[-max(1, min(int(tail_bytes), net.MAX_TRANSCRIPT)):])
        return {"ok": True, "transcript": s.redact(tail.decode("latin-1"))}

    @mcp.tool()
    @guard
    async def bot_list() -> dict:
        """List bot sessions."""
        return {"ok": True, "sessions": [s.info() for s in sessions.sessions.values()]}

    @mcp.tool()
    @guard
    async def bot_disconnect(session: str) -> dict:
        """Close a bot session."""
        await sessions.close(session)
        return {"ok": True, "closed": session}

    return mcp


def main() -> None:
    build().run("stdio")


if __name__ == "__main__":
    main()
