"""Exercise the real stdio MCP server against an isolated local MUD.

Run with uv run --project mcp --frozen pytest -q -c mcp/pyproject.toml tools/test_local_game.py
"""
import asyncio
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import local_game


async def exercise(root: Path, port: int):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "medievia_admin.server"],
        cwd=local_game.ROOT / "mcp",
        env=local_game.mcp_env(root, port),
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        await client.initialize()

        async def call(tool, **args):
            result = await client.call_tool(tool, args)
            assert not result.isError, tool
            data = json.loads(result.content[0].text)
            assert data["ok"], (tool, data.get("error"))
            return data

        async def play(name, password):
            login = await call("bot_connect", name=name, password=password)
            sid = login["session"]
            assert "Title(y/n)?" in login["output"]
            assert password not in login["output"]
            assert (await call("bot_list"))["sessions"][0]["session"] == sid

            async def send(command, expected):
                reply = await call("bot_send", session=sid, command=command,
                                   wait_seconds=3, until=expected)
                assert expected in reply["output"], command

            await send("n", "Press [ENTER]")
            await send("", "Press RETURN")
            await send("", "Enter Medievia (play)")
            await send("1", "Welcome to the magical lands")
            await send("look", "Adventurers' Guild")
            await send("score", name + " the Tester")
            await send("who", name)
            await send("quit", "Are you sure you want to quit?")
            await send("y", "Farewell Friend!")
            assert (await call("bot_read", session=sid))["closed"]
            transcript = (await call("bot_transcript", session=sid))["transcript"]
            assert password not in transcript and "> score" in transcript
            await call("bot_disconnect", session=sid)

        status = await call("server_status")
        assert status["game_listening"] and status["save_dir"] == str(root / "save")
        name, original, changed = "Langdon", "Pass4321", "!New$123"
        await call("create_player", name=name, password=original)
        await play(name, original)
        player = (await call("get_player", name=name))["player"]
        assert player["load_room"] == 3099 and player["level"] == 2
        path = root / "save" / "l" / name
        before = path.read_bytes()
        backup = (await call("backup_saves", label="offline"))["backup"]
        await call("set_password", name=name, new_password=changed)
        assert not (await call("verify_password", name=name, password=original))["match"]
        rejected = await call("bot_connect", name=name, password=original)
        assert "Wrong password" in rejected["output"]
        await call("bot_disconnect", session=rejected["session"])
        await play(name, changed)

        await call("restore_player", backup=backup, name=name, confirm=True)
        assert path.read_bytes() == before
        assert (await call("verify_password", name=name, password=original))["match"]
        batch = await call("create_test_accounts", prefix="Trial", count=3)
        assert "credentials" not in batch
        assert batch["created"] == ["Trialaaa", "Trialaab", "Trialaac"]
        assert (await call("list_players", prefix="Trial"))["players"] == batch["created"]
        creds = Path(batch["credentials_file"])
        assert creds.stat().st_mode & 0o777 == 0o600
        await play(*creds.read_text().splitlines()[0].split())
        assert len((await call("list_backups"))["backups"]) == 3
        assert not (await call("bot_list"))["sessions"]


def test_local_game():
    local_game.build()
    with tempfile.TemporaryDirectory(prefix="medievia-test-", dir=local_game.BUILD) as tmp:
        root = Path(tmp) / "runtime"
        local_game.seed(root)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        log = root / "game.log"
        with log.open("wb") as output, subprocess.Popen(
            local_game.game_command(root, port), cwd=root / "src",
            stdout=output, stderr=subprocess.STDOUT,
        ) as game:
            try:
                deadline = time.monotonic() + 15
                while b"Online and ready" not in log.read_bytes():
                    assert game.poll() is None and time.monotonic() < deadline, log.read_bytes()[-1024:]
                    time.sleep(0.05)
                asyncio.run(exercise(root, port))
                assert game.poll() is None
            finally:
                game.terminate()


if __name__ == "__main__":
    test_local_game()
