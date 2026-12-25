"""Configuration: TOML file (MEDIEVIA_MCP_CONFIG) overridden by environment variables."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    game_root: Path
    save_dir: Path
    state_dir: Path
    game_host: str = "127.0.0.1"
    game_port: int = 4000
    allowed_ports: set[int] = field(default_factory=lambda: {4000})
    max_backups: int = 20
    max_batch: int = 50

    @property
    def backup_dir(self) -> Path:
        return self.state_dir / "backups"


def load(env: dict | None = None) -> Config:
    env = dict(os.environ if env is None else env)
    data: dict = {}
    if env.get("MEDIEVIA_MCP_CONFIG"):
        with open(env["MEDIEVIA_MCP_CONFIG"], "rb") as fh:
            data = tomllib.load(fh)
    root = Path(env.get("MEDIEVIA_ROOT") or data.get("game_root") or Path(__file__).resolve().parents[2]).resolve()
    save = Path(env.get("MEDIEVIA_SAVE_DIR") or data.get("save_dir") or root / "save")
    state = Path(env.get("MEDIEVIA_STATE_DIR") or data.get("state_dir") or root / "mcp" / "state")
    port = int(env.get("MEDIEVIA_GAME_PORT") or data.get("game_port") or 4000)
    allowed = env.get("MEDIEVIA_ALLOWED_PORTS")
    allowed_ports = {int(p) for p in allowed.split(",") if p.strip()} if allowed else set(data.get("allowed_ports", [port]))
    return Config(game_root=root, save_dir=save.resolve(), state_dir=state.resolve(),
                  game_host=env.get("MEDIEVIA_GAME_HOST") or data.get("game_host", "127.0.0.1"),
                  game_port=port, allowed_ports=allowed_ports,
                  max_backups=int(data.get("max_backups", 20)), max_batch=int(data.get("max_batch", 50)))
