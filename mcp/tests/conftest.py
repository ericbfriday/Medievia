import asyncio
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
REAL_SAVE = REPO / "save" / "v" / "Vryce"


@pytest.fixture
def save_tree(tmp_path):
    save = tmp_path / "save"
    (save / "v").mkdir(parents=True)
    shutil.copy(REAL_SAVE, save / "v" / "Vryce")
    return save


class FakeGame:
    """Minimal loopback stand-in for the game's login sequence (main.c/nanny.c prompts)."""

    def __init__(self, password):
        self.password, self.server, self.port, self.received = password, None, None, []

    async def handle(self, r, w):
        w.write(b"\xff\xfb\x01Welcome\r\nBy what name are you known on Medievia? ")
        await w.drain()
        name = (await r.readline()).decode().strip()
        self.received.append(name)
        w.write(b"Medievia Password: ")
        await w.drain()
        pw = (await r.readline()).decode().strip()
        self.received.append(pw)
        w.write(b"\x1b[1mWelcome back, " + name.encode() + b" (you typed " + pw.encode() + b")\x1b[0m\r\n> ")
        await w.drain()
        while line := await r.readline():
            cmd = line.decode().strip()
            self.received.append(cmd)
            if cmd == "quit":
                break
            w.write(f"You said: {cmd}\r\n> ".encode())
            await w.drain()
        w.close()

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *a):
        self.server.close()
        await self.server.wait_closed()
