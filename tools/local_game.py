#!/usr/bin/env python3
"""Launch the i386 MUD or its stdio MCP server with a private local data tree."""
import argparse
import fcntl
import os
from pathlib import Path
import shutil
import string
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
BINARY = BUILD / "game" / "medievia"
LOCAL = BUILD / "local"
DATA = ("board", "casino", "catacomb", "clan", "economy", "lib", "news", "newspaper", "notes", "save")


def build():
    subprocess.run(["make", "-C", ROOT / "src", "-j4", "local"], check=True)


def seed(target: Path):
    """Initialize once, staging first so a failed copy never becomes the live tree."""
    if target.exists():
        if not (target / ".initialized").is_file():
            raise SystemExit(f"Refusing to use uninitialized directory {target}")
        return
    with tempfile.TemporaryDirectory(dir=target.parent) as stage:
        tmp = Path(stage)
        for name in DATA:
            shutil.copytree(ROOT / name, tmp / name)
        for letter in string.ascii_lowercase:
            (tmp / "save" / letter).mkdir(exist_ok=True)
        (tmp / "src").mkdir()
        (tmp / ".initialized").touch()
        tmp.rename(target)


def game_command(root: Path, port: int):
    # The original server uses a port-specific flag to generate catacombs
    # and initialize the wilderness room allocator.
    (root / "lib" / f"catacomb.{port}").touch()
    return [str(BINARY), str(port)]


def mcp_env(root: Path, port: int):
    return {
        "MEDIEVIA_ROOT": str(root),
        "MEDIEVIA_SAVE_DIR": str(root / "save"),
        "MEDIEVIA_STATE_DIR": str(root / "mcp" / "state"),
        "MEDIEVIA_GAME_HOST": "127.0.0.1",
        "MEDIEVIA_GAME_PORT": str(port),
        "MEDIEVIA_ALLOWED_PORTS": str(port),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=("run", "mcp"))
    parser.add_argument("--port", type=int, default=4000)
    args = parser.parse_args()
    if not 1024 < args.port <= 65535 or args.port in (1220, 7777):
        parser.error("use port 1025–65535, except legacy special modes 1220 and 7777")

    os.umask(0o077)
    if args.service == "mcp":
        if not (LOCAL / ".initialized").is_file():
            parser.error("start the game once before launching MCP")
        os.environ.pop("MEDIEVIA_MCP_CONFIG", None)
        os.environ.update(mcp_env(LOCAL, args.port))
        os.execlp("uv", "uv", "run", "--frozen", "--project", str(ROOT / "mcp"), "medievia-admin-mcp")

    build()
    seed(LOCAL)
    with (LOCAL / "game.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error(f"{LOCAL} already in use")
        os.set_inheritable(lock.fileno(), True)
        os.chdir(LOCAL / "src")
        print(f"Starting on 127.0.0.1:{args.port}, logging to {LOCAL / 'game.log'}", flush=True)
        with (LOCAL / "game.log").open("ab") as log:
            os.dup2(log.fileno(), 1)
            os.dup2(log.fileno(), 2)
        os.execv(BINARY, game_command(LOCAL, args.port))


if __name__ == "__main__":
    main()
