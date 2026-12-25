"""Real MCP protocol round-trip over stdio against a temp save tree."""
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from conftest import FakeGame

PKG = Path(__file__).resolve().parents[1]


def _data(res):
    assert not res.isError, res
    return json.loads(res.content[0].text)


async def test_stdio_protocol_end_to_end(save_tree, tmp_path):
    async with FakeGame("secret12") as g:
        env = {**os.environ, "MEDIEVIA_SAVE_DIR": str(save_tree), "MEDIEVIA_STATE_DIR": str(tmp_path / "state"),
               "MEDIEVIA_GAME_PORT": str(g.port), "PYTHONPATH": str(PKG)}
        params = StdioServerParameters(command=sys.executable, args=["-m", "medievia_admin.server"], env=env)
        async with stdio_client(params) as (r, w), ClientSession(r, w) as c:
            await c.initialize()
            names = {t.name for t in (await c.list_tools()).tools}
            assert {"create_player", "set_password", "create_test_accounts", "backup_saves", "bot_connect",
                    "bot_send", "server_status", "restore_player"} <= names
            assert not any("shell" in n or "exec" in n for n in names)

            st = _data(await c.call_tool("server_status", {}))
            assert st["game_listening"] and st["player_files"] == 1

            assert _data(await c.call_tool("create_player", {"name": "Tester", "password": "secret12"}))["ok"]
            dup = _data(await c.call_tool("create_player", {"name": "Tester", "password": "secret12"}))
            assert dup == {"ok": False, "error": "player already exists: Tester"}
            assert _data(await c.call_tool("verify_password", {"name": "Tester", "password": "secret12"}))["match"]
            _data(await c.call_tool("set_password", {"name": "Tester", "new_password": "changed9"}))
            assert _data(await c.call_tool("verify_password", {"name": "Tester", "password": "changed9"}))["match"]
            p = _data(await c.call_tool("get_player", {"name": "Vryce"}))["player"]
            assert p["level"] == 35 and "VrpBAlneKB" not in json.dumps(p)

            batch = _data(await c.call_tool("create_test_accounts", {"prefix": "Bot", "count": 3}))
            assert batch["created"] == ["Botaaa", "Botaab", "Botaac"] and "credentials" not in batch
            cred = Path(batch["credentials_file"])
            assert oct(cred.stat().st_mode & 0o777) == "0o600"
            name, pw = cred.read_text().splitlines()[0].split()
            assert _data(await c.call_tool("verify_password", {"name": name, "password": pw}))["match"]

            assert _data(await c.call_tool("backup_saves", {"label": "smoke"}))["files"] == 5
            assert len(_data(await c.call_tool("list_backups", {}))["backups"]) == 2

            bad = _data(await c.call_tool("bot_connect", {"host": "8.8.8.8", "port": g.port}))
            assert bad["ok"] is False and "non-loopback" in bad["error"]
            bad = _data(await c.call_tool("bot_connect", {"host": "localhost"}))
            assert bad["ok"] is False

            b = _data(await c.call_tool("bot_connect", {"name": "Tester", "password": "secret12"}))
            assert "Welcome back" in b["output"] and "secret12" not in b["output"]
            out = _data(await c.call_tool("bot_send", {"session": b["session"], "command": "score", "until": "> "}))
            assert "You said: score" in out["output"]
            tr = _data(await c.call_tool("bot_transcript", {"session": b["session"]}))["transcript"]
            assert "secret12" not in tr and "> score" in tr
            assert _data(await c.call_tool("bot_disconnect", {"session": b["session"]}))["ok"]
